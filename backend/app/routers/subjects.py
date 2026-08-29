"""
REST endpoints for the subject -> lecture hierarchy shown in the sidebar.
All routes require a valid Supabase user (see app/auth.py); data is scoped to
the caller via row-level security.
"""

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from supabase import Client

from app import supabase_client as db
from app.auth import CurrentUser, get_current_user, get_db
from app.utils.logger import get_logger

router = APIRouter(prefix="/api")
logger = get_logger(__name__)


class CreateSubjectRequest(BaseModel):
    name: str


class CreateLectureRequest(BaseModel):
    title: Optional[str] = None


class RenameLectureRequest(BaseModel):
    title: str


class RenameSubjectRequest(BaseModel):
    name: str


class UpdateDurationRequest(BaseModel):
    duration_seconds: int


@router.get("/subjects")
async def get_subjects(client: Client = Depends(get_db)):
    return db.list_subjects_with_lectures(client)


@router.post("/subjects")
async def post_subject(
    body: CreateSubjectRequest,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Subject name cannot be empty")
    subject_id = db.create_subject(client, user.id, name)
    return {"id": subject_id, "name": name}


@router.post("/subjects/{subject_id}/lectures")
async def post_lecture(
    subject_id: int,
    body: CreateLectureRequest,
    client: Client = Depends(get_db),
):
    title = (body.title or "").strip()
    if not title:
        existing_count = db.count_lectures_for_subject(client, subject_id)
        title = f"Lecture {existing_count + 1}"

    lecture_id = db.create_lecture(client, subject_id, title)
    lecture = db.get_lecture(client, lecture_id)
    if lecture is None:
        raise HTTPException(404, "Subject not found")
    return lecture


@router.get("/lectures/{lecture_id}")
async def get_lecture(lecture_id: int, client: Client = Depends(get_db)):
    lecture = db.get_lecture(client, lecture_id)
    if lecture is None:
        raise HTTPException(404, "Lecture not found")
    return lecture


@router.patch("/lectures/{lecture_id}/title")
async def patch_lecture_title(
    lecture_id: int, body: RenameLectureRequest, client: Client = Depends(get_db)
):
    db.rename_lecture(client, lecture_id, body.title.strip())
    return {"ok": True}


@router.patch("/lectures/{lecture_id}/duration")
async def patch_lecture_duration(
    lecture_id: int, body: UpdateDurationRequest, client: Client = Depends(get_db)
):
    db.update_lecture_duration(client, lecture_id, body.duration_seconds)
    return {"ok": True}


@router.patch("/subjects/{subject_id}/name")
async def patch_subject_name(
    subject_id: int, body: RenameSubjectRequest, client: Client = Depends(get_db)
):
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Subject name cannot be empty")
    db.rename_subject(client, subject_id, name)
    return {"ok": True}


@router.delete("/lectures/{lecture_id}")
async def delete_lecture(lecture_id: int, client: Client = Depends(get_db)):
    db.delete_lecture(client, lecture_id)
    return {"ok": True}


@router.delete("/subjects/{subject_id}")
async def delete_subject(subject_id: int, client: Client = Depends(get_db)):
    db.delete_subject(client, subject_id)
    return {"ok": True}
