"""Create a persistent teacher voice embedding from a short browser recording."""

import os
import tempfile
from pathlib import Path

import numpy as np
import soundfile as sf

from app.services.audio_service import convert_audio_to_wav
from app.services.diarization_service import extract_teacher_embedding


MIN_SAMPLE_SECONDS = 5.0
MAX_SAMPLE_SECONDS = 60.0
MIN_RMS_LEVEL = 0.002
SUPPORTED_AUDIO_SUFFIXES = {".webm", ".wav", ".mp3", ".m4a", ".ogg", ".flac", ".aac"}


class TeacherVoiceSampleError(ValueError):
    """The uploaded recording is not suitable for voice enrollment."""


def create_teacher_embedding(audio_bytes: bytes, filename: str) -> list[float]:
    """Decode an uploaded or recorded audio sample and return its embedding.

    The original recording is held only in a temporary file for processing and
    removed before this function returns. Only the resulting embedding is saved.
    """
    if not audio_bytes:
        raise TeacherVoiceSampleError("The audio file is empty. Please choose another file.")

    source_suffix = Path(filename).suffix.lower()
    if source_suffix not in SUPPORTED_AUDIO_SUFFIXES:
        supported = ", ".join(sorted(SUPPORTED_AUDIO_SUFFIXES))
        raise TeacherVoiceSampleError(
            f"Unsupported audio format. Choose a file with one of these extensions: {supported}."
        )

    with tempfile.TemporaryDirectory(prefix="smartlecture_teacher_") as work_dir:
        wav_path = os.path.join(work_dir, "teacher_sample.wav")
        if not convert_audio_to_wav(audio_bytes, wav_path, source_suffix):
            raise TeacherVoiceSampleError(
                "The audio file could not be decoded. Try a WAV, MP3, M4A, WebM, OGG, FLAC, or AAC file."
            )

        try:
            audio, sample_rate = sf.read(wav_path, dtype="float32")
        except Exception as exc:
            raise TeacherVoiceSampleError(
                "The recording could not be read. Please record again."
            ) from exc

        if audio.ndim == 2:
            audio = np.mean(audio, axis=1)
        duration = len(audio) / sample_rate if sample_rate else 0
        if duration < MIN_SAMPLE_SECONDS:
            raise TeacherVoiceSampleError(
                "Please record at least 5 seconds of clear speech."
            )
        if duration > MAX_SAMPLE_SECONDS:
            raise TeacherVoiceSampleError(
                "Please keep the teacher voice file to 1 minute or less."
            )
        if not np.isfinite(audio).all() or float(np.sqrt(np.mean(audio**2))) < MIN_RMS_LEVEL:
            raise TeacherVoiceSampleError(
                "The recording sounds too quiet. Please record again in a quiet room."
            )

        try:
            return extract_teacher_embedding(wav_path)
        except ValueError as exc:
            raise TeacherVoiceSampleError(
                "A clear single-speaker voice could not be identified. "
                "Please record the teacher alone in a quiet room."
            ) from exc
