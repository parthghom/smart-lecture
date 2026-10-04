import numpy as np
from app.services.speaker_embedding_service import SpeakerEmbeddingService


class PersistentSpeakerTracker:
    def __init__(
        self,
        similarity_threshold: float = 0.70,
        strong_similarity_threshold: float = 0.75,
        relaxed_similarity_threshold: float = 0.62,
        max_embedding_samples: int = 20,
    ):
        self.similarity_threshold = similarity_threshold
        self.strong_similarity_threshold = strong_similarity_threshold
        self.relaxed_similarity_threshold = relaxed_similarity_threshold
        self.max_embedding_samples = max_embedding_samples

        self.speakers = {}
        self.next_speaker_number = 1

    def reset(self):
        self.speakers.clear()
        self.next_speaker_number = 1

    def _create_speaker(self, embedding):
        speaker_name = f"Speaker {self.next_speaker_number}"

        normalized_embedding = SpeakerEmbeddingService.normalize_embedding(embedding)

        self.speakers[speaker_name] = {
            "embedding": normalized_embedding,
            "embeddings": [normalized_embedding],
            "samples": 1,
        }

        self.next_speaker_number += 1

        return speaker_name

    def _calculate_best_similarity(self, embedding, speaker_data):
        best_similarity = -1.0

        for stored_embedding in speaker_data["embeddings"]:
            similarity = SpeakerEmbeddingService.cosine_similarity(
                embedding,
                stored_embedding,
            )

            if similarity > best_similarity:
                best_similarity = similarity

        return best_similarity

    def identify(self, embedding):
        embedding = SpeakerEmbeddingService.normalize_embedding(embedding)

        if not self.speakers:
            return self._create_speaker(embedding)

        similarities = []

        for speaker_name, data in self.speakers.items():
            similarity = self._calculate_best_similarity(
                embedding,
                data,
            )

            similarities.append(
                (
                    similarity,
                    speaker_name,
                )
            )

        similarities.sort(
            key=lambda item: item[0],
            reverse=True,
        )

        best_similarity, best_speaker = similarities[0]

        second_best_similarity = similarities[1][0] if len(similarities) > 1 else -1.0

        speaker_data = self.speakers[best_speaker]

        should_match_existing_speaker = best_similarity >= self.similarity_threshold

        if (
            not should_match_existing_speaker
            and speaker_data["samples"] >= 3
            and best_similarity >= self.relaxed_similarity_threshold
        ):
            similarity_gap = best_similarity - second_best_similarity

            if second_best_similarity < 0 or similarity_gap >= 0.03:
                should_match_existing_speaker = True

        if should_match_existing_speaker:
            speaker_data["embeddings"].append(embedding)

            if len(speaker_data["embeddings"]) > self.max_embedding_samples:
                speaker_data["embeddings"].pop(0)

            speaker_data["samples"] += 1

            if best_similarity >= self.strong_similarity_threshold:
                old_embedding = speaker_data["embedding"]
                samples = speaker_data["samples"]

                weight = min(samples, 10)

                updated_embedding = (old_embedding * weight + embedding) / (weight + 1)

                updated_embedding = SpeakerEmbeddingService.normalize_embedding(
                    updated_embedding
                )

                speaker_data["embedding"] = updated_embedding

            return best_speaker

        return self._create_speaker(embedding)

    def get_speakers(self):
        return {
            speaker: {
                "samples": data["samples"],
            }
            for speaker, data in self.speakers.items()
        }
