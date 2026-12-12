"""Authenticated endpoints for evidence-linked lecture question sets."""

import asyncio
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from supabase import Client

from app import supabase_client as db
from app.auth import CurrentUser, get_current_user, get_db
from app.services.questions_service import (
    MaterialSourceSelection,
    QuestionsConfigurationError,
    QuestionsInputError,
    QuestionsProviderError,
    generate_lecture_questions,
)
from app.utils.logger import get_logger

router = APIRouter(prefix="/api")
logger = get_logger(__name__)

STORAGE_NOT_READY_MESSAGE = (
    "Questions storage is not ready. Apply the lecture_question_sets migration first."
)


class GenerateQuestionsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mcq_count: int = Field(default=5, ge=0, le=20)
    short_answer_count: int = Field(default=5, ge=0, le=20)
    brief_answer_count: int = Field(default=3, ge=0, le=20)
    focus_topic: str = Field(default="", max_length=300)
    material_sources: list[MaterialSourceSelection] = Field(
        default_factory=list, max_length=100
    )

    @model_validator(mode="after")
    def validate_total_count(self):
        total = self.mcq_count + self.short_answer_count + self.brief_answer_count
        if total <= 0:
            raise ValueError("Choose at least one question to generate.")
        if total > 30:
            raise ValueError("Generate no more than 30 questions in one set.")
        return self


async def _list_question_sets_or_storage_error(
    client: Client, user_id: str, lecture_id: int
):
    try:
        return await asyncio.to_thread(
            db.list_lecture_question_sets_for_user, client, user_id, lecture_id
        )
    except Exception as exc:
        logger.error(
            "Question-set storage read failed lecture_id=%s error_type=%s",
            lecture_id,
            type(exc).__name__,
        )
        raise HTTPException(503, STORAGE_NOT_READY_MESSAGE) from exc


@router.get("/lectures/{lecture_id}/questions")
async def get_lecture_question_sets(
    lecture_id: int,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    question_sets = await _list_question_sets_or_storage_error(
        client, user.id, lecture_id
    )
    if question_sets is None:
        raise HTTPException(404, "Lecture not found")
    return question_sets


@router.post("/lectures/{lecture_id}/questions/generate")
async def create_lecture_question_set(
    lecture_id: int,
    request: GenerateQuestionsRequest,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    lecture = await asyncio.to_thread(
        db.get_owned_lecture, client, user.id, lecture_id
    )
    if lecture is None:
        raise HTTPException(404, "Lecture not found")

    # Fail before using provider quota if the additive table is not installed.
    await _list_question_sets_or_storage_error(client, user.id, lecture_id)

    transcript = lecture.get("transcript") or []
    subject_id = lecture.get("subject_id")
    subject_name = ""
    selected_materials: dict[tuple[str, int], dict] = {}

    if subject_id is not None:
        subject = await asyncio.to_thread(
            db.get_owned_subject, client, user.id, int(subject_id)
        )
        if subject is None:
            raise HTTPException(404, "Lecture not found")
        subject_name = subject.get("name") or ""

        try:
            panel = await asyncio.to_thread(
                db.list_all_materials_for_subject_for_user,
                client,
                user.id,
                int(subject_id),
            )
        except Exception as exc:
            logger.warning(
                "Question material metadata read failed subject_id=%s error_type=%s",
                subject_id,
                type(exc).__name__,
            )
            panel = None

        if panel:
            available_materials: dict[tuple[str, int], dict] = {}
            for material in panel.get("subject_materials", []):
                if material.get("id") is not None:
                    available_materials[("subject", int(material["id"]))] = material
            for subject_lecture in panel.get("lectures", []):
                if int(subject_lecture.get("id", -1)) != int(lecture_id):
                    continue
                for material in subject_lecture.get("materials", []):
                    if material.get("id") is not None:
                        available_materials[("lecture", int(material["id"]))] = material

            seen: set[tuple[str, int]] = set()
            for selection in request.material_sources:
                key = (selection.scope, selection.material_id)
                if key not in available_materials:
                    raise HTTPException(
                        400,
                        "One selected course material is no longer available. Refresh the page and try again.",
                    )
                if key in seen:
                    raise HTTPException(400, "A course material was selected more than once.")
                seen.add(key)
                selected_materials[key] = {
                    **available_materials[key],
                    "category": selection.category,
                }
    elif request.material_sources:
        raise HTTPException(400, "Course materials are unavailable for this lecture.")

    logger.info(
        "Question generation started user_id=%s lecture_id=%s transcript_entries=%s selected_materials=%s",
        user.id,
        lecture_id,
        len(transcript) if isinstance(transcript, list) else 0,
        len(selected_materials),
    )

    try:
        generated = await generate_lecture_questions(
            transcript=transcript,
            lecture_title=lecture.get("title") or "",
            subject_name=subject_name,
            subject_id=int(subject_id) if subject_id is not None else None,
            rag_client=client,
            selected_materials=selected_materials,
            mcq_count=request.mcq_count,
            short_answer_count=request.short_answer_count,
            brief_answer_count=request.brief_answer_count,
            focus_topic=request.focus_topic,
        )
    except QuestionsInputError as exc:
        raise HTTPException(400, str(exc)) from exc
    except QuestionsConfigurationError as exc:
        raise HTTPException(503, str(exc)) from exc
    except QuestionsProviderError as exc:
        logger.warning(
            "Question generation provider failed lecture_id=%s error_type=%s",
            lecture_id,
            type(exc).__name__,
        )
        raise HTTPException(502, str(exc)) from exc

    try:
        saved = await asyncio.to_thread(
            db.create_lecture_question_set_for_user,
            client,
            user.id,
            lecture_id,
            generated["content"],
            generated["provider"],
            generated["model"],
            generated["source_entry_count"],
            generated["source_fingerprint"],
        )
    except Exception as exc:
        logger.error(
            "Question-set storage write failed lecture_id=%s error_type=%s",
            lecture_id,
            type(exc).__name__,
        )
        raise HTTPException(503, STORAGE_NOT_READY_MESSAGE) from exc

    if saved is None:
        raise HTTPException(404, "Lecture not found")
    logger.info(
        "Question set saved user_id=%s lecture_id=%s question_set_id=%s model=%s",
        user.id,
        lecture_id,
        saved.get("id"),
        generated["model"],
    )
    return saved
