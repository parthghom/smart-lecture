"""
Speaker diarization service using Pyannote Community-1.
"""

import soundfile as sf
import torch
from pyannote.audio import Pipeline

from app.services.persistent_speaker_tracker import PersistentSpeakerTracker
from app.utils.logger import get_logger

logger = get_logger(__name__)


class SpeakerDiarizer:
    def __init__(self):
        logger.info("Loading Pyannote speaker diarization model...")

        self.pipeline = Pipeline.from_pretrained(
            "pyannote/speaker-diarization-community-1"
        )

        self.speaker_tracker = PersistentSpeakerTracker(similarity_threshold=0.70)

        logger.info("Pyannote speaker diarization model loaded.")

    def reset(self):
        self.speaker_tracker.reset()

    def diarize(
        self,
        wav_path: str,
        min_speakers: int | None = None,
        max_speakers: int | None = None,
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

        output = self.pipeline(
            audio,
            min_speakers=min_speakers,
            max_speakers=max_speakers,
        )

        diarization = output.speaker_diarization
        speaker_embeddings = output.speaker_embeddings

        speaker_labels = list(diarization.labels())

        speaker_map = {}

        for index, speaker_label in enumerate(speaker_labels):
            embedding = speaker_embeddings[index]

            speaker_map[speaker_label] = self.speaker_tracker.identify(embedding)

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
                }
            )

        return segments


_diarizer = SpeakerDiarizer()


def diarize_wav(
    wav_path: str,
    min_speakers: int | None = None,
    max_speakers: int | None = None,
) -> list[dict]:

    return _diarizer.diarize(
        wav_path,
        min_speakers=min_speakers,
        max_speakers=max_speakers,
    )


def reset_speaker_tracking():
    _diarizer.reset()
