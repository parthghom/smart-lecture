"""
WebSocket route for live audio -> transcript streaming.

Each incoming WebSocket message is now a complete, self-contained WAV file
(the frontend captures raw PCM via the Web Audio API and encodes overlapping
windows itself) so no ffmpeg conversion is needed here — faster-whisper
decodes/resamples WAV internally. Consecutive windows overlap by ~1s of
audio to avoid cutting words at the boundary; transcript_merge.py strips
the resulting duplicated words before sending to the client.
"""

import asyncio
import os
import tempfile
import uuid

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.services.whisper_service import transcribe_wav
from app.services.transcript_merge import merge_transcripts
from app.utils.logger import get_logger

router = APIRouter()
logger = get_logger(__name__)


@router.websocket("/ws/transcribe")
async def transcribe_ws(websocket: WebSocket):
    await websocket.accept()
    logger.info("Client connected")

    session_id = uuid.uuid4().hex
    work_dir = tempfile.mkdtemp(prefix=f"smartlecture_{session_id}_")

    # Tracks the previous window's raw (un-trimmed) transcript, so we can
    # detect the overlap with the next window's raw transcript.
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
                await websocket.send_json({"type": "transcript", "text": display_text})

    except WebSocketDisconnect:
        logger.info("Client disconnected")
    finally:
        try:
            for f in os.listdir(work_dir):
                os.remove(os.path.join(work_dir, f))
            os.rmdir(work_dir)
        except OSError:
            pass