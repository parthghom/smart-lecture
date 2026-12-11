"""
REST endpoints for the subject -> lecture hierarchy shown in the sidebar.
All routes require a valid Supabase user (see app/auth.py); data is scoped to
the caller via row-level security.
"""

import asyncio
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from supabase import Client

from app import supabase_client as db
from app.auth import CurrentUser, get_current_user, get_db
from app.utils.logger import get_logger

router = APIRouter(prefix="/api")
logger = get_logger(__name__)

MAX_TEACHER_SAMPLE_BYTES = 20 * 1024 * 1024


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


def _teacher_profile_error(exc: Exception):
    logger.error(
        "Teacher voice profile storage failed error_type=%s",
        type(exc).__name__,
    )
    raise HTTPException(
        503,
        "Teacher voice storage is not ready. Apply the new teacher voice migration, then retry.",
    ) from exc


@router.get("/subjects/{subject_id}/teacher-voice")
async def get_subject_teacher_voice(
    subject_id: int,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    if not db.subject_owned_by_user(client, user.id, subject_id):
        raise HTTPException(404, "Subject not found")
    try:
        profile = await asyncio.to_thread(db.get_teacher_voice_profile, client, subject_id)
    except Exception as exc:
        _teacher_profile_error(exc)
    return {
        "enrolled": profile is not None,
        "enrolled_at": profile.get("enrolled_at") if profile else None,
    }


@router.post("/subjects/{subject_id}/teacher-voice")
async def enroll_subject_teacher_voice(
    subject_id: int,
    file: UploadFile = File(...),
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    if not db.subject_owned_by_user(client, user.id, subject_id):
        raise HTTPException(404, "Subject not found")

    sample = await file.read(MAX_TEACHER_SAMPLE_BYTES + 1)
    if len(sample) > MAX_TEACHER_SAMPLE_BYTES:
        raise HTTPException(413, "Teacher voice sample exceeds the 20MB limit")
    if not sample:
        raise HTTPException(400, "Record a teacher voice sample first")

    try:
        from app.services.teacher_voice_service import (
            TeacherVoiceSampleError,
            create_teacher_embedding,
        )

        embedding = await asyncio.to_thread(
            create_teacher_embedding,
            sample,
            file.filename or "",
        )
    except TeacherVoiceSampleError as exc:
        raise HTTPException(422, str(exc)) from exc
    except Exception as exc:
        logger.error(
            "Teacher voice extraction failed subject_id=%s error_type=%s",
            subject_id,
            type(exc).__name__,
        )
        raise HTTPException(
            503,
            "The voice model could not process this sample. Please retry after the backend is ready.",
        ) from exc
    finally:
        sample = b""

    try:
        profile = await asyncio.to_thread(
            db.save_teacher_voice_profile,
            client,
            subject_id,
            embedding,
        )
    except Exception as exc:
        _teacher_profile_error(exc)
    if profile is None:
        _teacher_profile_error(RuntimeError("No profile row was saved"))
    return {"enrolled": True, "enrolled_at": profile.get("enrolled_at")}


@router.delete("/subjects/{subject_id}/teacher-voice")
async def delete_subject_teacher_voice(
    subject_id: int,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    if not db.subject_owned_by_user(client, user.id, subject_id):
        raise HTTPException(404, "Subject not found")
    try:
        await asyncio.to_thread(db.delete_teacher_voice_profile, client, subject_id)
    except Exception as exc:
        _teacher_profile_error(exc)
    return {"ok": True}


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
