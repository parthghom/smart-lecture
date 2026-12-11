"""
Handles converting browser recordings and uploaded audio files into WAV,
since speech models expect a decoded waveform, not an audio container.
"""

import subprocess
import tempfile
import os
import imageio_ffmpeg

from app.utils.logger import get_logger

logger = get_logger(__name__)


def convert_audio_to_wav(audio_bytes: bytes, wav_path: str, source_suffix: str) -> bool:
    """Convert a supported audio file to a 16kHz mono WAV file."""
    with tempfile.NamedTemporaryFile(suffix=source_suffix, delete=False) as tmp_audio:
        tmp_audio.write(audio_bytes)
        tmp_audio_path = tmp_audio.name

    try:
        result = subprocess.run(
            [
                imageio_ffmpeg.get_ffmpeg_exe(), "-y",
                "-i", tmp_audio_path,
                "-ar", "16000",
                "-ac", "1",
                "-f", "wav",
                wav_path,
            ],
            capture_output=True,
            timeout=30,
        )
        if result.returncode != 0:
            logger.warning("Audio conversion failed: %s", result.stderr.decode(errors="ignore"))
            return False
        return True
    finally:
        os.remove(tmp_audio_path)
