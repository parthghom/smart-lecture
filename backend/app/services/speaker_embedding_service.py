"""
Speaker embedding service using Pyannote Community-1.
"""

import numpy as np
import soundfile as sf
import torch


class SpeakerEmbeddingService:
    def __init__(self, pipeline):
        self.pipeline = pipeline

    def extract_embeddings(self, wav_path: str):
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

        segmentations = self.pipeline.get_segmentations(audio)

        embeddings = self.pipeline.get_embeddings(
            audio,
            segmentations,
            exclude_overlap=True,
        )

        return embeddings

    @staticmethod
    def normalize_embedding(embedding):
        embedding = np.asarray(embedding, dtype=np.float32).reshape(-1)

        norm = np.linalg.norm(embedding)

        if norm == 0:
            return embedding

        return embedding / norm

    @staticmethod
    def cosine_similarity(embedding_a, embedding_b):
        a = SpeakerEmbeddingService.normalize_embedding(embedding_a)
        b = SpeakerEmbeddingService.normalize_embedding(embedding_b)

        return float(np.dot(a, b))


TEACHER_MATCH_THRESHOLD = 0.78
STUDENT_NON_MATCH_THRESHOLD = 0.60
MIN_ROLE_SPEECH_SECONDS = 2.5


def classify_speaker_role(embedding, teacher_embedding, speech_duration):
    """Return a confident role, or None when the evidence is insufficient."""
    if teacher_embedding is None or speech_duration < MIN_ROLE_SPEECH_SECONDS:
        return None, None

    try:
        similarity = SpeakerEmbeddingService.cosine_similarity(
            embedding,
            teacher_embedding,
        )
    except (TypeError, ValueError):
        return None, None

    if not np.isfinite(similarity):
        return None, None
    if similarity >= TEACHER_MATCH_THRESHOLD:
        return "Teacher", similarity
    if similarity <= STUDENT_NON_MATCH_THRESHOLD:
        return "Student", similarity
    return None, similarity
