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


# ---------- Subjects ----------

def list_subjects_with_lectures(client: Client):
    subjects = (
        client.table("subjects")
        .select("*")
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


def append_transcript_entry(client: Client, lecture_id: int, text: str, is_teacher: bool):
    lecture = get_lecture(client, lecture_id)
    if lecture is None:
        return
    entries = lecture["transcript"] or []
    entries.append({"text": text, "isTeacher": is_teacher})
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
