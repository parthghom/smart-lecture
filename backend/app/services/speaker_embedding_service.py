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
        embedding = np.asarray(embedding, dtype=np.float32)

        norm = np.linalg.norm(embedding)

        if norm == 0:
            return embedding

        return embedding / norm

    @staticmethod
    def cosine_similarity(embedding_a, embedding_b):
        a = SpeakerEmbeddingService.normalize_embedding(embedding_a)
        b = SpeakerEmbeddingService.normalize_embedding(embedding_b)

        return float(np.dot(a, b))