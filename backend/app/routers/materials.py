"""
Upload + listing endpoints for subject-level and lecture-level materials.
All routes require a valid Supabase user; writes are scoped by RLS.
"""

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from supabase import Client

from app import supabase_client as db
from app.auth import get_db
from app.utils.logger import get_logger

router = APIRouter(prefix="/api")
logger = get_logger(__name__)

MAX_FILE_SIZE_MB = 50


async def _read_and_validate(file: UploadFile) -> bytes:
    contents = await file.read()
    if len(contents) > MAX_FILE_SIZE_MB * 1024 * 1024:
        raise HTTPException(413, f"File exceeds {MAX_FILE_SIZE_MB}MB limit")
    return contents


@router.post("/subjects/{subject_id}/materials")
async def upload_subject_material(
    subject_id: int,
    file: UploadFile = File(...),
    client: Client = Depends(get_db),
):
    contents = await _read_and_validate(file)
    try:
        material = db.add_subject_material(client, subject_id, file.filename, contents)
    except Exception as e:
        logger.error("Subject material upload failed: %s", e)
        raise HTTPException(500, "Upload failed")
    return material


@router.post("/lectures/{lecture_id}/materials")
async def upload_lecture_material(
    lecture_id: int,
    file: UploadFile = File(...),
    client: Client = Depends(get_db),
):
    contents = await _read_and_validate(file)
    try:
        material = db.add_lecture_material(client, lecture_id, file.filename, contents)
    except Exception as e:
        logger.error("Lecture material upload failed: %s", e)
        raise HTTPException(500, "Upload failed")
    return material


@router.get("/subjects/{subject_id}/materials-panel")
async def get_materials_panel(subject_id: int, client: Client = Depends(get_db)):
    return db.list_all_materials_for_subject(client, subject_id)
