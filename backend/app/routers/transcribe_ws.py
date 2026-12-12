"""Authenticated WebSocket route for live audio transcription."""

import asyncio
import json
import os
import tempfile
import uuid
import wave

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect

from app import supabase_client as db
from app.auth import verify_token
from app.config import CHUNK_WINDOW_SECONDS
from app.services.whisper_service import transcribe_wav
from app.services.diarization_service import diarize_wav, reset_speaker_tracking
from app.services.alignment_service import align_transcript, merge_speaker_segments
from app.services.transcript_merge import merge_transcripts
from app.utils.logger import get_logger

router = APIRouter()
logger = get_logger(__name__)

AUTH_TIMEOUT_SECONDS = 15
MAX_AUDIO_MESSAGE_BYTES = 5 * 1024 * 1024

PROCESSING_WINDOW_SECONDS = CHUNK_WINDOW_SECONDS
AUDIO_WINDOW_OVERLAP_SECONDS = 3
WINDOW_TAIL_HOLDBACK_SECONDS = 2


async def _safe_send_error(websocket: WebSocket, message: str) -> None:
    try:
        await websocket.send_json(
            {
                "type": "error",
                "message": message,
            }
        )
    except (RuntimeError, WebSocketDisconnect):
        pass


async def _finalize_current_turn(
    websocket,
    client,
    user_id,
    lecture_id,
    current_turn_speaker,
    current_turn_role,
    current_turn_text,
    current_turn_start,
    current_turn_number,
):
    if not current_turn_speaker or not current_turn_text.strip():
        return True

    role_prefix = (
        f"{current_turn_role}: "
        if current_turn_role in {"Teacher", "Student"}
        else ""
    )
    display_text = f"T{current_turn_number} {role_prefix}{current_turn_text.strip()}"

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
        logger.error(
            "Transcript persistence failed lecture_id=%s error_type=%s",
            lecture_id,
            type(exc).__name__,
        )

        await _safe_send_error(
            websocket,
            "Transcript could not be saved",
        )

        return False

    if not persisted:
        await _safe_send_error(
            websocket,
            "Lecture is no longer available",
        )

        return False

    try:
        await websocket.send_json(
            {
                "type": "transcript",
                "text": display_text,
                "segments": [
                    {
                        "speaker": current_turn_role,
                        "role": current_turn_role,
                        "text": current_turn_text.strip(),
                        "start": current_turn_start,
                    }
                ],
                "turn_number": current_turn_number,
                "source": "lecture_audio",
            }
        )
    except (RuntimeError, WebSocketDisconnect):
        return False

    return True


def _extract_wav_audio(wav_bytes):
    with wave.open(
        __import__("io").BytesIO(wav_bytes),
        "rb",
    ) as wav_file:
        sample_rate = wav_file.getframerate()
        channels = wav_file.getnchannels()
        sample_width = wav_file.getsampwidth()
        frames = wav_file.getnframes()
        audio_data = wav_file.readframes(frames)

    return (
        sample_rate,
        channels,
        sample_width,
        frames,
        audio_data,
    )


def _write_combined_wav(
    wav_path,
    audio_data,
    sample_rate,
    channels,
    sample_width,
):
    with wave.open(wav_path, "wb") as wav_file:
        wav_file.setnchannels(channels)
        wav_file.setsampwidth(sample_width)
        wav_file.setframerate(sample_rate)
        wav_file.writeframes(audio_data)


@router.websocket("/ws/transcribe")
async def transcribe_ws(
    websocket: WebSocket,
    lecture_id: int = Query(...),
    language: str = Query("auto"),
):
    if language not in {"auto", "en", "hi", "mr"}:
        await websocket.close(
            code=4400,
            reason="Unsupported transcription language",
        )
        return

    await websocket.accept()

    try:
        token = await asyncio.wait_for(
            websocket.receive_text(),
            timeout=AUTH_TIMEOUT_SECONDS,
        )
    except asyncio.TimeoutError:
        await websocket.close(
            code=4401,
            reason="Authentication timed out",
        )
        return
    except WebSocketDisconnect:
        return
    except RuntimeError:
        await websocket.close(
            code=4401,
            reason="Access token must be the first message",
        )
        return

    if not token:
        await websocket.close(
            code=4401,
            reason="Missing access token",
        )
        return

    try:
        user_id = await asyncio.to_thread(
            verify_token,
            token,
        )
    except HTTPException:
        await websocket.close(
            code=4401,
            reason="Unauthorized",
        )
        return
    except Exception:
        logger.exception("Token verification service failed")

        await websocket.close(
            code=1011,
            reason="Authentication service unavailable",
        )

        return

    try:
        client = db.get_user_client(token)

        lecture = await asyncio.to_thread(
            db.get_owned_lecture,
            client,
            user_id,
            lecture_id,
        )
    except Exception:
        logger.exception(
            "Lecture ownership check failed user_id=%s lecture_id=%s",
            user_id,
            lecture_id,
        )

        await websocket.close(
            code=1011,
            reason="Could not verify lecture access",
        )

        return

    if lecture is None:
        await websocket.close(
            code=4404,
            reason="Lecture not found",
        )
        return

    teacher_embedding = None
    subject_id = lecture.get("subject_id")
    if subject_id is not None:
        try:
            teacher_profile = await asyncio.to_thread(
                db.get_teacher_voice_profile,
                client,
                subject_id,
            )
            if teacher_profile:
                teacher_embedding = teacher_profile.get("embedding")
        except Exception as exc:
            # Keep transcription available before the teacher-voice migration
            # is applied; role labels remain blank until enrollment is ready.
            logger.warning(
                "Teacher voice profile unavailable subject_id=%s error_type=%s",
                subject_id,
                type(exc).__name__,
            )

    session_id = uuid.uuid4().hex

    reset_speaker_tracking()

    current_turn_speaker = None
    current_turn_role = None
    current_turn_text = ""
    current_turn_start = None
    current_turn_number = len(lecture.get("transcript") or []) + 1

    audio_buffer = bytearray()
    audio_buffer_frames = 0
    audio_overlap_frames = 0
    audio_history = bytearray()
    total_audio_frames_received = 0
    committed_audio_frames = 0
    audio_sample_rate = None
    audio_channels = None
    audio_sample_width = None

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

    async def process_audio_buffer(
        final=False,
        audio_data_override=None,
        audio_frames_override=None,
        discard_before_seconds_override=None,
    ):
        nonlocal current_turn_speaker
        nonlocal current_turn_role
        nonlocal current_turn_text
        nonlocal current_turn_start
        nonlocal current_turn_number
        nonlocal processed_windows

        source_audio = (
            bytes(audio_buffer)
            if audio_data_override is None
            else audio_data_override
        )
        source_frames = (
            audio_buffer_frames
            if audio_frames_override is None
            else audio_frames_override
        )

        if not source_audio:
            return True

        if audio_sample_rate is None:
            return True

        leading_overlap_seconds = audio_overlap_frames / audio_sample_rate
        discard_before_seconds = (
            max(
                0.0,
                leading_overlap_seconds - WINDOW_TAIL_HOLDBACK_SECONDS,
            )
            if discard_before_seconds_override is None
            else discard_before_seconds_override
        )
        window_duration_seconds = source_frames / audio_sample_rate
        discard_after_seconds = (
            None
            if final
            else max(0.0, window_duration_seconds - WINDOW_TAIL_HOLDBACK_SECONDS)
        )

        wav_path = os.path.join(
            work_dir,
            f"{uuid.uuid4().hex}.wav",
        )

        try:
            _write_combined_wav(
                wav_path,
                source_audio,
                audio_sample_rate,
                audio_channels,
                audio_sample_width,
            )

            transcription = await asyncio.to_thread(
                transcribe_wav,
                wav_path,
                language,
            )

            diarization = await asyncio.to_thread(
                diarize_wav,
                wav_path,
                teacher_embedding=teacher_embedding,
            )

            # Match the speaker active at the previous window's end against
            # the overlapping prefix. This keeps a continuous turn together
            # when pyannote assigns a different local ID in the next window.
            continuation_speaker = None
            boundary_anchor_seconds = discard_before_seconds
            if boundary_anchor_seconds > 0 and current_turn_speaker:
                boundary_start = max(0.0, boundary_anchor_seconds - 0.5)
                boundary_candidates = [
                    segment for segment in diarization
                    if segment["start"] < boundary_anchor_seconds
                    and segment["end"] > boundary_start
                ]
                if boundary_candidates:
                    boundary_segment = max(
                        boundary_candidates,
                        key=lambda segment: min(
                            segment["end"], boundary_anchor_seconds
                        ) - max(segment["start"], boundary_start),
                    )
                    boundary_role = boundary_segment.get("role")
                    if boundary_role in {"Teacher", "Student"}:
                        if current_turn_role is None:
                            current_turn_role = boundary_role
                        if current_turn_role == boundary_role:
                            continuation_speaker = boundary_segment["speaker"]

            aligned_segments = align_transcript(
                transcription,
                diarization,
                discard_before_seconds=discard_before_seconds,
                discard_after_seconds=discard_after_seconds,
            )

            speaker_segments = merge_speaker_segments(aligned_segments)

            if not speaker_segments:
                return True

            for segment in speaker_segments:
                speaker = segment["speaker"]
                role = segment.get("role")
                text = segment["text"].strip()
                deduplicated_text = (
                    merge_transcripts(current_turn_text, text)
                    if current_turn_text and text
                    else text
                )
                role_conflict = (
                    current_turn_role in {"Teacher", "Student"}
                    and role in {"Teacher", "Student"}
                    and role != current_turn_role
                )

                boundary_continuation = (
                    boundary_anchor_seconds > 0
                    and segment["start"] <= boundary_anchor_seconds + 0.75
                    and not role_conflict
                    and (
                        speaker == current_turn_speaker
                        or (
                            role in {"Teacher", "Student"}
                            and role == current_turn_role
                            and (
                                speaker == continuation_speaker
                                or speaker == "UNKNOWN"
                            )
                        )
                    )
                )
                if (
                    not boundary_continuation
                    and current_turn_speaker
                    and current_turn_role in {"Teacher", "Student"}
                    and role is None
                    and boundary_anchor_seconds > 0
                    and segment["start"]
                    <= boundary_anchor_seconds + WINDOW_TAIL_HOLDBACK_SECONDS + 0.75
                    and deduplicated_text != text
                ):
                    # An uncertain boundary fragment that repeats the end of
                    # the previous turn is the same speech being re-evaluated,
                    # even if this short window cannot assign its speaker.
                    boundary_continuation = True
                if boundary_continuation:
                    speaker = current_turn_speaker

                if not text:
                    continue

                if current_turn_speaker is None:
                    current_turn_speaker = speaker
                    current_turn_role = role
                    current_turn_text = text
                    current_turn_start = segment["start"]
                    continue

                if speaker == current_turn_speaker and not role_conflict:
                    next_text = (
                        deduplicated_text
                        if boundary_continuation
                        else text
                    )
                    if next_text:
                        current_turn_text = (
                            current_turn_text.strip() + " " + next_text
                        ).strip()
                    if current_turn_role is None:
                        current_turn_role = role

                    continue

                success = await _finalize_current_turn(
                    websocket,
                    client,
                    user_id,
                    lecture_id,
                    current_turn_speaker,
                    current_turn_role,
                    current_turn_text,
                    current_turn_start,
                    current_turn_number,
                )

                if not success:
                    return False

                current_turn_number += 1

                current_turn_speaker = speaker
                current_turn_role = role
                current_turn_text = text
                current_turn_start = segment["start"]

            processed_windows += 1

            return True

        except Exception:
            logger.exception(
                "Audio transcription failed lecture_id=%s session_id=%s",
                lecture_id,
                session_id,
            )

            await _safe_send_error(
                websocket,
                "One audio window could not be transcribed; capture is continuing",
            )

            return True

        finally:
            try:
                os.remove(wav_path)
            except OSError:
                pass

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
                    await _safe_send_error(
                        websocket,
                        "Invalid control message",
                    )
                    continue

                if control.get("type") == "stop":
                    success = True
                    bytes_per_frame = (
                        audio_channels * audio_sample_width
                        if audio_channels and audio_sample_width
                        else 0
                    )
                    history_frames = (
                        len(audio_history) // bytes_per_frame
                        if bytes_per_frame
                        else 0
                    )
                    if (
                        history_frames
                        and total_audio_frames_received > committed_audio_frames
                    ):
                        history_start_frame = (
                            total_audio_frames_received - history_frames
                        )
                        discard_before_frames = max(
                            0,
                            committed_audio_frames - history_start_frame,
                        )
                        success = await process_audio_buffer(
                            final=True,
                            audio_data_override=bytes(audio_history),
                            audio_frames_override=history_frames,
                            discard_before_seconds_override=(
                                discard_before_frames / audio_sample_rate
                            ),
                        )

                    if not success:
                        await websocket.close(
                            code=1011,
                            reason="Transcript persistence failed",
                        )
                        return

                    if current_turn_speaker and current_turn_text.strip():
                        success = await _finalize_current_turn(
                            websocket,
                            client,
                            user_id,
                            lecture_id,
                            current_turn_speaker,
                            current_turn_role,
                            current_turn_text,
                            current_turn_start,
                            current_turn_number,
                        )

                        if not success:
                            await websocket.close(
                                code=1011,
                                reason="Transcript persistence failed",
                            )
                            return

                    logger.info(
                        "Transcription session stopped lecture_id=%s session_id=%s windows=%s",
                        lecture_id,
                        session_id,
                        processed_windows,
                    )

                    await websocket.send_json(
                        {
                            "type": "stopped",
                            "processed_windows": processed_windows,
                        }
                    )

                    await websocket.close(
                        code=1000,
                        reason="Lecture stopped",
                    )

                    return

                await _safe_send_error(
                    websocket,
                    "Unknown control message",
                )

                continue

            wav_bytes = message.get("bytes")

            if wav_bytes is None:
                await _safe_send_error(
                    websocket,
                    "Expected a WAV audio message",
                )
                continue

            if not wav_bytes:
                continue

            if len(wav_bytes) > MAX_AUDIO_MESSAGE_BYTES:
                await _safe_send_error(
                    websocket,
                    "Audio window exceeds the 5MB limit",
                )

                await websocket.close(
                    code=4409,
                    reason="Audio message too large",
                )

                return

            try:
                (
                    sample_rate,
                    channels,
                    sample_width,
                    frames,
                    audio_data,
                ) = _extract_wav_audio(wav_bytes)

                if audio_sample_rate is None:
                    audio_sample_rate = sample_rate
                    audio_channels = channels
                    audio_sample_width = sample_width

                if (
                    sample_rate != audio_sample_rate
                    or channels != audio_channels
                    or sample_width != audio_sample_width
                ):
                    await _safe_send_error(
                        websocket,
                        "Audio format changed during the lecture",
                    )
                    continue

                audio_buffer.extend(audio_data)
                audio_buffer_frames += frames
                audio_history.extend(audio_data)
                total_audio_frames_received += frames

                bytes_per_frame = audio_channels * audio_sample_width
                history_limit_frames = int(
                    audio_sample_rate * PROCESSING_WINDOW_SECONDS
                )
                history_limit_bytes = history_limit_frames * bytes_per_frame
                if len(audio_history) > history_limit_bytes:
                    del audio_history[: len(audio_history) - history_limit_bytes]

                buffer_duration = audio_buffer_frames / audio_sample_rate

                if buffer_duration >= PROCESSING_WINDOW_SECONDS:
                    processed_before = processed_windows
                    success = await process_audio_buffer()

                    if not success:
                        await websocket.close(
                            code=1011,
                            reason="Transcript persistence failed",
                        )
                        return

                    if processed_windows > processed_before:
                        committed_audio_frames = max(
                            committed_audio_frames,
                            total_audio_frames_received
                            - int(
                                audio_sample_rate
                                * WINDOW_TAIL_HOLDBACK_SECONDS
                            ),
                        )

                    audio_overlap_frames = min(
                        int(audio_sample_rate * AUDIO_WINDOW_OVERLAP_SECONDS),
                        audio_buffer_frames,
                    )
                    overlap_bytes = audio_overlap_frames * bytes_per_frame
                    if overlap_bytes:
                        audio_buffer[:] = audio_buffer[-overlap_bytes:]
                    else:
                        audio_buffer.clear()
                    audio_buffer_frames = audio_overlap_frames

            except Exception:
                logger.exception(
                    "Could not add audio to processing buffer "
                    "lecture_id=%s session_id=%s",
                    lecture_id,
                    session_id,
                )

                await _safe_send_error(
                    websocket,
                    "Audio window could not be added to the processing buffer",
                )

                continue

    except WebSocketDisconnect:
        logger.info(
            "Client disconnected lecture_id=%s session_id=%s windows=%s",
            lecture_id,
            session_id,
            processed_windows,
        )

    except RuntimeError as exc:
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

        await _safe_send_error(
            websocket,
            "Unexpected transcription service error",
        )

    finally:
        audio_history.clear()
        audio_buffer.clear()

        try:
            for filename in os.listdir(work_dir):
                os.remove(
                    os.path.join(
                        work_dir,
                        filename,
                    )
                )

            os.rmdir(work_dir)

        except OSError:
            pass
