"""Authenticated REST endpoints for versioned, transcript-grounded Smart Notes."""

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from supabase import Client

from app import supabase_client as db
from app.auth import CurrentUser, get_current_user, get_db
from app.services.notes_service import (
    NotesConfigurationError,
    NotesInputError,
    NotesProviderError,
    generate_transcript_notes,
)
from app.utils.logger import get_logger

router = APIRouter(prefix="/api")
logger = get_logger(__name__)

STORAGE_NOT_READY_MESSAGE = (
    "Smart Notes storage is not ready. Apply the lecture_notes Supabase migration first."
)


async def _list_notes_or_storage_error(
    client: Client, user_id: str, lecture_id: int
):
    try:
        return await asyncio.to_thread(
            db.list_lecture_notes_for_user, client, user_id, lecture_id
        )
    except Exception as exc:
        # Supabase exceptions can contain request payloads. Log only safe
        # operational identifiers and the exception type, never note content.
        logger.error(
            "Smart Notes storage read failed lecture_id=%s error_type=%s",
            lecture_id,
            type(exc).__name__,
        )
        raise HTTPException(503, STORAGE_NOT_READY_MESSAGE) from exc


@router.get("/lectures/{lecture_id}/notes")
async def get_lecture_notes(
    lecture_id: int,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    notes = await _list_notes_or_storage_error(client, user.id, lecture_id)
    if notes is None:
        raise HTTPException(404, "Lecture not found")
    return notes


@router.post("/lectures/{lecture_id}/notes/generate")
async def generate_lecture_notes(
    lecture_id: int,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    lecture = await asyncio.to_thread(
        db.get_owned_lecture, client, user.id, lecture_id
    )
    if lecture is None:
        raise HTTPException(404, "Lecture not found")

    # Check the migration before spending provider quota.
    existing_notes = await _list_notes_or_storage_error(
        client, user.id, lecture_id
    )
    if existing_notes is None:
        raise HTTPException(404, "Lecture not found")

    transcript = lecture.get("transcript") or []
    logger.info(
        "Smart Notes generation started user_id=%s lecture_id=%s transcript_entries=%s",
        user.id,
        lecture_id,
        len(transcript) if isinstance(transcript, list) else 0,
    )

    # Load this user's subject name and material metadata so retrieved
    # chunks can be linked to the correct PDF and page in the frontend.
    subject_id = lecture.get("subject_id")
    subject_name = ""
    material_metadata = {}

    if subject_id is not None:
        try:
            subject_row = await asyncio.to_thread(
                db.get_owned_subject,
                client,
                user.id,
                int(subject_id),
            )
            if subject_row:
                subject_name = subject_row.get("name") or ""
        except Exception as exc:
            logger.warning(
                "Smart Notes subject lookup failed subject_id=%s error_type=%s",
                subject_id,
                type(exc).__name__,
            )

        try:
            panel = await asyncio.to_thread(
                db.list_all_materials_for_subject_for_user,
                client,
                user.id,
                int(subject_id),
            )

            if panel:
                for material in panel.get("subject_materials", []):
                    if material.get("id") is not None:
                        material_metadata[("subject", int(material["id"]))] = material

                for subject_lecture in panel.get("lectures", []):
                    for material in subject_lecture.get("materials", []):
                        if material.get("id") is not None:
                            material_metadata[
                                ("lecture", int(material["id"]))
                            ] = material

        except Exception as exc:
            logger.warning(
                "Smart Notes curriculum metadata lookup failed "
                "subject_id=%s error_type=%s",
                subject_id,
                type(exc).__name__,
            )

    try:
        generated = await generate_transcript_notes(
            transcript=transcript,
            lecture_title=lecture.get("title") or "",
            subject_name=subject_name,
            lecture_date=str(lecture.get("created_at") or ""),
            rag_client=client,
            subject_id=int(subject_id) if subject_id is not None else None,
            material_metadata=material_metadata,
        )
    except NotesInputError as exc:
        raise HTTPException(400, str(exc)) from exc
    except NotesConfigurationError as exc:
        raise HTTPException(503, str(exc)) from exc
    except NotesProviderError as exc:
        logger.warning(
            "Smart Notes provider failed lecture_id=%s error_type=%s",
            lecture_id,
            type(exc).__name__,
        )
        raise HTTPException(502, str(exc)) from exc

    try:
        saved = await asyncio.to_thread(
            db.create_lecture_note_for_user,
            client,
            user.id,
            lecture_id,
            generated.content,
            generated.provider,
            generated.model,
            "preserve",
            generated.source_entry_count,
            generated.source_fingerprint,
        )
    except Exception as exc:
        logger.error(
            "Smart Notes storage write failed lecture_id=%s error_type=%s",
            lecture_id,
            type(exc).__name__,
        )
        raise HTTPException(503, STORAGE_NOT_READY_MESSAGE) from exc

    if saved is None:
        raise HTTPException(404, "Lecture not found")

    logger.info(
        "Smart Notes version saved user_id=%s lecture_id=%s note_id=%s source_entries=%s model=%s",
        user.id,
        lecture_id,
        saved.get("id"),
        generated.source_entry_count,
        generated.model,
    )
    return saved
