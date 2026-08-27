"""
REST endpoints for the subject -> lecture hierarchy shown in the sidebar.
Subjects are the folders; lectures are the files inside them. All state
is persisted in SQLite (app/db.py) so refreshing the page or restarting
the server doesn't lose lecture history.
"""

import time
from typing import Optional

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app import supabase_client as db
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
async def get_subjects():
    return db.list_subjects_with_lectures()


@router.post("/subjects")
async def post_subject(body: CreateSubjectRequest):
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Subject name cannot be empty")
    subject_id = db.create_subject(name)
    return {"id": subject_id, "name": name}


@router.post("/subjects/{subject_id}/lectures")
async def post_lecture(subject_id: int, body: CreateLectureRequest):
    # Auto-generated titles are sequential per subject — "Lecture 1",
    # "Lecture 2", etc. — not date-stamped. The actual creation
    # timestamp is still stored in created_at and can be shown
    # separately by the frontend if needed.
    title = (body.title or "").strip()
    if not title:
        existing_count = db.count_lectures_for_subject(subject_id)
        title = f"Lecture {existing_count + 1}"

    lecture_id = db.create_lecture(subject_id, title)
    lecture = db.get_lecture(lecture_id)
    if lecture is None:
        raise HTTPException(404, "Subject not found")
    return lecture

@router.get("/lectures/{lecture_id}")
async def get_lecture(lecture_id: int):
    lecture = db.get_lecture(lecture_id)
    if lecture is None:
        raise HTTPException(404, "Lecture not found")
    return lecture


@router.patch("/lectures/{lecture_id}/title")
async def patch_lecture_title(lecture_id: int, body: RenameLectureRequest):
    db.rename_lecture(lecture_id, body.title.strip())
    return {"ok": True}


@router.patch("/lectures/{lecture_id}/duration")
async def patch_lecture_duration(lecture_id: int, body: UpdateDurationRequest):
    db.update_lecture_duration(lecture_id, body.duration_seconds)
    return {"ok": True}


@router.patch("/subjects/{subject_id}/name")
async def patch_subject_name(subject_id: int, body: RenameSubjectRequest):
    name = body.name.strip()
    if not name:
        raise HTTPException(400, "Subject name cannot be empty")
    db.rename_subject(subject_id, name)
    return {"ok": True}


@router.delete("/lectures/{lecture_id}")
async def delete_lecture(lecture_id: int):
    db.delete_lecture(lecture_id)
    return {"ok": True}


@router.delete("/subjects/{subject_id}")
async def delete_subject(subject_id: int):
    db.delete_subject(subject_id)
    return {"ok": True}