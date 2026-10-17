"""
Speaker diarization service using Pyannote Community-1.
"""

import soundfile as sf
import torch
import threading
from pyannote.audio import Pipeline

from app.services.persistent_speaker_tracker import PersistentSpeakerTracker
from app.services.speaker_embedding_service import (
    SpeakerEmbeddingService,
    classify_speaker_role,
)
from app.utils.logger import get_logger

logger = get_logger(__name__)


class SpeakerDiarizer:
    def __init__(self):
        logger.info("Loading Pyannote speaker diarization model...")

        self.pipeline = Pipeline.from_pretrained(
            "pyannote/speaker-diarization-community-1"
        )

        self.speaker_tracker = PersistentSpeakerTracker(similarity_threshold=0.70)
        self._pipeline_lock = threading.Lock()

        logger.info("Pyannote speaker diarization model loaded.")

    def reset(self):
        self.speaker_tracker.reset()

    def diarize(
        self,
        wav_path: str,
        min_speakers: int | None = None,
        max_speakers: int | None = None,
        teacher_embedding=None,
    ) -> list[dict]:

        waveform, sample_rate = sf.read(wav_path)
        waveform = torch.from_numpy(waveform).float()

        if waveform.ndim == 1:
            waveform = waveform.unsqueeze(0)
        else:
            waveform = waveform.transpose(0, 1)

        audio = {
            "waveform": waveform,
            "sample_rate": sample_rate,
        }

        with self._pipeline_lock:
            output = self.pipeline(
                audio,
                min_speakers=min_speakers,
                max_speakers=max_speakers,
            )

        diarization = output.speaker_diarization
        speaker_embeddings = output.speaker_embeddings

        speaker_labels = list(diarization.labels())

        speaker_map = {}
        role_map = {}
        speaker_durations = {label: 0.0 for label in speaker_labels}

        for turn, _, speaker_label in diarization.itertracks(yield_label=True):
            speaker_durations[speaker_label] = (
                speaker_durations.get(speaker_label, 0.0)
                + max(0.0, turn.end - turn.start)
            )

        for index, speaker_label in enumerate(speaker_labels):
            embedding = speaker_embeddings[index]

            speaker_map[speaker_label] = self.speaker_tracker.identify(embedding)
            role, similarity = classify_speaker_role(
                embedding,
                teacher_embedding,
                speaker_durations.get(speaker_label, 0.0),
            )
            role_map[speaker_label] = role
            logger.info(
                "Teacher voice comparison speaker=%s duration=%.2f "
                "profile_loaded=%s similarity=%s role=%s",
                speaker_label,
                speaker_durations.get(speaker_label, 0.0),
                teacher_embedding is not None,
                f"{similarity:.3f}" if similarity is not None else "unavailable",
                role or "unlabeled",
            )

        segments = []

        for turn, _, speaker in diarization.itertracks(yield_label=True):
            display_speaker = speaker_map.get(
                speaker,
                "UNKNOWN",
            )

            segments.append(
                {
                    "start": round(turn.start, 3),
                    "end": round(turn.end, 3),
                    "duration": round(
                        turn.end - turn.start,
                        3,
                    ),
                    "speaker": display_speaker,
                    "role": role_map.get(speaker),
                }
            )

        return segments

    def extract_teacher_embedding(self, wav_path: str):
        waveform, sample_rate = sf.read(wav_path)
        waveform = torch.from_numpy(waveform).float()

        if waveform.ndim == 1:
            waveform = waveform.unsqueeze(0)
        else:
            waveform = waveform.transpose(0, 1)

        audio = {"waveform": waveform, "sample_rate": sample_rate}

        # Enrollment is a single-speaker sample. Constrain the pipeline to one
        # cluster so room noise or a brief background sound cannot enroll as a
        # second voice.
        with self._pipeline_lock:
            output = self.pipeline(audio, min_speakers=1, max_speakers=1)

        embeddings = output.speaker_embeddings
        if embeddings is None or len(embeddings) != 1:
            raise ValueError("Could not extract one clear teacher voice embedding")

        embedding = SpeakerEmbeddingService.normalize_embedding(embeddings[0])
        if embedding.size == 0 or not torch.isfinite(torch.from_numpy(embedding)).all():
            raise ValueError("Teacher voice sample did not produce a valid embedding")
        return embedding.tolist()


_diarizer = SpeakerDiarizer()


def diarize_wav(
    wav_path: str,
    min_speakers: int | None = None,
    max_speakers: int | None = None,
    teacher_embedding=None,
) -> list[dict]:

    return _diarizer.diarize(
        wav_path,
        min_speakers=min_speakers,
        max_speakers=max_speakers,
        teacher_embedding=teacher_embedding,
    )


def extract_teacher_embedding(wav_path: str) -> list[float]:
    return _diarizer.extract_teacher_embedding(wav_path)


def reset_speaker_tracking():
    _diarizer.reset()
