"""
WebSocket route for live audio -> transcript streaming.

Each incoming WebSocket message is a complete, self-contained WAV file.
The client must connect with a lecture_id query param
(ws://.../ws/transcribe?lecture_id=123) so every transcript chunk gets
persisted against the right lecture record as it arrives — not just
streamed into memory and lost on refresh.
"""

import asyncio
import os
import tempfile
import uuid

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect

from app import supabase_client as db
from app.services.whisper_service import transcribe_wav
from app.services.transcript_merge import merge_transcripts
from app.utils.logger import get_logger

router = APIRouter()
logger = get_logger(__name__)


@router.websocket("/ws/transcribe")
async def transcribe_ws(websocket: WebSocket, lecture_id: int = Query(...)):
    await websocket.accept()
    logger.info("Client connected for lecture_id=%s", lecture_id)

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
                # Diarization isn't implemented yet (see diarization_service.py),
                # so every chunk is attributed to the teacher for now.
                await asyncio.to_thread(db.append_transcript_entry, lecture_id, display_text, True)
                await websocket.send_json({"type": "transcript", "text": display_text, "is_teacher": True})

    except WebSocketDisconnect:
        logger.info("Client disconnected (lecture_id=%s)", lecture_id)
    finally:
        try:
            for f in os.listdir(work_dir):
                os.remove(os.path.join(work_dir, f))
            os.rmdir(work_dir)
        except OSError:
            pass