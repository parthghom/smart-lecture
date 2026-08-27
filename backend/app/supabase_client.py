"""
Supabase client + data access helpers. Replaces the earlier SQLite
version (app/db.py) now that the project is on Supabase Postgres.

The client uses the anon key, which is fine here because the RLS
policies on `subjects`/`lectures` (see the migration) allow full
access unconditionally — this app has no auth/login yet. If auth is
added later, swap in the service_role key and tighten the policies.
"""

import os

from dotenv import load_dotenv
from supabase import create_client, Client

load_dotenv()

SUPABASE_URL = os.environ["SUPABASE_URL"]
SUPABASE_KEY = os.environ["SUPABASE_KEY"]

supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)


# ---------- Subjects ----------

def list_subjects_with_lectures():
    subjects = (
        supabase.table("subjects")
        .select("*")
        .order("created_at", desc=False)
        .execute()
        .data
    )
    result = []
    for s in subjects:
        lectures = (
            supabase.table("lectures")
            .select("id, subject_id, title, created_at, duration_seconds")
            .eq("subject_id", s["id"])
            .order("created_at", desc=True)
            .execute()
            .data
        )
        result.append({**s, "lectures": lectures})
    return result


def create_subject(name: str):
    res = supabase.table("subjects").insert({"name": name}).execute()
    return res.data[0]


# ---------- Lectures ----------

def create_lecture(subject_id: int, title: str):
    res = (
        supabase.table("lectures")
        .insert({"subject_id": subject_id, "title": title, "transcript": []})
        .execute()
    )
    return res.data[0]["id"]


def get_lecture(lecture_id: int):
    res = supabase.table("lectures").select("*").eq("id", lecture_id).execute()
    if not res.data:
        return None
    return res.data[0]


def append_transcript_entry(lecture_id: int, text: str, is_teacher: bool):
    lecture = get_lecture(lecture_id)
    if lecture is None:
        return
    entries = lecture["transcript"] or []
    entries.append({"text": text, "isTeacher": is_teacher})
    supabase.table("lectures").update({"transcript": entries}).eq("id", lecture_id).execute()


def update_lecture_duration(lecture_id: int, duration_seconds: int):
    supabase.table("lectures").update(
        {"duration_seconds": duration_seconds}
    ).eq("id", lecture_id).execute()


def rename_lecture(lecture_id: int, title: str):
    supabase.table("lectures").update({"title": title}).eq("id", lecture_id).execute()

def count_lectures_for_subject(subject_id: int) -> int:
    res = (
        supabase.table("lectures")
        .select("id", count="exact")
        .eq("subject_id", subject_id)
        .execute()
    )
    return res.count or 0

import mimetypes
import uuid

# ---------- Materials (subject-level and lecture-level file uploads) ----------

MATERIALS_BUCKET = "course-materials"


def _upload_file_to_storage(folder: str, filename: str, file_bytes: bytes) -> tuple[str, str]:
    """
    Uploads raw bytes to the course-materials bucket under `folder/`, with
    a UUID-prefixed filename to avoid collisions. Returns (storage_path,
    public_url).
    """
    ext = filename.rsplit(".", 1)[-1] if "." in filename else ""
    unique_name = f"{uuid.uuid4().hex}.{ext}" if ext else uuid.uuid4().hex
    storage_path = f"{folder}/{unique_name}"

    content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
    supabase.storage.from_(MATERIALS_BUCKET).upload(
        storage_path, file_bytes, {"content-type": content_type}
    )
    public_url = supabase.storage.from_(MATERIALS_BUCKET).get_public_url(storage_path)
    return storage_path, public_url


def add_subject_material(subject_id: int, filename: str, file_bytes: bytes):
    storage_path, file_url = _upload_file_to_storage(f"subjects/{subject_id}", filename, file_bytes)
    file_type = filename.rsplit(".", 1)[-1].upper() if "." in filename else "FILE"
    res = (
        supabase.table("subject_materials")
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


def add_lecture_material(lecture_id: int, filename: str, file_bytes: bytes):
    storage_path, file_url = _upload_file_to_storage(f"lectures/{lecture_id}", filename, file_bytes)
    file_type = filename.rsplit(".", 1)[-1].upper() if "." in filename else "FILE"
    res = (
        supabase.table("lecture_materials")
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


def list_subject_materials(subject_id: int):
    res = (
        supabase.table("subject_materials")
        .select("*")
        .eq("subject_id", subject_id)
        .order("uploaded_at", desc=True)
        .execute()
    )
    return res.data


def list_lecture_materials(lecture_id: int):
    res = (
        supabase.table("lecture_materials")
        .select("*")
        .eq("lecture_id", lecture_id)
        .order("uploaded_at", desc=True)
        .execute()
    )
    return res.data


def list_all_materials_for_subject(subject_id: int):
    """
    Everything the uploads panel needs in one call: the subject's own
    materials, plus each of its lectures with their materials nested —
    already ordered so the panel can render top-to-bottom without extra
    client-side sorting.
    """
    subject_materials = list_subject_materials(subject_id)
    lectures = (
        supabase.table("lectures")
        .select("id, title, created_at")
        .eq("subject_id", subject_id)
        .order("created_at", desc=False)
        .execute()
        .data
    )
    lectures_with_materials = []
    for lec in lectures:
        lectures_with_materials.append(
            {**lec, "materials": list_lecture_materials(lec["id"])}
        )
    return {"subject_materials": subject_materials, "lectures": lectures_with_materials}


# ---------- Subject / Lecture Deletion & Renaming ----------

def rename_subject(subject_id: int, name: str):
    supabase.table("subjects").update({"name": name}).eq("id", subject_id).execute()


def delete_lecture(lecture_id: int):
    # 1. Fetch materials for this lecture
    materials = list_lecture_materials(lecture_id)
    storage_paths = [m["storage_path"] for m in materials if m.get("storage_path")]

    # 2. Delete files from Supabase Storage
    if storage_paths:
        supabase.storage.from_(MATERIALS_BUCKET).remove(storage_paths)

    # 3. Delete lecture_materials rows
    supabase.table("lecture_materials").delete().eq("lecture_id", lecture_id).execute()

    # 4. Delete the lecture row itself
    supabase.table("lectures").delete().eq("id", lecture_id).execute()


def delete_subject(subject_id: int):
    # 1. Find all lectures belonging to the subject
    lectures = (
        supabase.table("lectures")
        .select("id")
        .eq("subject_id", subject_id)
        .execute()
        .data
    )
    for lec in lectures:
        delete_lecture(lec["id"])

    # 2. Fetch subject-level materials
    materials = list_subject_materials(subject_id)
    storage_paths = [m["storage_path"] for m in materials if m.get("storage_path")]

    # 3. Delete subject files from Supabase Storage
    if storage_paths:
        supabase.storage.from_(MATERIALS_BUCKET).remove(storage_paths)

    # 4. Delete subject_materials rows
    supabase.table("subject_materials").delete().eq("subject_id", subject_id).execute()

    # 5. Delete the subject row itself
    supabase.table("subjects").delete().eq("id", subject_id).execute()