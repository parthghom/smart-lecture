import os
import tempfile
import urllib.request
import uuid
from typing import Any

from docling.document_converter import DocumentConverter, PdfFormatOption
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import PdfPipelineOptions
from docling.chunking import HierarchicalChunker
from supabase import Client

from app.services.embedding_service import embed_documents, embed_query
from app.utils.logger import get_logger

logger = get_logger(__name__)

# Module-level Docling converters
_converter_no_ocr = None
_converter_ocr = None

def get_converter(do_ocr: bool = False):
    global _converter_no_ocr, _converter_ocr

    if do_ocr:
        if _converter_ocr is None:
            logger.info("Initializing Docling DocumentConverter (OCR enabled for scanned PDFs)...")
            options = PdfPipelineOptions()
            options.do_ocr = True
            _converter_ocr = DocumentConverter(
                format_options={
                    InputFormat.PDF: PdfFormatOption(pipeline_options=options)
                }
            )
        return _converter_ocr
    else:
        if _converter_no_ocr is None:
            logger.info("Initializing Docling DocumentConverter (OCR disabled for text-selectable PDFs)...")
            options = PdfPipelineOptions()
            options.do_ocr = False
            _converter_no_ocr = DocumentConverter(
                format_options={
                    InputFormat.PDF: PdfFormatOption(pipeline_options=options)
                }
            )
        return _converter_no_ocr

def _download_file(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as response:
        return response.read()


def _resolve_extension(
    file_name: str | None,
    storage_path: str | None,
    file_url: str,
) -> str:
    for candidate in (file_name, storage_path, file_url.split("?")[0]):
        if candidate and "." in os.path.basename(candidate):
            ext = "." + os.path.basename(candidate).rsplit(".", 1)[-1].lower()
            if len(ext) <= 10:
                return ext
    return ".pdf"


def _chunk_plain_text(text: str, max_chars: int = 1200) -> list[dict[str, Any]]:
    paragraphs = [p.strip() for p in text.splitlines() if p.strip()]
    chunks: list[dict[str, Any]] = []
    buf: list[str] = []
    buf_len = 0
    for para in paragraphs:
        if buf and buf_len + len(para) + 1 > max_chars:
            chunks.append(
                {
                    "chunk_index": len(chunks),
                    "content": "\n".join(buf),
                    "page_number": None,
                    "slide_number": None,
                }
            )
            buf = []
            buf_len = 0
        buf.append(para)
        buf_len += len(para) + 1
    if buf:
        chunks.append(
            {
                "chunk_index": len(chunks),
                "content": "\n".join(buf),
                "page_number": None,
                "slide_number": None,
            }
        )
    return chunks


def index_material(
    material_id: int,
    material_type: str,
    file_url: str,
    access_token: str,
    file_bytes: bytes | None = None,
    file_name: str | None = None,
    storage_path: str | None = None,
) -> None:
    """
    Background task to download/read, parse with Docling, chunk, embed, and store a material.
    """
    if material_type not in ("subject", "lecture"):
        raise ValueError(f"Invalid material_type: {material_type!r}")

    try:
        logger.info("Starting RAG indexing for %s %d", material_type, material_id)

        from app.supabase_client import MATERIALS_BUCKET, get_user_client

        client = get_user_client(access_token)

        if file_bytes is None:
            if storage_path:
                try:
                    file_bytes = client.storage.from_(MATERIALS_BUCKET).download(
                        storage_path
                    )
                except Exception as storage_exc:
                    logger.warning(
                        "Authenticated storage download failed for %s %d (%s); falling back to URL",
                        material_type,
                        material_id,
                        type(storage_exc).__name__,
                    )
                    file_bytes = _download_file(file_url)
            else:
                file_bytes = _download_file(file_url)

        ext = _resolve_extension(file_name, storage_path, file_url)

        if ext in (".txt", ".md"):
            chunks_data = _chunk_plain_text(
                file_bytes.decode("utf-8", errors="replace")
            )
        else:
            with tempfile.NamedTemporaryFile(suffix=ext, delete=False) as tmp:
                tmp.write(file_bytes)
                tmp_path = tmp.name

            def _extract(use_ocr: bool) -> list[dict[str, Any]]:
                converter = get_converter(do_ocr=use_ocr)
                doc_result = converter.convert(tmp_path)
                doc = doc_result.document

                chunker = HierarchicalChunker()
                chunk_iter = chunker.chunk(doc)

                extracted = []
                for chunk in chunk_iter:
                    text = (chunk.text or "").strip()
                    if not text:
                        continue
                    page_no = None
                    if getattr(chunk, "meta", None) and chunk.meta.doc_items:
                        prov = chunk.meta.doc_items[0].prov
                        if prov:
                            page_no = prov[0].page_no

                    extracted.append(
                        {
                            "chunk_index": len(extracted),
                            "content": text,
                            "page_number": page_no,
                            "slide_number": page_no,
                        }
                    )
                return extracted

            try:
                chunks_data = _extract(use_ocr=False)
                total_text_len = sum(len(c["content"]) for c in chunks_data)

                if total_text_len < 50 and ext == ".pdf":
                    logger.info(
                        "Insufficient text extracted (%d chars), retrying with OCR enabled...",
                        total_text_len,
                    )
                    chunks_data = _extract(use_ocr=True)
            finally:
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)

        if not chunks_data:
            logger.info("No text chunks found for %s %d", material_type, material_id)
            return

        # 1. Generate and validate ALL embeddings before touching the database
        texts = [c["content"] for c in chunks_data]
        embeddings = embed_documents(texts)

        if len(embeddings) != len(chunks_data) or any(
            len(emb) != 768 for emb in embeddings
        ):
            raise ValueError(
                f"Invalid embedding output for {material_type} {material_id}: "
                f"expected {len(chunks_data)} 768-dim vectors"
            )

        fk_column = (
            "subject_material_id"
            if material_type == "subject"
            else "lecture_material_id"
        )
        index_run_id = uuid.uuid4().hex

        records = [
            {
                fk_column: material_id,
                "chunk_index": chunk_dict["chunk_index"],
                "content": chunk_dict["content"],
                "page_number": chunk_dict["page_number"],
                "slide_number": chunk_dict["slide_number"],
                "embedding": emb,
                "index_run_id": index_run_id,
                "is_active": False,
            }
            for chunk_dict, emb in zip(chunks_data, embeddings)
        ]

        try:
            # 2. Stage all new chunks under index_run_id (is_active=False)
            batch_size = 100
            for i in range(0, len(records), batch_size):
                batch = records[i : i + batch_size]
                client.table("material_embeddings").insert(batch).execute()

            # 3. Atomically swap staged run into active status in one DB transaction
            client.rpc(
                "activate_material_index",
                {
                    "p_material_type": material_type,
                    "p_material_id": material_id,
                    "p_index_run_id": index_run_id,
                },
            ).execute()
        except Exception:
            # 4. Clean up only the failed staging run; previous active index is untouched
            try:
                client.table("material_embeddings").delete().eq(
                    fk_column, material_id
                ).eq("index_run_id", index_run_id).eq("is_active", False).execute()
            except Exception as cleanup_exc:
                logger.warning(
                    "Failed to clean up staged chunks for %s %d run=%s: %s",
                    material_type,
                    material_id,
                    index_run_id,
                    cleanup_exc,
                )
            raise

        logger.info(
            "Successfully indexed %d chunks for %s %d",
            len(records),
            material_type,
            material_id,
        )

    except Exception as e:
        logger.error(
            "Error indexing %s %d: %s", material_type, material_id, e, exc_info=True
        )


def retrieve_context(
    client: Client,
    subject_id: int,
    query_text: str,
    top_k: int = 5,
    threshold: float = 0.5,
) -> list[dict[str, Any]]:
    """
    Retrieve relevant curriculum chunks for a given subject.
    Subject-level isolation is enforced via the Postgres match_materials function.
    """
    query_emb = embed_query(query_text)

    res = client.rpc(
        "match_materials",
        {
            "query_embedding": query_emb,
            "match_threshold": threshold,
            "match_count": top_k,
            "filter_subject_id": subject_id,
        },
    ).execute()

    return res.data or []