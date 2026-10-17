"""
Handles converting the raw browser audio (webm/opus) into WAV,
since Whisper expects a decoded waveform, not a container format.
"""

import subprocess
import tempfile
import os
import imageio_ffmpeg

from app.utils.logger import get_logger

logger = get_logger(__name__)


def convert_webm_to_wav(webm_bytes: bytes, wav_path: str) -> bool:
    """Convert accumulated webm/opus bytes to a 16kHz mono WAV file."""
    with tempfile.NamedTemporaryFile(suffix=".webm", delete=False) as tmp_webm:
        tmp_webm.write(webm_bytes)
        tmp_webm_path = tmp_webm.name

    try:
        result = subprocess.run(
            [
                imageio_ffmpeg.get_ffmpeg_exe(), "-y",
                "-i", tmp_webm_path,
                "-ar", "16000",
                "-ac", "1",
                "-f", "wav",
                wav_path,
            ],
            capture_output=True,
            timeout=30,
        )
        if result.returncode != 0:
            logger.warning("ffmpeg failed: %s", result.stderr.decode(errors="ignore"))
            return False
        return True
    finally:
        os.remove(tmp_webm_path)
