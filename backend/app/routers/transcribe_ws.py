"""
WebSocket route for live audio -> transcript streaming.

The client connects with `?lecture_id=` and authenticates by sending its
Supabase access token as the first message. Every subsequent binary message is
a self-contained WAV chunk that gets transcribed and persisted against the
lecture (RLS scoped to the authenticated user).
"""

import asyncio
import os
import tempfile
import uuid

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect

from app import supabase_client as db
from app.auth import verify_token
from app.services.transcript_merge import merge_transcripts
from app.services.whisper_service import transcribe_wav
from app.utils.logger import get_logger

router = APIRouter()
logger = get_logger(__name__)


@router.websocket("/ws/transcribe")
async def transcribe_ws(websocket: WebSocket, lecture_id: int = Query(...)):
    await websocket.accept()

    # First message is the Supabase access token; authenticate before streaming.
    try:
        token = await asyncio.wait_for(websocket.receive_text(), timeout=15)
    except asyncio.TimeoutError:
        await websocket.close(code=4401, reason="Authentication timed out")
        return

    try:
        user_id = verify_token(token)
    except HTTPException:
        await websocket.close(code=4401, reason="Unauthorized")
        return

    client = db.get_user_client(token)
    logger.info("Client connected user_id=%s lecture_id=%s", user_id, lecture_id)

    # Confirm the lecture belongs to this user. Ownership is now verified in
    # the application layer as well as by RLS, so a dropped policy cannot let a
    # caller stream into someone else's lecture.
    if db.get_owned_lecture(client, user_id, lecture_id) is None:
        await websocket.close(code=4404, reason="Lecture not found")
        return

    session_id = uuid.uuid4().hex
    work_dir = tempfile.mkdtemp(prefix=f"smartlecture_{session_id}_")
    previous_raw_text = ""

    try:
        while True:
            wav_bytes = await websocket.receive_bytes()

            wav_path = os.path.join(work_dir, f"{uuid.uuid4().hex}.wav")
            with open(wav_path, "wb") as f:
                f.write(wav_bytes)

            text = await asyncio.to_thread(transcribe_wav, wav_path)
            os.remove(wav_path)

            if not text:
                continue

            display_text = merge_transcripts(previous_raw_text, text)
            previous_raw_text = text

            if display_text:
                logger.info("Transcript chunk: %s", display_text)
                await asyncio.to_thread(
                    db.append_transcript_entry_for_user,
                    client,
                    user_id,
                    lecture_id,
                    display_text,
                    True,
                )
                await websocket.send_json(
                    {"type": "transcript", "text": display_text, "is_teacher": True}
                )

    except WebSocketDisconnect:
        logger.info("Client disconnected (lecture_id=%s)", lecture_id)
    finally:
        try:
            for f in os.listdir(work_dir):
                os.remove(os.path.join(work_dir, f))
            os.rmdir(work_dir)
        except OSError:
            pass
