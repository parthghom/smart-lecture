"""Create a persistent teacher voice embedding from a short browser recording."""

import os
import tempfile

import numpy as np
import soundfile as sf

from app.services.audio_service import convert_webm_to_wav
from app.services.diarization_service import extract_teacher_embedding


MIN_SAMPLE_SECONDS = 5.0
MAX_SAMPLE_SECONDS = 25.0
MIN_RMS_LEVEL = 0.002


class TeacherVoiceSampleError(ValueError):
    """The uploaded recording is not suitable for voice enrollment."""


def create_teacher_embedding(webm_bytes: bytes) -> list[float]:
    """Decode a WebM recording, validate it, and return its voice embedding.

    The original recording is held only in a temporary file for processing and
    removed before this function returns. Only the resulting embedding is saved.
    """
    if not webm_bytes:
        raise TeacherVoiceSampleError("The recording is empty. Please record again.")

    with tempfile.TemporaryDirectory(prefix="smartlecture_teacher_") as work_dir:
        wav_path = os.path.join(work_dir, "teacher_sample.wav")
        if not convert_webm_to_wav(webm_bytes, wav_path):
            raise TeacherVoiceSampleError(
                "The recording could not be decoded. Please record again in Chrome."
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
                "Please keep the teacher voice sample under 25 seconds."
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
