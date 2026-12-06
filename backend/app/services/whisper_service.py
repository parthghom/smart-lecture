"""
Wraps Faster-Whisper. The model is loaded once at import time so every
WebSocket connection reuses the same loaded weights.
"""

from faster_whisper import WhisperModel

from app.config import (
    WHISPER_MODEL_SIZE,
    WHISPER_DEVICE,
    WHISPER_COMPUTE_TYPE,
)
from app.utils.logger import get_logger

logger = get_logger(__name__)

logger.info(
    "Loading Whisper model '%s' on %s...",
    WHISPER_MODEL_SIZE,
    WHISPER_DEVICE,
)

_model = WhisperModel(
    WHISPER_MODEL_SIZE,
    device=WHISPER_DEVICE,
    compute_type=WHISPER_COMPUTE_TYPE,
)

logger.info("Whisper model loaded.")


def transcribe_wav(wav_path: str, language: str = "auto") -> dict:
    """
    Run Faster-Whisper and return timestamped transcription
    segments with word-level timestamps.
    """

    segments, info = _model.transcribe(
        wav_path,
        language=None if language == "auto" else language,
        task="translate",
        vad_filter=True,
        word_timestamps=True,
    )

    transcript_segments = []

    for segment in segments:
        text = segment.text.strip()

        if not text:
            continue

        words = []

        if segment.words:
            for word in segment.words:
                word_text = word.word.strip()

                if not word_text:
                    continue

                words.append(
                    {
                        "start": round(word.start, 3),
                        "end": round(word.end, 3),
                        "text": word_text,
                    }
                )

        transcript_segments.append(
            {
                "start": round(segment.start, 3),
                "end": round(segment.end, 3),
                "text": text,
                "words": words,
            }
        )

    return {
        "segments": transcript_segments,
        "language": info.language,
        "language_probability": info.language_probability,
    }
