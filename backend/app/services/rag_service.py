import os
import tempfile
import urllib.request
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
    req = urllib.request.Request(url, headers={'User-Agent': 'Mozilla/5.0'})
    with urllib.request.urlopen(req) as response:
        return response.read()

def index_material(
    material_id: int,
    material_type: str,
    file_url: str,
    access_token: str
) -> None:
    """
    Background task to download, parse with Docling, chunk, embed, and store a material.
    """
    try:
        logger.info("Starting RAG indexing for %s %d", material_type, material_id)
        
        file_bytes = _download_file(file_url)
        
        # Save temporarily for Docling
        ext = ".pdf"
        if "." in file_url:
            ext = "." + file_url.split("?")[0].split(".")[-1]
            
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
            for i, chunk in enumerate(chunk_iter):
                page_no = None
                if chunk.meta.doc_items:
                    prov = chunk.meta.doc_items[0].prov
                    if prov:
                        page_no = prov[0].page_no
                
                extracted.append({
                    "chunk_index": i,
                    "content": chunk.text,
                    "page_number": page_no,
                    "slide_number": page_no
                })
            return extracted

        try:
            chunks_data = _extract(use_ocr=False)
            total_text_len = sum(len(c["content"].strip()) for c in chunks_data)

            if total_text_len < 50:
                logger.info("Insufficient text extracted (%d chars), retrying with OCR enabled...", total_text_len)
                chunks_data = _extract(use_ocr=True)
        finally:
            os.remove(tmp_path)
            
        if not chunks_data:
            logger.info("No text chunks found for %s %d", material_type, material_id)
            return

        # Embed using the new service
        texts = [c["content"] for c in chunks_data]
        embeddings = embed_documents(texts)
        
        # Instantiate a client using the user's JWT so RLS policies are enforced
        from app.supabase_client import get_user_client
        client = get_user_client(access_token)
        
        records = []
        for chunk_dict, emb in zip(chunks_data, embeddings):
            record = {
                "chunk_index": chunk_dict["chunk_index"],
                "content": chunk_dict["content"],
                "page_number": chunk_dict["page_number"],
                "slide_number": chunk_dict["slide_number"],
                "embedding": emb
            }
            if material_type == "subject":
                record["subject_material_id"] = material_id
            else:
                record["lecture_material_id"] = material_id
            records.append(record)
            
        # Batch insert
        batch_size = 100
        for i in range(0, len(records), batch_size):
            batch = records[i:i+batch_size]
            client.table("material_embeddings").insert(batch).execute()
            
        logger.info("Successfully indexed %d chunks for %s %d", len(records), material_type, material_id)
        
    except Exception as e:
        logger.error("Error indexing %s %d: %s", material_type, material_id, e, exc_info=True)


def retrieve_context(
    client: Client,
    subject_id: int,
    query_text: str,
    top_k: int = 5,
    threshold: float = 0.5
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
            "filter_subject_id": subject_id
        }
    ).execute()
    
    return res.data