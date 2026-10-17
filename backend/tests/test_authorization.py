"""Per-user data isolation tests for the subjects / lectures / materials API.

These tests exercise the REAL FastAPI route handlers and the REAL data-access
functions in app.supabase_client. Only the Supabase network client and the JWT
issuer are replaced:

  * a local JWKS endpoint stands in for Supabase's, so app.auth.verify_token
    performs genuine ES256 signature, audience and issuer verification;
  * an in-memory table store stands in for Postgres. Critically, the store
    applies NO row-level security, so every pass below is earned by the
    application-layer ownership checks alone. If RLS is later enabled these
    tests must still pass (they assert the same outcome RLS would produce).

Run from the backend/ directory:
    python -m unittest tests.test_authorization -v
"""

import base64
import json
import os
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec

# --- Stand up a local JWKS server BEFORE importing app modules ----------------

_PORT = 8931
_BASE = f"http://127.0.0.1:{_PORT}"
_KID = "test-signing-key"

_PRIV = ec.generate_private_key(ec.SECP256R1())
_PUB = _PRIV.public_key().public_numbers()
_PEM = _PRIV.private_bytes(
    serialization.Encoding.PEM,
    serialization.PrivateFormat.PKCS8,
    serialization.NoEncryption(),
)


def _b64url(n, length):
    return base64.urlsafe_b64encode(n.to_bytes(length, "big")).decode().rstrip("=")


_JWKS = {"keys": [{
    "kty": "EC", "crv": "P-256", "use": "sig", "alg": "ES256", "kid": _KID,
    "x": _b64url(_PUB.x, 32), "y": _b64url(_PUB.y, 32),
}]}


class _JwksHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps(_JWKS).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


_SERVER = HTTPServer(("127.0.0.1", _PORT), _JwksHandler)
threading.Thread(target=_SERVER.serve_forever, daemon=True).start()
time.sleep(0.3)

# app.auth and app.supabase_client read these at import time.
os.environ["SUPABASE_URL"] = _BASE
os.environ["SUPABASE_KEY"] = "test-anon-key"

# Prevent the Whisper model from downloading during import of the WS router.
import faster_whisper  # noqa: E402

faster_whisper.WhisperModel = lambda *a, **k: object()

from fastapi.testclient import TestClient  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from app import supabase_client  # noqa: E402
from app.main import app  # noqa: E402
from app.routers import notes as notes_router  # noqa: E402
from app.routers import transcribe_ws as transcribe_ws_router  # noqa: E402
from app.services.notes_service import GeneratedNotes  # noqa: E402


# --- In-memory stand-in for Postgres (NO row-level security applied) ----------

class FakeTable:
    def __init__(self, rows, next_id):
        self._rows = rows
        self._next_id = next_id
        self._filters = []
        self._ordered = None

    def select(self, *args, **kwargs):
        return self

    def eq(self, column, value):
        self._filters.append((column, value))
        return self

    def order(self, column, desc=False):
        self._ordered = (column, desc)
        return self

    def _matching(self):
        out = []
        for row in self._rows:
            if all(row.get(col) == val for col, val in self._filters):
                out.append(dict(row))
        if self._ordered:
            col, desc = self._ordered
            out.sort(key=lambda r: (r.get(col) is None, r.get(col)), reverse=desc)
        return out

    def execute(self):
        class Result:
            pass

        res = Result()
        res.data = self._matching()
        res.count = len(res.data)
        return res

    # --- write side ---

    def insert(self, payload):
        row = dict(payload)
        row["id"] = self._next_id[0]
        self._next_id[0] += 1
        row.setdefault("created_at", "2026-01-01T00:00:00")
        self._rows.append(row)
        self._filters = []
        self._result = [dict(row)]
        return self

    def update(self, payload):
        self._pending_update = payload
        return self

    def delete(self):
        self._pending_delete = True
        return self

    def upsert(self, payload, on_conflict=None):
        self._pending_upsert = (dict(payload), on_conflict or "id")
        return self

    # insert/update/delete all terminate in execute(), so patch it once
    def _finalize(self):
        pass


def _make_table(rows, next_id):
    table = FakeTable(rows, next_id)
    original_execute = table.execute

    def execute():
        if getattr(table, "_pending_update", None) is not None:
            matched = table._matching()
            for row in matched:
                row.update(table._pending_update)
            table._pending_update = None

            class R:
                data = matched
                count = len(matched)

            return R()
        if getattr(table, "_pending_delete", False):
            matched = table._matching()
            ids = {r["id"] for r in matched}
            table._rows[:] = [r for r in table._rows if r["id"] not in ids]
            table._pending_delete = False

            class R:
                data = matched
                count = len(matched)

            return R()
        if getattr(table, "_pending_upsert", None) is not None:
            payload, conflict_column = table._pending_upsert
            table._pending_upsert = None
            matching = next(
                (row for row in table._rows if row.get(conflict_column) == payload.get(conflict_column)),
                None,
            )
            if matching is None:
                payload.setdefault("id", table._next_id[0])
                table._next_id[0] += 1
                table._rows.append(payload)
                result = [dict(payload)]
            else:
                matching.update(payload)
                result = [dict(matching)]

            class R:
                data = result
                count = len(result)

            return R()
        if getattr(table, "_result", None) is not None:
            inserted = table._result
            table._result = None

            class R:
                data = inserted
                count = len(inserted)

            return R()
        return original_execute()

    table.execute = execute
    return table


class FakeClient:
    """Mimics the supabase-py client. Deliberately enforces NO RLS."""

    def __init__(self):
        self.tables = {
            "subjects": [],
            "lectures": [],
            "subject_materials": [],
            "lecture_materials": [],
            "lecture_notes": [],
            "teacher_voice_profiles": [],
        }
        self._ids = {name: [1] for name in self.tables}

    def table(self, name):
        return _make_table(self.tables[name], self._ids[name])

    class storage:
        @staticmethod
        def from_(bucket):
            class Bucket:
                def upload(self, *a, **k):
                    return None

                def get_public_url(self, path):
                    return f"https://fake.storage/{path}"

                def remove(self, paths):
                    return None

            return Bucket()


# --- Fixtures -----------------------------------------------------------------

USER_A = "11111111-1111-4111-8111-111111111111"
USER_B = "22222222-2222-4222-8222-222222222222"
_NOW = int(time.time())


def make_token(sub):
    return jwt.encode(
        {
            "sub": sub,
            "aud": "authenticated",
            "role": "authenticated",
            "iss": f"{_BASE}/auth/v1",
            "iat": _NOW,
            "exp": _NOW + 3600,
        },
        _PEM,
        algorithm="ES256",
        headers={"kid": _KID},
    )


FAKE = FakeClient()
supabase_client.get_user_client = lambda token: FAKE

CLIENT = TestClient(app)
AUTH_A = {"Authorization": f"Bearer {make_token(USER_A)}"}
AUTH_B = {"Authorization": f"Bearer {make_token(USER_B)}"}


class IsolationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # USER A: Subject A -> Lecture A
        r = CLIENT.post("/api/subjects", json={"name": "Subject A"}, headers=AUTH_A)
        assert r.status_code == 200, r.text
        cls.subject_a = r.json()["id"]
        r = CLIENT.post(
            f"/api/subjects/{cls.subject_a}/lectures", json={"title": "Lecture A"},
            headers=AUTH_A,
        )
        assert r.status_code == 200, r.text
        cls.lecture_a = r.json()["id"]

        # USER B: Subject B -> Lecture B
        r = CLIENT.post("/api/subjects", json={"name": "Subject B"}, headers=AUTH_B)
        assert r.status_code == 200, r.text
        cls.subject_b = r.json()["id"]
        r = CLIENT.post(
            f"/api/subjects/{cls.subject_b}/lectures", json={"title": "Lecture B"},
            headers=AUTH_B,
        )
        assert r.status_code == 200, r.text
        cls.lecture_b = r.json()["id"]

    # ---- 1. authentication ----

    def test_01_unauthenticated_requests_rejected(self):
        self.assertEqual(CLIENT.get("/api/subjects").status_code, 401)
        self.assertEqual(
            CLIENT.get("/api/subjects", headers={"Authorization": "Bearer junk"}).status_code,
            401,
        )

    # ---- 2. listing isolation ----

    def test_02_a_sees_only_subject_a(self):
        data = CLIENT.get("/api/subjects", headers=AUTH_A).json()
        names = sorted(s["name"] for s in data)
        self.assertEqual(names, ["Subject A"])

    def test_03_b_sees_only_subject_b(self):
        data = CLIENT.get("/api/subjects", headers=AUTH_B).json()
        names = sorted(s["name"] for s in data)
        self.assertEqual(names, ["Subject B"])

    def test_04_a_cannot_see_lecture_b_in_listing(self):
        data = CLIENT.get("/api/subjects", headers=AUTH_A).json()
        lecture_ids = [l["id"] for s in data for l in s.get("lectures", [])]
        self.assertNotIn(self.lecture_b, lecture_ids)
        self.assertIn(self.lecture_a, lecture_ids)

    # ---- 3. ownership written from the JWT, never the client ----

    def test_05_ownership_derived_from_jwt_not_request_body(self):
        # A client-supplied user_id must be ignored entirely.
        r = CLIENT.post(
            "/api/subjects",
            json={"name": "Spoofed", "user_id": USER_B},
            headers=AUTH_A,
        )
        self.assertEqual(r.status_code, 200)
        row = next(s for s in FAKE.tables["subjects"] if s["name"] == "Spoofed")
        self.assertEqual(row["user_id"], USER_A)

    # ---- 4. direct access by ID ----

    def test_06_b_cannot_get_lecture_a_by_id(self):
        r = CLIENT.get(f"/api/lectures/{self.lecture_a}", headers=AUTH_B)
        self.assertEqual(r.status_code, 404)

    def test_07_a_can_get_lecture_a_by_id(self):
        r = CLIENT.get(f"/api/lectures/{self.lecture_a}", headers=AUTH_A)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["title"], "Lecture A")

    def test_08_b_cannot_patch_lecture_a_title(self):
        r = CLIENT.patch(
            f"/api/lectures/{self.lecture_a}/title",
            json={"title": "Hijacked"},
            headers=AUTH_B,
        )
        self.assertEqual(r.status_code, 404)
        still = CLIENT.get(f"/api/lectures/{self.lecture_a}", headers=AUTH_A).json()
        self.assertEqual(still["title"], "Lecture A")

    def test_09_b_cannot_patch_lecture_a_duration(self):
        r = CLIENT.patch(
            f"/api/lectures/{self.lecture_a}/duration",
            json={"duration_seconds": 999},
            headers=AUTH_B,
        )
        self.assertEqual(r.status_code, 404)

    def test_10_b_cannot_delete_lecture_a(self):
        r = CLIENT.delete(f"/api/lectures/{self.lecture_a}", headers=AUTH_B)
        self.assertEqual(r.status_code, 404)
        self.assertEqual(
            CLIENT.get(f"/api/lectures/{self.lecture_a}", headers=AUTH_A).status_code, 200
        )

    def test_11_b_cannot_rename_subject_a(self):
        r = CLIENT.patch(
            f"/api/subjects/{self.subject_a}/name",
            json={"name": "Stolen"},
            headers=AUTH_B,
        )
        self.assertEqual(r.status_code, 404)

    def test_12_b_cannot_delete_subject_a(self):
        r = CLIENT.delete(f"/api/subjects/{self.subject_a}", headers=AUTH_B)
        self.assertEqual(r.status_code, 404)
        names = [s["name"] for s in CLIENT.get("/api/subjects", headers=AUTH_A).json()]
        self.assertIn("Subject A", names)

    # ---- 5. cross-user creation ----

    def test_13_b_cannot_create_lecture_under_subject_a(self):
        r = CLIENT.post(
            f"/api/subjects/{self.subject_a}/lectures",
            json={"title": "Intruder"},
            headers=AUTH_B,
        )
        self.assertEqual(r.status_code, 404)

    # ---- 6. materials ----

    def test_14_b_cannot_read_subject_a_materials_panel(self):
        r = CLIENT.get(f"/api/subjects/{self.subject_a}/materials-panel", headers=AUTH_B)
        self.assertEqual(r.status_code, 404)

    def test_15_a_can_read_own_materials_panel(self):
        r = CLIENT.get(f"/api/subjects/{self.subject_a}/materials-panel", headers=AUTH_A)
        self.assertEqual(r.status_code, 200)
        self.assertIn("subject_materials", r.json())

    def test_16_b_cannot_upload_to_subject_a(self):
        r = CLIENT.post(
            f"/api/subjects/{self.subject_a}/materials",
            files={"file": ("x.txt", b"hello", "text/plain")},
            headers=AUTH_B,
        )
        self.assertEqual(r.status_code, 404)

    def test_17_b_cannot_upload_to_lecture_a(self):
        r = CLIENT.post(
            f"/api/lectures/{self.lecture_a}/materials",
            files={"file": ("x.txt", b"hello", "text/plain")},
            headers=AUTH_B,
        )
        self.assertEqual(r.status_code, 404)

    # ---- 7. no ownership leakage in the error ----

    def test_18_foreign_and_missing_resources_are_indistinguishable(self):
        foreign = CLIENT.get(f"/api/lectures/{self.lecture_a}", headers=AUTH_B)
        missing = CLIENT.get("/api/lectures/999999", headers=AUTH_B)
        self.assertEqual(foreign.status_code, missing.status_code)
        self.assertEqual(foreign.json(), missing.json())

    # ---- 8. the data layer itself ----

    def test_19_data_layer_filters_subjects_by_user(self):
        rows_a = supabase_client.list_subjects_with_lectures(FAKE, USER_A)
        rows_b = supabase_client.list_subjects_with_lectures(FAKE, USER_B)
        self.assertTrue(all(r["user_id"] == USER_A for r in rows_a))
        self.assertTrue(all(r["user_id"] == USER_B for r in rows_b))
        self.assertFalse({r["id"] for r in rows_a} & {r["id"] for r in rows_b})

    def test_20_get_owned_lecture_rejects_foreign_lecture(self):
        self.assertIsNone(
            supabase_client.get_owned_lecture(FAKE, USER_B, self.lecture_a)
        )
        self.assertIsNotNone(
            supabase_client.get_owned_lecture(FAKE, USER_A, self.lecture_a)
        )

    # ---- 9. authenticated transcription WebSocket protocol ----

    def test_21_websocket_authenticates_before_ready_and_stops_cleanly(self):
        with CLIENT.websocket_connect(
            f"/ws/transcribe?lecture_id={self.lecture_a}"
        ) as websocket:
            websocket.send_text(make_token(USER_A))
            ready = websocket.receive_json()
            self.assertEqual(ready["type"], "ready")
            self.assertEqual(ready["lecture_id"], self.lecture_a)

            websocket.send_text(json.dumps({"type": "stop"}))
            stopped = websocket.receive_json()
            self.assertEqual(stopped["type"], "stopped")
            self.assertEqual(stopped["processed_windows"], 0)

    def test_22_websocket_rejects_invalid_auth_before_ready(self):
        with self.assertRaises(WebSocketDisconnect) as caught:
            with CLIENT.websocket_connect(
                f"/ws/transcribe?lecture_id={self.lecture_a}"
            ) as websocket:
                websocket.send_text("not-a-valid-access-token")
                websocket.receive_json()

        self.assertEqual(caught.exception.code, 4401)

    def test_23_websocket_rejects_a_foreign_lecture_before_ready(self):
        with self.assertRaises(WebSocketDisconnect) as caught:
            with CLIENT.websocket_connect(
                f"/ws/transcribe?lecture_id={self.lecture_a}"
            ) as websocket:
                websocket.send_text(make_token(USER_B))
                websocket.receive_json()

        self.assertEqual(caught.exception.code, 4404)

    def test_24_final_audio_is_persisted_before_stopped_acknowledgement(self):
        import wave
        import io
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"\x00\x00")
        minimal_wav = buf.getvalue()

        events = []
        original_transcribe = transcribe_ws_router.transcribe_wav
        original_append = supabase_client.append_transcript_entry_for_user

        def fake_transcribe(_wav_path):
            events.append("transcribed")
            return {
                "text": "private final lecture words",
                "segments": [{
                    "start": 0.0,
                    "end": 1.0,
                    "text": "private final lecture words"
                }]
            }

        def fake_append(_client, user_id, lecture_id, text, source):
            events.append(("persisted", user_id, lecture_id, text, source))
            return True

        transcribe_ws_router.transcribe_wav = fake_transcribe
        supabase_client.append_transcript_entry_for_user = fake_append
        try:
            with CLIENT.websocket_connect(
                f"/ws/transcribe?lecture_id={self.lecture_a}"
            ) as websocket:
                websocket.send_text(make_token(USER_A))
                self.assertEqual(websocket.receive_json()["type"], "ready")

                # Send valid WAV bytes, then stop immediately, to verify that wire
                # ordering processes the final binary frame before the stopped
                # acknowledgement.
                websocket.send_bytes(minimal_wav)
                websocket.send_text(json.dumps({"type": "stop"}))

                transcript = websocket.receive_json()
                self.assertEqual(transcript["type"], "transcript")
                self.assertEqual(transcript["source"], "lecture_audio")
                self.assertEqual(transcript["text"], "T1 private final lecture words")

                stopped = websocket.receive_json()
                self.assertEqual(stopped["type"], "stopped")
                self.assertEqual(stopped["processed_windows"], 1)

            self.assertEqual(events[0], "transcribed")
            self.assertEqual(events[1][0], "persisted")
            self.assertEqual(events[1][1], USER_A)
            self.assertEqual(events[1][2], self.lecture_a)
            self.assertEqual(events[1][4], "lecture_audio")
        finally:
            transcribe_ws_router.transcribe_wav = original_transcribe
            supabase_client.append_transcript_entry_for_user = original_append

    # ---- 10. versioned Smart Notes authorization and persistence ----

    def test_25_b_cannot_list_notes_for_lecture_a(self):
        response = CLIENT.get(
            f"/api/lectures/{self.lecture_a}/notes", headers=AUTH_B
        )
        self.assertEqual(response.status_code, 404)

    def test_26_notes_generation_requires_transcript_evidence(self):
        response = CLIENT.post(
            f"/api/lectures/{self.lecture_a}/notes/generate", headers=AUTH_A
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("transcript", response.json()["detail"].lower())

    def test_27_a_can_generate_and_reopen_an_owned_note_version(self):
        lecture = next(
            row for row in FAKE.tables["lectures"] if row["id"] == self.lecture_a
        )
        lecture["transcript"] = [
            {"text": "A grounded engineering concept", "source": "lecture_audio"}
        ]

        content = {
            "language": "English",
            "summary": {
                "text": "Grounded summary",
                "evidence_ids": ["T1"],
            },
            "sections": [
                {
                    "heading": "Concept",
                    "points": [
                        {
                            "text": "Grounded point",
                            "evidence_ids": ["T1"],
                        }
                    ],
                }
            ],
            "key_terms": [],
            "formulas": [],
            "unclear_points": [],
        }

        original_generate = notes_router.generate_transcript_notes

        async def fake_generate(
            transcript,
            lecture_title="",
            *,
            rag_client=None,
            subject_id=None,
            material_metadata=None,
        ):
            self.assertEqual(transcript, lecture["transcript"])
            return GeneratedNotes(
                content=content,
                source_entry_count=1,
                source_fingerprint="a" * 64,
                provider="groq",
                model="openai/gpt-oss-120b",
            )

        notes_router.generate_transcript_notes = fake_generate
        try:
            generated = CLIENT.post(
                f"/api/lectures/{self.lecture_a}/notes/generate", headers=AUTH_A
            )
            self.assertEqual(generated.status_code, 200, generated.text)
            note = generated.json()
            self.assertEqual(note["content"], content)
            self.assertEqual(note["lecture_id"], self.lecture_a)
            self.assertEqual(note["language_mode"], "preserve")

            reopened = CLIENT.get(
                f"/api/lectures/{self.lecture_a}/notes", headers=AUTH_A
            )
            self.assertEqual(reopened.status_code, 200)
            self.assertEqual(len(reopened.json()), 1)
            self.assertEqual(reopened.json()[0]["id"], note["id"])

            hidden = CLIENT.get(
                f"/api/lectures/{self.lecture_a}/notes", headers=AUTH_B
            )
            self.assertEqual(hidden.status_code, 404)
        finally:
            notes_router.generate_transcript_notes = original_generate

    def test_28_teacher_voice_enrollment_is_subject_scoped_and_replaceable(self):
        from unittest.mock import patch

        profile_endpoint = f"/api/subjects/{self.subject_a}/teacher-voice"
        self.assertEqual(
            CLIENT.get(profile_endpoint, headers=AUTH_A).json(),
            {"enrolled": False, "enrolled_at": None},
        )

        with patch(
            "app.services.teacher_voice_service.create_teacher_embedding",
            return_value=[1.0, 0.0, 0.0],
        ):
            saved = CLIENT.post(
                profile_endpoint,
                files={"file": ("teacher.webm", b"sample-audio", "audio/webm")},
                headers=AUTH_A,
            )
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertTrue(saved.json()["enrolled"])
        row = next(
            item for item in FAKE.tables["teacher_voice_profiles"]
            if item["subject_id"] == self.subject_a
        )
        self.assertEqual(row["embedding"], [1.0, 0.0, 0.0])

        foreign = CLIENT.get(profile_endpoint, headers=AUTH_B)
        self.assertEqual(foreign.status_code, 404)

        with patch(
            "app.services.teacher_voice_service.create_teacher_embedding",
            return_value=[0.0, 1.0, 0.0],
        ):
            replaced = CLIENT.post(
                profile_endpoint,
                files={"file": ("teacher.webm", b"sample-audio-2", "audio/webm")},
                headers=AUTH_A,
            )
        self.assertEqual(replaced.status_code, 200, replaced.text)
        rows = [
            item for item in FAKE.tables["teacher_voice_profiles"]
            if item["subject_id"] == self.subject_a
        ]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["embedding"], [0.0, 1.0, 0.0])

        deleted = CLIENT.delete(profile_endpoint, headers=AUTH_A)
        self.assertEqual(deleted.status_code, 200, deleted.text)
        self.assertFalse(CLIENT.get(profile_endpoint, headers=AUTH_A).json()["enrolled"])


def tearDownModule():
    _SERVER.shutdown()


if __name__ == "__main__":
    unittest.main(verbosity=2)
