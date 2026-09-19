"""Authenticated WebSocket route for live audio transcription.

Protocol
--------
1. Client connects with ``?lecture_id=...``.
2. First client message is the Supabase access token (text).
3. Server verifies authentication and lecture ownership, then sends ``ready``.
4. Client sends self-contained WAV windows as binary messages.
5. Client sends ``{"type": "stop"}`` after its final binary window.
6. Server processes messages in order, sends ``stopped``, and closes cleanly.

The ready/stop acknowledgements keep browser recording from starting before
authorization and keep the final partial audio window from being discarded.
"""

import asyncio
import json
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

AUTH_TIMEOUT_SECONDS = 15
MAX_AUDIO_MESSAGE_BYTES = 5 * 1024 * 1024


async def _safe_send_error(websocket: WebSocket, message: str) -> None:
    """Best-effort structured error; the peer may already be disconnected."""
    try:
        await websocket.send_json({"type": "error", "message": message})
    except (RuntimeError, WebSocketDisconnect):
        pass


@router.websocket("/ws/transcribe")
async def transcribe_ws(websocket: WebSocket, lecture_id: int = Query(...)):
    await websocket.accept()

    # Native browser WebSockets cannot attach a custom Authorization header, so
    # the first text frame carries the Supabase access token.
    try:
        token = await asyncio.wait_for(
            websocket.receive_text(), timeout=AUTH_TIMEOUT_SECONDS
        )
    except asyncio.TimeoutError:
        await websocket.close(code=4401, reason="Authentication timed out")
        return
    except WebSocketDisconnect:
        return
    except RuntimeError:
        await websocket.close(code=4401, reason="Access token must be the first message")
        return

    if not token:
        await websocket.close(code=4401, reason="Missing access token")
        return

    try:
        user_id = await asyncio.to_thread(verify_token, token)
    except HTTPException:
        await websocket.close(code=4401, reason="Unauthorized")
        return
    except Exception:
        logger.exception("Token verification service failed")
        await websocket.close(code=1011, reason="Authentication service unavailable")
        return

    # Verify ownership before telling the browser to start audio processing.
    try:
        client = db.get_user_client(token)
        lecture = await asyncio.to_thread(
            db.get_owned_lecture, client, user_id, lecture_id
        )
    except Exception:
        logger.exception(
            "Lecture ownership check failed user_id=%s lecture_id=%s",
            user_id,
            lecture_id,
        )
        await websocket.close(code=1011, reason="Could not verify lecture access")
        return

    if lecture is None:
        await websocket.close(code=4404, reason="Lecture not found")
        return

    session_id = uuid.uuid4().hex
    previous_raw_text = ""
    processed_windows = 0

    try:
        await websocket.send_json(
            {
                "type": "ready",
                "lecture_id": lecture_id,
                "protocol_version": 1,
            }
        )
    except (RuntimeError, WebSocketDisconnect):
        return

    logger.info(
        "Transcription session ready user_id=%s lecture_id=%s session_id=%s",
        user_id,
        lecture_id,
        session_id,
    )
    work_dir = tempfile.mkdtemp(prefix=f"smartlecture_{session_id}_")

    try:
        while True:
            message = await websocket.receive()
            message_type = message.get("type")

            if message_type == "websocket.disconnect":
                raise WebSocketDisconnect(message.get("code", 1000))

            control_text = message.get("text")
            if control_text is not None:
                try:
                    control = json.loads(control_text)
                except json.JSONDecodeError:
                    await _safe_send_error(websocket, "Invalid control message")
                    continue

                if control.get("type") == "stop":
                    logger.info(
                        "Transcription session stopped lecture_id=%s session_id=%s windows=%s",
                        lecture_id,
                        session_id,
                        processed_windows,
                    )
                    await websocket.send_json(
                        {"type": "stopped", "processed_windows": processed_windows}
                    )
                    await websocket.close(code=1000, reason="Lecture stopped")
                    return

                await _safe_send_error(websocket, "Unknown control message")
                continue

            wav_bytes = message.get("bytes")
            if wav_bytes is None:
                await _safe_send_error(websocket, "Expected a WAV audio message")
                continue
            if not wav_bytes:
                continue
            if len(wav_bytes) > MAX_AUDIO_MESSAGE_BYTES:
                await _safe_send_error(websocket, "Audio window exceeds the 5MB limit")
                await websocket.close(code=4409, reason="Audio message too large")
                return

            wav_path = os.path.join(work_dir, f"{uuid.uuid4().hex}.wav")
            try:
                with open(wav_path, "wb") as audio_file:
                    audio_file.write(wav_bytes)

                text = await asyncio.to_thread(transcribe_wav, wav_path)
            except Exception:
                logger.exception(
                    "Audio transcription failed lecture_id=%s session_id=%s bytes=%s",
                    lecture_id,
                    session_id,
                    len(wav_bytes),
                )
                await _safe_send_error(
                    websocket,
                    "One audio window could not be transcribed; capture is continuing",
                )
                continue
            finally:
                try:
                    os.remove(wav_path)
                except OSError:
                    pass

            processed_windows += 1
            if not text:
                continue

            display_text = merge_transcripts(previous_raw_text, text)
            previous_raw_text = text
            if not display_text:
                continue

            try:
                persisted = await asyncio.to_thread(
                    db.append_transcript_entry_for_user,
                    client,
                    user_id,
                    lecture_id,
                    display_text,
                    "lecture_audio",
                )
            except Exception as exc:
                # Log only the exception type and operational identifiers. Some
                # database clients include submitted payloads in exception text,
                # and transcript content must not be copied into backend logs.
                logger.error(
                    "Transcript persistence failed lecture_id=%s session_id=%s error_type=%s",
                    lecture_id,
                    session_id,
                    type(exc).__name__,
                )
                await _safe_send_error(websocket, "Transcript could not be saved")
                await websocket.close(code=1011, reason="Transcript persistence failed")
                return

            if not persisted:
                await _safe_send_error(websocket, "Lecture is no longer available")
                await websocket.close(code=4404, reason="Lecture not found")
                return

            # Avoid logging private transcript content. Operational metadata is
            # enough to diagnose throughput and persistence.
            logger.info(
                "Transcript window persisted lecture_id=%s session_id=%s window=%s chars=%s",
                lecture_id,
                session_id,
                processed_windows,
                len(display_text),
            )
            await websocket.send_json(
                {
                    "type": "transcript",
                    "text": display_text,
                    "source": "lecture_audio",
                }
            )

    except WebSocketDisconnect:
        logger.info(
            "Client disconnected lecture_id=%s session_id=%s windows=%s",
            lecture_id,
            session_id,
            processed_windows,
        )
    except RuntimeError as exc:
        # Starlette can raise RuntimeError when a send races with a peer close.
        logger.info(
            "WebSocket closed during processing lecture_id=%s session_id=%s detail=%s",
            lecture_id,
            session_id,
            exc,
        )
    except Exception:
        logger.exception(
            "Unexpected transcription socket failure lecture_id=%s session_id=%s",
            lecture_id,
            session_id,
        )
        await _safe_send_error(websocket, "Unexpected transcription service error")
    finally:
        try:
            for filename in os.listdir(work_dir):
                os.remove(os.path.join(work_dir, filename))
            os.rmdir(work_dir)
        except OSError:
            pass
