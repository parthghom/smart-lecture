"""Supabase data access.

Every function takes an authenticated ``client`` whose requests carry the
caller's JWT, so row-level security scopes all data to that user. Ownership
columns are set from the verified user id — never trusted from the frontend.
"""

import mimetypes
import os
import uuid

from dotenv import load_dotenv
from supabase import Client, ClientOptions, create_client

load_dotenv()

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_KEY"]  # anon key — safe on the backend

MATERIALS_BUCKET = "course-materials"


def get_user_client(access_token: str) -> Client:
    """Build a Supabase client that sends the user's JWT on every request."""
    return create_client(
        SUPABASE_URL,
        SUPABASE_KEY,
        options=ClientOptions(headers={"Authorization": f"Bearer {access_token}"}),
    )


# ---------- Owner-scoped helpers (application-layer authorization) ----------
#
# Row-level security is the primary boundary; these helpers are defense in
# depth so a dropped or misconfigured policy cannot expose another user's data.
# Every function returns None/False both when the row does not exist AND when
# it belongs to someone else, so callers cannot distinguish the two cases and
# no ownership information is leaked.

def get_owned_subject(client: Client, user_id: str, subject_id: int):
    """Return the subject only if it exists and is owned by ``user_id``."""
    res = (
        client.table("subjects")
        .select("*")
        .eq("id", subject_id)
        .eq("user_id", user_id)
        .execute()
    )
    return res.data[0] if res.data else None


def subject_owned_by_user(client: Client, user_id: str, subject_id: int) -> bool:
    return get_owned_subject(client, user_id, subject_id) is not None


def get_owned_lecture(client: Client, user_id: str, lecture_id: int):
    """Return the lecture only if its parent subject is owned by ``user_id``."""
    res = (
        client.table("lectures")
        .select("*")
        .eq("id", lecture_id)
        .execute()
    )
    if not res.data:
        return None
    lecture = res.data[0]
    if not subject_owned_by_user(client, user_id, lecture.get("subject_id")):
        return None
    return lecture


# ---------- Subjects ----------

def list_subjects_with_lectures(client: Client, user_id: str):
    subjects = (
        client.table("subjects")
        .select("*")
        .eq("user_id", user_id)
        .order("created_at", desc=False)
        .execute()
        .data
    )
    result = []
    for s in subjects:
        lectures = (
            client.table("lectures")
            .select("id, subject_id, title, created_at, duration_seconds")
            .eq("subject_id", s["id"])
            .order("created_at", desc=True)
            .execute()
            .data
        )
        result.append({**s, "lectures": lectures})
    return result


def create_subject(client: Client, user_id: str, name: str):
    res = client.table("subjects").insert({"name": name, "user_id": user_id}).execute()
    return res.data[0]["id"]


# ---------- Subject-scoped teacher voice enrollment ----------

def get_teacher_voice_profile(client: Client, subject_id: int):
    res = (
        client.table("teacher_voice_profiles")
        .select("subject_id, embedding, enrolled_at")
        .eq("subject_id", subject_id)
        .execute()
    )
    return res.data[0] if res.data else None


def save_teacher_voice_profile(client: Client, subject_id: int, embedding: list[float]):
    from datetime import datetime, timezone

    res = (
        client.table("teacher_voice_profiles")
        .upsert(
            {
                "subject_id": subject_id,
                "embedding": embedding,
                "enrolled_at": datetime.now(timezone.utc).isoformat(),
            },
            on_conflict="subject_id",
        )
        .execute()
    )
    return res.data[0] if res.data else None


def delete_teacher_voice_profile(client: Client, subject_id: int) -> bool:
    res = (
        client.table("teacher_voice_profiles")
        .delete()
        .eq("subject_id", subject_id)
        .execute()
    )
    return bool(res.data)


# ---------- Lectures ----------

def create_lecture(client: Client, subject_id: int, title: str):
    res = (
        client.table("lectures")
        .insert({"subject_id": subject_id, "title": title, "transcript": []})
        .execute()
    )
    return res.data[0]["id"]


def get_lecture(client: Client, lecture_id: int):
    res = client.table("lectures").select("*").eq("id", lecture_id).execute()
    if not res.data:
        return None
    return res.data[0]


def append_transcript_entry(
    client: Client, lecture_id: int, text: str, source: str = "lecture_audio"
):
    """Append one captured transcript block using a neutral source label.

    Historical rows may still contain ``isTeacher``. The live pipeline has no
    speaker-identification step, so new rows must not claim that every captured
    voice is the teacher.
    """
    lecture = get_lecture(client, lecture_id)
    if lecture is None:
        return
    entries = lecture["transcript"] or []
    entries.append({"text": text, "source": source})
    client.table("lectures").update({"transcript": entries}).eq("id", lecture_id).execute()


def update_lecture_duration(client: Client, lecture_id: int, duration_seconds: int):
    client.table("lectures").update(
        {"duration_seconds": duration_seconds}
    ).eq("id", lecture_id).execute()


def rename_lecture(client: Client, lecture_id: int, title: str):
    client.table("lectures").update({"title": title}).eq("id", lecture_id).execute()


def count_lectures_for_subject(client: Client, subject_id: int) -> int:
    res = (
        client.table("lectures")
        .select("id", count="exact")
        .eq("subject_id", subject_id)
        .execute()
    )
    return res.count or 0


# ---------- Owner-scoped lecture operations ----------

def create_lecture_for_user(client: Client, user_id: str, subject_id: int, title: str):
    """Create a lecture only if the parent subject belongs to ``user_id``."""
    if not subject_owned_by_user(client, user_id, subject_id):
        return None
    return create_lecture(client, subject_id, title)


def rename_lecture_for_user(client: Client, user_id: str, lecture_id: int, title: str) -> bool:
    if get_owned_lecture(client, user_id, lecture_id) is None:
        return False
    rename_lecture(client, lecture_id, title)
    return True


def update_lecture_duration_for_user(
    client: Client, user_id: str, lecture_id: int, duration_seconds: int
) -> bool:
    if get_owned_lecture(client, user_id, lecture_id) is None:
        return False
    update_lecture_duration(client, lecture_id, duration_seconds)
    return True


def append_transcript_entry_for_user(
    client: Client,
    user_id: str,
    lecture_id: int,
    text: str,
    source: str = "lecture_audio",
) -> bool:
    if get_owned_lecture(client, user_id, lecture_id) is None:
        return False
    append_transcript_entry(client, lecture_id, text, source)
    return True


# ---------- Versioned Smart Notes ----------

def list_lecture_notes_for_user(
    client: Client, user_id: str, lecture_id: int
):
    """Return newest-first immutable note versions for an owned lecture."""
    if get_owned_lecture(client, user_id, lecture_id) is None:
        return None
    return (
        client.table("lecture_notes")
        .select("*")
        .eq("lecture_id", lecture_id)
        .order("created_at", desc=True)
        .execute()
        .data
    )


def create_lecture_note_for_user(
    client: Client,
    user_id: str,
    lecture_id: int,
    content: dict,
    provider: str,
    model: str,
    language_mode: str,
    source_entry_count: int,
    source_fingerprint: str,
):
    """Persist a new note version only when the lecture belongs to the user."""
    if get_owned_lecture(client, user_id, lecture_id) is None:
        return None
    result = (
        client.table("lecture_notes")
        .insert(
            {
                "lecture_id": lecture_id,
                "content": content,
                "provider": provider,
                "model": model,
                "language_mode": language_mode,
                "source_entry_count": source_entry_count,
                "source_fingerprint": source_fingerprint,
            }
        )
        .execute()
    )
    return result.data[0] if result.data else None


def list_lecture_question_sets_for_user(
    client: Client, user_id: str, lecture_id: int
):
    """Return newest-first question sets for an owned lecture."""
    if get_owned_lecture(client, user_id, lecture_id) is None:
        return None
    return (
        client.table("lecture_question_sets")
        .select("*")
        .eq("lecture_id", lecture_id)
        .order("created_at", desc=True)
        .execute()
        .data
    )


def create_lecture_question_set_for_user(
    client: Client,
    user_id: str,
    lecture_id: int,
    content: dict,
    provider: str,
    model: str,
    source_entry_count: int,
    source_fingerprint: str,
):
    """Save a generated question set only when the lecture belongs to the user."""
    if get_owned_lecture(client, user_id, lecture_id) is None:
        return None
    result = (
        client.table("lecture_question_sets")
        .insert(
            {
                "lecture_id": lecture_id,
                "content": content,
                "provider": provider,
                "model": model,
                "source_entry_count": source_entry_count,
                "source_fingerprint": source_fingerprint,
            }
        )
        .execute()
    )
    return result.data[0] if result.data else None


def delete_lecture_for_user(client: Client, user_id: str, lecture_id: int) -> bool:
    if get_owned_lecture(client, user_id, lecture_id) is None:
        return False
    delete_lecture(client, lecture_id)
    return True


# ---------- Materials (subject-level and lecture-level file uploads) ----------

def _upload_file_to_storage(client: Client, folder: str, filename: str, file_bytes: bytes):
    ext = filename.rsplit(".", 1)[-1] if "." in filename else ""
    unique_name = f"{uuid.uuid4().hex}.{ext}" if ext else uuid.uuid4().hex
    storage_path = f"{folder}/{unique_name}"

    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    client.storage.from_(MATERIALS_BUCKET).upload(
        storage_path, file_bytes, {"content-type": content_type}
    )
    public_url = client.storage.from_(MATERIALS_BUCKET).get_public_url(storage_path)
    return storage_path, public_url


def add_subject_material(client: Client, subject_id: int, filename: str, file_bytes: bytes):
    storage_path, file_url = _upload_file_to_storage(
        client, f"subjects/{subject_id}", filename, file_bytes
    )
    file_type = filename.rsplit(".", 1)[-1].upper() if "." in filename else "FILE"
    res = (
        client.table("subject_materials")
        .insert(
            {
                "subject_id": subject_id,
                "file_name": filename,
                "file_type": file_type,
                "storage_path": storage_path,
                "file_url": file_url,
            }
        )
        .execute()
    )
    return res.data[0]


def add_lecture_material(client: Client, lecture_id: int, filename: str, file_bytes: bytes):
    storage_path, file_url = _upload_file_to_storage(
        client, f"lectures/{lecture_id}", filename, file_bytes
    )
    file_type = filename.rsplit(".", 1)[-1].upper() if "." in filename else "FILE"
    res = (
        client.table("lecture_materials")
        .insert(
            {
                "lecture_id": lecture_id,
                "file_name": filename,
                "file_type": file_type,
                "storage_path": storage_path,
                "file_url": file_url,
            }
        )
        .execute()
    )
    return res.data[0]


def list_subject_materials(client: Client, subject_id: int):
    res = (
        client.table("subject_materials")
        .select("*")
        .eq("subject_id", subject_id)
        .order("uploaded_at", desc=True)
        .execute()
    )
    return res.data


def list_lecture_materials(client: Client, lecture_id: int):
    res = (
        client.table("lecture_materials")
        .select("*")
        .eq("lecture_id", lecture_id)
        .order("uploaded_at", desc=True)
        .execute()
    )
    return res.data


def delete_subject_material(client: Client, subject_id: int, material_id: int) -> bool:
    res = (
        client.table("subject_materials")
        .select("id, storage_path")
        .eq("id", material_id)
        .eq("subject_id", subject_id)
        .execute()
    )
    if not res.data:
        return False

    storage_path = res.data[0].get("storage_path")
    if storage_path:
        client.storage.from_(MATERIALS_BUCKET).remove([storage_path])
    client.table("subject_materials").delete().eq("id", material_id).eq(
        "subject_id", subject_id
    ).execute()
    return True


def delete_lecture_material(client: Client, lecture_id: int, material_id: int) -> bool:
    res = (
        client.table("lecture_materials")
        .select("id, storage_path")
        .eq("id", material_id)
        .eq("lecture_id", lecture_id)
        .execute()
    )
    if not res.data:
        return False

    storage_path = res.data[0].get("storage_path")
    if storage_path:
        client.storage.from_(MATERIALS_BUCKET).remove([storage_path])
    client.table("lecture_materials").delete().eq("id", material_id).eq(
        "lecture_id", lecture_id
    ).execute()
    return True


def list_all_materials_for_subject(client: Client, subject_id: int):
    subject_materials = list_subject_materials(client, subject_id)
    lectures = (
        client.table("lectures")
        .select("id, title, created_at")
        .eq("subject_id", subject_id)
        .order("created_at", desc=False)
        .execute()
        .data
    )
    lectures_with_materials = []
    for lec in lectures:
        lectures_with_materials.append(
            {**lec, "materials": list_lecture_materials(client, lec["id"])}
        )
    return {"subject_materials": subject_materials, "lectures": lectures_with_materials}


# ---------- Owner-scoped deletion & renaming ----------

def rename_subject_for_user(client: Client, user_id: str, subject_id: int, name: str) -> bool:
    if not subject_owned_by_user(client, user_id, subject_id):
        return False
    rename_subject(client, subject_id, name)
    return True


def delete_subject_for_user(client: Client, user_id: str, subject_id: int) -> bool:
    if not subject_owned_by_user(client, user_id, subject_id):
        return False
    delete_subject(client, subject_id)
    return True


# ---------- Owner-scoped material access ----------

def add_subject_material_for_user(
    client: Client, user_id: str, subject_id: int, filename: str, file_bytes: bytes
):
    if not subject_owned_by_user(client, user_id, subject_id):
        return None
    return add_subject_material(client, subject_id, filename, file_bytes)


def add_lecture_material_for_user(
    client: Client, user_id: str, lecture_id: int, filename: str, file_bytes: bytes
):
    if get_owned_lecture(client, user_id, lecture_id) is None:
        return None
    return add_lecture_material(client, lecture_id, filename, file_bytes)


def list_all_materials_for_subject_for_user(client: Client, user_id: str, subject_id: int):
    """Return the materials panel, or None if the subject is not the caller's."""
    if not subject_owned_by_user(client, user_id, subject_id):
        return None
    return list_all_materials_for_subject(client, subject_id)


def delete_subject_material_for_user(
    client: Client, user_id: str, subject_id: int, material_id: int
) -> bool:
    if not subject_owned_by_user(client, user_id, subject_id):
        return False
    return delete_subject_material(client, subject_id, material_id)


def delete_lecture_material_for_user(
    client: Client, user_id: str, lecture_id: int, material_id: int
) -> bool:
    if get_owned_lecture(client, user_id, lecture_id) is None:
        return False
    return delete_lecture_material(client, lecture_id, material_id)


# ---------- Subject / Lecture Deletion & Renaming ----------

def rename_subject(client: Client, subject_id: int, name: str):
    client.table("subjects").update({"name": name}).eq("id", subject_id).execute()


def delete_lecture(client: Client, lecture_id: int):
    materials = list_lecture_materials(client, lecture_id)
    storage_paths = [m["storage_path"] for m in materials if m.get("storage_path")]
    if storage_paths:
        client.storage.from_(MATERIALS_BUCKET).remove(storage_paths)
    client.table("lecture_materials").delete().eq("lecture_id", lecture_id).execute()
    client.table("lectures").delete().eq("id", lecture_id).execute()


def delete_subject(client: Client, subject_id: int):
    lectures = (
        client.table("lectures").select("id").eq("subject_id", subject_id).execute().data
    )
    for lec in lectures:
        delete_lecture(client, lec["id"])

    materials = list_subject_materials(client, subject_id)
    storage_paths = [m["storage_path"] for m in materials if m.get("storage_path")]
    if storage_paths:
        client.storage.from_(MATERIALS_BUCKET).remove(storage_paths)
    client.table("subject_materials").delete().eq("subject_id", subject_id).execute()
    client.table("subjects").delete().eq("id", subject_id).execute()
