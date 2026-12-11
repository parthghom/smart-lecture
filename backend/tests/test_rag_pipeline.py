"""Phase 1 tests for curriculum RAG indexing, retrieval, and Smart Notes integration."""

import asyncio
import json
import os
import threading
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from app.services import embedding_service, notes_service, rag_service


MINIMAL_PDF_BYTES = b"""%PDF-1.4
1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj
2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj
3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >> endobj
4 0 obj << /Length 130 >> stream
BT /F1 12 Tf 72 720 Td (Database Normalization: First Normal Form 1NF requires atomic values and no repeating groups.) Tj ET
endstream endobj
5 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj
xref
0 6
0000000000 65535 f\x20
0000000009 00000 n\x20
0000000058 00000 n\x20
0000000115 00000 n\x20
0000000241 00000 n\x20
0000000422 00000 n\x20
trailer << /Size 6 /Root 1 0 R >>
startxref
490
%%EOF"""


class _FakeQuery:
    def __init__(self, rows: list[dict], fail_on_insert_call: list[int] | None = None):
        self._rows = rows
        self._op = None
        self._filters: list[tuple[str, str, object]] = []
        self._payload = None
        self._fail_on_insert_call = fail_on_insert_call

    def delete(self):
        self._op = "delete"
        return self

    def insert(self, payload):
        self._op = "insert"
        self._payload = payload
        return self

    def eq(self, col, val):
        self._filters.append(("eq", col, val))
        return self

    def _matches(self, row: dict) -> bool:
        return all(row.get(col) == val for _, col, val in self._filters)

    def execute(self):
        if self._op == "delete":
            self._rows[:] = [r for r in self._rows if not self._matches(r)]
            return SimpleNamespace(data=[])
        if self._op == "insert":
            if self._fail_on_insert_call is not None:
                self._fail_on_insert_call[0] += 1
                if (
                    len(self._fail_on_insert_call) > 1
                    and self._fail_on_insert_call[0] == self._fail_on_insert_call[1]
                ):
                    raise RuntimeError("Simulated batch insert failure")
            items = self._payload if isinstance(self._payload, list) else [self._payload]
            for item in items:
                row = dict(item)
                row.setdefault("is_active", True)
                if row["is_active"]:
                    fk = (
                        "subject_material_id"
                        if row.get("subject_material_id") is not None
                        else "lecture_material_id"
                    )
                    if any(
                        r.get("is_active")
                        and r.get(fk) == row.get(fk)
                        and r.get("chunk_index") == row.get("chunk_index")
                        for r in self._rows
                    ):
                        raise RuntimeError("Duplicate active chunk_index")
                row.setdefault("id", len(self._rows) + 1)
                self._rows.append(row)
            return SimpleNamespace(data=items)
        return SimpleNamespace(data=[])


class _FakeStorageBucket:
    def __init__(self, files: dict[str, bytes]):
        self._files = files

    def download(self, path: str) -> bytes:
        if path not in self._files:
            raise FileNotFoundError(path)
        return self._files[path]


class _FakeSupabaseClient:
    def __init__(self, storage_files: dict[str, bytes] | None = None):
        self.embeddings_rows: list[dict] = []
        self.rpc_calls: list[tuple[str, dict]] = []
        self.rpc_result: list[dict] = []
        self._storage_files = storage_files or {}
        self.fail_on_insert_call: list[int] | None = None
        self._lock = threading.Lock()
        self.storage = SimpleNamespace(
            from_=lambda bucket: _FakeStorageBucket(self._storage_files)
        )

    def table(self, name: str):
        assert name == "material_embeddings"
        return _FakeQuery(self.embeddings_rows, self.fail_on_insert_call)

    def rpc(self, fn_name: str, params: dict):
        self.rpc_calls.append((fn_name, params))
        if fn_name == "activate_material_index":
            def _activate():
                with self._lock:
                    mat_type = params.get("p_material_type")
                    if mat_type is None or mat_type not in ("subject", "lecture"):
                        raise RuntimeError(f"Invalid material_type: {mat_type}")
                    mat_id = params.get("p_material_id")
                    if mat_id is None:
                        raise RuntimeError("p_material_id must not be null")
                    run_id = params.get("p_index_run_id")
                    if not run_id or not str(run_id).strip():
                        raise RuntimeError("p_index_run_id must not be empty")
                    fk = (
                        "subject_material_id"
                        if mat_type == "subject"
                        else "lecture_material_id"
                    )
                    staged = [
                        r
                        for r in self.embeddings_rows
                        if r.get(fk) == mat_id
                        and r.get("index_run_id") == run_id
                        and r.get("is_active") is False
                    ]
                    if not staged:
                        raise RuntimeError("No staged chunks to activate")
                    self.embeddings_rows[:] = [
                        r
                        for r in self.embeddings_rows
                        if not (r.get(fk) == mat_id and r.get("is_active") is True)
                    ]
                    for r in staged:
                        r["is_active"] = True
                    return SimpleNamespace(data=len(staged))

            return SimpleNamespace(execute=_activate)
        return SimpleNamespace(execute=lambda: SimpleNamespace(data=self.rpc_result))


class RagPipelineTests(unittest.TestCase):
    def test_01_embedding_prefixes_and_dimension(self):
        fake_model = MagicMock()
        import numpy as np

        fake_model.encode.side_effect = lambda texts: np.ones(
            (len(texts), 768), dtype=np.float32
        )

        with patch.object(embedding_service, "get_embedder", return_value=fake_model):
            doc_vecs = embedding_service.embed_documents(["First Normal Form"])
            q_vec = embedding_service.embed_query("What is 1NF?")

        self.assertEqual(len(doc_vecs), 1)
        self.assertEqual(len(doc_vecs[0]), 768)
        self.assertEqual(len(q_vec), 768)
        self.assertEqual(
            fake_model.encode.call_args_list[0].args[0],
            ["passage: First Normal Form"],
        )
        self.assertEqual(
            fake_model.encode.call_args_list[1].args[0],
            ["query: What is 1NF?"],
        )

    def test_02_index_material_from_uploaded_bytes_populates_clean_chunks(self):
        fake_client = _FakeSupabaseClient()
        fake_vec = [0.1] * 768

        with (
            patch("app.supabase_client.get_user_client", return_value=fake_client),
            patch(
                "app.services.rag_service.embed_documents",
                side_effect=lambda texts: [fake_vec for _ in texts],
            ),
        ):
            rag_service.index_material(
                material_id=42,
                material_type="lecture",
                file_url="https://example.supabase.co/storage/v1/object/public/course-materials/lectures/1/norm.pdf?",
                access_token="user-jwt",
                file_bytes=MINIMAL_PDF_BYTES,
                file_name="norm.pdf",
                storage_path="lectures/1/norm.pdf",
            )

        self.assertGreaterEqual(len(fake_client.embeddings_rows), 1)
        row = fake_client.embeddings_rows[0]
        self.assertEqual(row["lecture_material_id"], 42)
        self.assertNotIn("subject_material_id", row)
        self.assertEqual(row["chunk_index"], 0)
        self.assertEqual(len(row["embedding"]), 768)
        self.assertIn("First Normal Form", row["content"])
        self.assertFalse(row["content"].startswith("passage: "))
        self.assertEqual(row["page_number"], 1)
        self.assertEqual(row["slide_number"], 1)

    def test_03_index_material_falls_back_to_authenticated_storage_download(self):
        fake_client = _FakeSupabaseClient(
            storage_files={"subjects/7/notes.txt": b"Second Normal Form removes partial dependency."}
        )
        fake_vec = [0.2] * 768

        with (
            patch("app.supabase_client.get_user_client", return_value=fake_client),
            patch(
                "app.services.rag_service.embed_documents",
                side_effect=lambda texts: [fake_vec for _ in texts],
            ),
            patch(
                "app.services.rag_service._download_file",
                side_effect=AssertionError("Should not use unauthenticated HTTP download"),
            ),
        ):
            rag_service.index_material(
                material_id=9,
                material_type="subject",
                file_url="https://example.supabase.co/storage/v1/object/public/course-materials/subjects/7/notes.txt?",
                access_token="user-jwt",
                storage_path="subjects/7/notes.txt",
            )

        self.assertEqual(len(fake_client.embeddings_rows), 1)
        row = fake_client.embeddings_rows[0]
        self.assertEqual(row["subject_material_id"], 9)
        self.assertNotIn("lecture_material_id", row)
        self.assertIn("Second Normal Form", row["content"])

    def test_04_retrieve_context_calls_match_materials_with_subject_filter(self):
        fake_client = _FakeSupabaseClient()
        fake_client.rpc_result = [
            {
                "id": 101,
                "content": "1NF requires atomic values.",
                "chunk_index": 0,
                "subject_material_id": 5,
                "lecture_material_id": None,
                "page_number": 3,
                "slide_number": 3,
                "similarity": 0.84,
            }
        ]
        with patch(
            "app.services.rag_service.embed_query",
            return_value=[0.5] * 768,
        ):
            results = rag_service.retrieve_context(
                fake_client, subject_id=12, query_text="What is 1NF?", top_k=5, threshold=0.5
            )

        self.assertEqual(len(results), 1)
        fn_name, params = fake_client.rpc_calls[0]
        self.assertEqual(fn_name, "match_materials")
        self.assertEqual(params["filter_subject_id"], 12)
        self.assertEqual(params["match_count"], 5)
        self.assertEqual(params["match_threshold"], 0.5)
        self.assertEqual(len(params["query_embedding"]), 768)

    def test_05_notes_generation_with_and_without_rag_context(self):
        fake_client = _FakeSupabaseClient()
        fake_client.rpc_result = [
            {
                "id": 101,
                "content": "1NF requires atomic values and no repeating groups.",
                "chunk_index": 0,
                "subject_material_id": 5,
                "lecture_material_id": None,
                "page_number": 3,
                "slide_number": 3,
                "similarity": 0.86,
            }
        ]

        async def fake_request_chunk_notes(**kwargs):
            pdf_ctx = kwargs.get("curriculum_evidence") or []
            ev_ids = ["T1"] + ([pdf_ctx[0]["id"]] if pdf_ctx else [])
            return notes_service.NotesDocument(
                language="English",
                lecture_overview=notes_service.LectureOverview(
                    title="Database Normalization: 1NF",
                    subject="DBMS",
                    lecture_date="2026-10-11",
                    teacher="Prof. Sharma",
                    summary=notes_service.EvidenceClaim(
                        text="Covered 1NF normalization.",
                        evidence_ids=ev_ids,
                    ),
                    topics_covered=["First Normal Form"],
                    learning_objectives=["Understand atomic values in 1NF"],
                ),
                topics_and_concepts=[
                    notes_service.TopicGroup(
                        topic="Database Normalization",
                        concepts=[
                            notes_service.ConceptItem(
                                name="First Normal Form (1NF)",
                                definition="Every attribute must hold atomic values.",
                                explanation="No repeating groups or multi-valued cells.",
                                important_rules=["Atomic values only"],
                                examples=["Split comma-separated phone numbers into rows"],
                                formulas=[],
                                source_type="both" if pdf_ctx else "transcript",
                                evidence_ids=ev_ids,
                            )
                        ],
                    )
                ],
                important_definitions=[],
                examples_and_demonstrations=[],
                key_takeaways=[
                    notes_service.EvidenceClaim(
                        text="1NF eliminates repeating groups.",
                        evidence_ids=ev_ids,
                    )
                ],
                assignments_and_tasks=[
                    notes_service.AssignmentItem(
                        title="Normalize Student Table",
                        description="Convert the unnormalized table to 1NF.",
                        topic="1NF",
                        due_date="Friday",
                        submission_method="LMS",
                        instructions="Submit PDF",
                        evidence_ids=["T1"],
                    )
                ],
                announcements=[],
                exam_preparation=notes_service.ExamPrepSection(
                    teacher_emphasized_topics=[],
                    suggested_revision_topics=["Practice 1NF decomposition"],
                    important_questions=[],
                ),
                doubts_and_questions=[],
                quick_revision=notes_service.QuickRevisionSection(
                    takeaways=["1NF requires atomic values"],
                    definitions=["1NF: Atomic attribute values"],
                    formulas=[],
                    topics_to_revise=["First Normal Form"],
                ),
                unclear_points=[],
            )

        with (
            patch.dict(os.environ, {"GROQ_API_KEY": "test-key"}),
            patch(
                "app.services.rag_service.embed_query",
                return_value=[0.5] * 768,
            ),
            patch.object(
                notes_service,
                "_request_chunk_notes",
                side_effect=fake_request_chunk_notes,
            ),
        ):
            with_rag = asyncio.run(
                notes_service.generate_transcript_notes(
                    transcript=[{"text": "Today we learn First Normal Form."}],
                    lecture_title="Normalization",
                    subject_name="DBMS",
                    lecture_date="2026-10-11",
                    rag_client=fake_client,
                    subject_id=12,
                    material_metadata={
                        ("subject", 5): {
                            "id": 5,
                            "file_name": "dbms_unit1.pdf",
                            "file_url": "https://example.com/dbms_unit1.pdf",
                        }
                    },
                )
            )
            without_rag = asyncio.run(
                notes_service.generate_transcript_notes(
                    transcript=[{"text": "Today we learn First Normal Form."}],
                    lecture_title="Normalization",
                    subject_name="DBMS",
                    rag_client=fake_client,
                    subject_id=12,
                    material_metadata={},
                )
            )

        self.assertEqual(with_rag.content["schema_version"], 2)
        self.assertIn("pdf_sources", with_rag.content)
        self.assertEqual(
            with_rag.content["pdf_sources"]["P1"]["file_name"],
            "dbms_unit1.pdf",
        )
        self.assertEqual(with_rag.content["pdf_sources"]["P1"]["page_number"], 3)
        self.assertIn(
            "P1",
            with_rag.content["lecture_overview"]["summary"]["evidence_ids"],
        )
        self.assertEqual(
            with_rag.content["assignments_and_tasks"][0]["due_date"], "Friday"
        )
        self.assertNotIn("pdf_sources", without_rag.content)

    def test_06_atomic_reindex_failure_preserves_entire_previous_index(self):
        fake_client = _FakeSupabaseClient()
        # Seed 200 active chunks for subject material 9
        for i in range(200):
            fake_client.embeddings_rows.append(
                {
                    "id": i + 1,
                    "subject_material_id": 9,
                    "chunk_index": i,
                    "content": f"Old chunk {i}",
                    "page_number": 1,
                    "slide_number": 1,
                    "embedding": [0.1] * 768,
                    "index_run_id": "initial-run",
                    "is_active": True,
                }
            )

        # Build 150-paragraph text -> 2 batches (100 + 50); fail on batch 2 insert
        new_text = "\n".join(f"New chunk {i}" for i in range(150)).encode("utf-8")
        new_chunks = [
            {
                "chunk_index": i,
                "content": f"New chunk {i}",
                "page_number": None,
                "slide_number": None,
            }
            for i in range(150)
        ]
        fake_client.fail_on_insert_call = [0, 2]

        with (
            patch("app.supabase_client.get_user_client", return_value=fake_client),
            patch(
                "app.services.rag_service._chunk_plain_text",
                return_value=new_chunks,
            ),
            patch(
                "app.services.rag_service.embed_documents",
                side_effect=lambda texts: [[0.9] * 768 for _ in texts],
            ),
        ):
            rag_service.index_material(
                material_id=9,
                material_type="subject",
                file_url="https://example.supabase.co/subjects/9/notes.txt",
                access_token="user-jwt",
                file_bytes=new_text,
                file_name="notes.txt",
            )

        # Entire 200-chunk previous index must remain completely unchanged; no staged leftovers.
        self.assertEqual(len(fake_client.embeddings_rows), 200)
        self.assertTrue(all(r["is_active"] is True for r in fake_client.embeddings_rows))
        self.assertEqual(
            [r["content"] for r in fake_client.embeddings_rows],
            [f"Old chunk {i}" for i in range(200)],
        )

        # Now allow all batches to succeed: 150 new active chunks, zero duplicates/staging.
        fake_client.fail_on_insert_call = None
        with (
            patch("app.supabase_client.get_user_client", return_value=fake_client),
            patch(
                "app.services.rag_service._chunk_plain_text",
                return_value=new_chunks,
            ),
            patch(
                "app.services.rag_service.embed_documents",
                side_effect=lambda texts: [[0.9] * 768 for _ in texts],
            ),
        ):
            rag_service.index_material(
                material_id=9,
                material_type="subject",
                file_url="https://example.supabase.co/subjects/9/notes.txt",
                access_token="user-jwt",
                file_bytes=new_text,
                file_name="notes.txt",
            )

        self.assertEqual(len(fake_client.embeddings_rows), 150)
        self.assertTrue(all(r["is_active"] is True for r in fake_client.embeddings_rows))
        self.assertEqual(
            [r["content"] for r in fake_client.embeddings_rows],
            [f"New chunk {i}" for i in range(150)],
        )
        self.assertEqual(
            len({r["chunk_index"] for r in fake_client.embeddings_rows}),
            150,
        )

    def test_07_concurrent_reindexing_serializes_without_duplicates(self):
        fake_client = _FakeSupabaseClient()

        with (
            patch("app.supabase_client.get_user_client", return_value=fake_client),
            patch(
                "app.services.rag_service.embed_documents",
                side_effect=lambda texts: [[0.3] * 768 for _ in texts],
            ),
        ):
            t1 = threading.Thread(
                target=rag_service.index_material,
                kwargs={
                    "material_id": 55,
                    "material_type": "lecture",
                    "file_url": "https://example.supabase.co/lectures/55/a.txt",
                    "access_token": "user-jwt",
                    "file_bytes": b"Run A line 1\n\nRun A line 2",
                    "file_name": "a.txt",
                },
            )
            t2 = threading.Thread(
                target=rag_service.index_material,
                kwargs={
                    "material_id": 55,
                    "material_type": "lecture",
                    "file_url": "https://example.supabase.co/lectures/55/b.txt",
                    "access_token": "user-jwt",
                    "file_bytes": b"Run B line 1\n\nRun B line 2",
                    "file_name": "b.txt",
                },
            )
            t1.start()
            t2.start()
            t1.join()
            t2.join()

        active_rows = [
            r
            for r in fake_client.embeddings_rows
            if r.get("lecture_material_id") == 55 and r.get("is_active") is True
        ]
        staged_rows = [
            r
            for r in fake_client.embeddings_rows
            if r.get("lecture_material_id") == 55 and r.get("is_active") is False
        ]
        self.assertEqual(len(active_rows), 1)
        self.assertEqual(len(staged_rows), 0)


if __name__ == "__main__":
    unittest.main()
