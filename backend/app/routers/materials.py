from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from supabase import Client

from app import supabase_client as db
from app.auth import CurrentUser, get_current_user, get_db
from app.services.rag_service import index_material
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
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    if not db.subject_owned_by_user(client, user.id, subject_id):
        raise HTTPException(404, "Subject not found")
    contents = await _read_and_validate(file)
    try:
        material = db.add_subject_material_for_user(
            client, user.id, subject_id, file.filename, contents
        )
    except Exception as e:
        logger.error("Subject material upload failed: %s", e)
        raise HTTPException(500, "Upload failed")
    if material is None:
        raise HTTPException(404, "Subject not found")
        
    background_tasks.add_task(
        index_material,
        material_id=material["id"],
        material_type="subject",
        file_url=material["file_url"],
        access_token=user.token,
        file_bytes=contents,
        file_name=file.filename,
        storage_path=material.get("storage_path"),
    )
    return material


@router.post("/lectures/{lecture_id}/materials")
async def upload_lecture_material(
    lecture_id: int,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    if db.get_owned_lecture(client, user.id, lecture_id) is None:
        raise HTTPException(404, "Lecture not found")
    contents = await _read_and_validate(file)
    try:
        material = db.add_lecture_material_for_user(
            client, user.id, lecture_id, file.filename, contents
        )
    except Exception as e:
        logger.error("Lecture material upload failed: %s", e)
        raise HTTPException(500, "Upload failed")
    if material is None:
        raise HTTPException(404, "Lecture not found")
        
    background_tasks.add_task(
        index_material,
        material_id=material["id"],
        material_type="lecture",
        file_url=material["file_url"],
        access_token=user.token,
        file_bytes=contents,
        file_name=file.filename,
        storage_path=material.get("storage_path"),
    )
    return material


@router.get("/subjects/{subject_id}/materials-panel")
async def get_materials_panel(
    subject_id: int,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    panel = db.list_all_materials_for_subject_for_user(client, user.id, subject_id)
    if panel is None:
        raise HTTPException(404, "Subject not found")
    return panel


@router.delete("/subjects/{subject_id}/materials/{material_id}")
async def delete_subject_material(
    subject_id: int,
    material_id: int,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    deleted = db.delete_subject_material_for_user(
        client, user.id, subject_id, material_id
    )
    if not deleted:
        raise HTTPException(404, "Subject material not found")
    return {"ok": True}


@router.delete("/lectures/{lecture_id}/materials/{material_id}")
async def delete_lecture_material(
    lecture_id: int,
    material_id: int,
    user: CurrentUser = Depends(get_current_user),
    client: Client = Depends(get_db),
):
    deleted = db.delete_lecture_material_for_user(
        client, user.id, lecture_id, material_id
    )
    if not deleted:
        raise HTTPException(404, "Lecture material not found")
    return {"ok": True}
