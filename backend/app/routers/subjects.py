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
async def get_subjects(
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    return db.list_subjects_with_lectures(client, user.id)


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
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    # Refuse before doing any work if the subject is not the caller's. Same 404
    # as a nonexistent subject, so ownership is not leaked.
    if not db.subject_owned_by_user(client, user.id, subject_id):
        raise HTTPException(404, "Subject not found")

    title = (body.title or "").strip()
    if not title:
        existing_count = db.count_lectures_for_subject(client, subject_id)
        title = f"Lecture {existing_count + 1}"

    lecture_id = db.create_lecture_for_user(client, user.id, subject_id, title)
    if lecture_id is None:
        raise HTTPException(404, "Subject not found")
    lecture = db.get_owned_lecture(client, user.id, lecture_id)
    if lecture is None:
        raise HTTPException(404, "Subject not found")
    return lecture


@router.get("/lectures/{lecture_id}")
async def get_lecture(
    lecture_id: int,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    lecture = db.get_owned_lecture(client, user.id, lecture_id)
    if lecture is None:
        raise HTTPException(404, "Lecture not found")
    return lecture


@router.patch("/lectures/{lecture_id}/title")
async def patch_lecture_title(
    lecture_id: int,
    body: RenameLectureRequest,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    if not db.rename_lecture_for_user(client, user.id, lecture_id, body.title.strip()):
        raise HTTPException(404, "Lecture not found")
    return {"ok": True}


@router.patch("/lectures/{lecture_id}/duration")
async def patch_lecture_duration(
    lecture_id: int,
    body: UpdateDurationRequest,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    ok = db.update_lecture_duration_for_user(
        client, user.id, lecture_id, body.duration_seconds
    )
    if not ok:
        raise HTTPException(404, "Lecture not found")
    return {"ok": True}


@router.patch("/subjects/{subject_id}/name")
async def patch_subject_name(
    subject_id: int,
    body: RenameSubjectRequest,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Subject name cannot be empty")
    if not db.rename_subject_for_user(client, user.id, subject_id, name):
        raise HTTPException(404, "Subject not found")
    return {"ok": True}


@router.delete("/lectures/{lecture_id}")
async def delete_lecture(
    lecture_id: int,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    if not db.delete_lecture_for_user(client, user.id, lecture_id):
        raise HTTPException(404, "Lecture not found")
    return {"ok": True}


@router.delete("/subjects/{subject_id}")
async def delete_subject(
    subject_id: int,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    if not db.delete_subject_for_user(client, user.id, subject_id):
        raise HTTPException(404, "Subject not found")
    return {"ok": True}
