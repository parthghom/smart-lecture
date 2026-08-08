"""
Wraps Faster-Whisper. The model is loaded once at import time (module-level
singleton) so every WebSocket connection reuses the same loaded weights
instead of reloading per-request.
"""

from faster_whisper import WhisperModel

from app.config import WHISPER_MODEL_SIZE, WHISPER_DEVICE, WHISPER_COMPUTE_TYPE, WHISPER_LANGUAGE
from app.utils.logger import get_logger

logger = get_logger(__name__)

logger.info("Loading Whisper model '%s' on %s...", WHISPER_MODEL_SIZE, WHISPER_DEVICE)
_model = WhisperModel(WHISPER_MODEL_SIZE, device=WHISPER_DEVICE, compute_type=WHISPER_COMPUTE_TYPE)
logger.info("Whisper model loaded.")


def transcribe_wav(wav_path: str) -> str:
    """Run faster-whisper on a WAV file and return the joined transcript text."""
    segments, _info = _model.transcribe(wav_path, language=WHISPER_LANGUAGE, vad_filter=True)
    text = " ".join(seg.text.strip() for seg in segments)
    return text.strip()