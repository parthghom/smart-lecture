import os
from typing import List, Dict, Any

import torch
import soundfile as sf
from dotenv import load_dotenv
from pyannote.audio import Pipeline


load_dotenv()


class SpeakerDiarizer:
    """
    Speaker diarization module for Smart Lecture.

    Responsibilities:
    - Load audio
    - Run Pyannote Community-1
    - Automatically discover speakers
    - Return timestamped speaker segments
    - Clean very small fragments
    """

    def __init__(self):
        self.device = torch.device(
            "cuda" if torch.cuda.is_available() else "cpu"
        )

        print(f"Using device: {self.device}")

        if torch.cuda.is_available():
            print(
                f"GPU: {torch.cuda.get_device_name(0)}"
            )

        token = os.getenv("HF_TOKEN")

        if not token:
            raise RuntimeError(
                "HF_TOKEN not found in .env"
            )

        print("Loading Pyannote Community-1...")

        self.pipeline = Pipeline.from_pretrained(
            "pyannote/speaker-diarization-community-1",
            token=token,
        )

        self.pipeline.to(self.device)

        print("Pyannote loaded successfully.")

    # ---------------------------------------------------------
    # Load audio
    # ---------------------------------------------------------

    def load_audio(self, audio_path: str):

        print(f"Loading audio: {audio_path}")

        waveform, sample_rate = sf.read(audio_path)

        waveform = torch.tensor(
            waveform,
            dtype=torch.float32
        )

        # Mono audio
        if waveform.ndim == 1:
            waveform = waveform.unsqueeze(0)

        # Stereo/multichannel -> channels x time
        else:
            waveform = waveform.T

        audio = {
            "waveform": waveform,
            "sample_rate": sample_rate,
        }

        duration = waveform.shape[1] / sample_rate

        print(
            f"Sample rate: {sample_rate} Hz"
        )

        print(
            f"Duration: {duration:.2f} seconds"
        )

        return audio, duration

    # ---------------------------------------------------------
    # Run diarization
    # ---------------------------------------------------------

    def diarize(
        self,
        audio_path: str,
        min_speakers: int = None,
        max_speakers: int = None,
    ) -> List[Dict[str, Any]]:

        audio, audio_duration = self.load_audio(
            audio_path
        )

        print("\nRunning speaker diarization...")

        kwargs = {}

        # IMPORTANT:
        # We do NOT specify an exact number of speakers.
        # The model determines the speaker count automatically.

        if min_speakers is not None:
            kwargs["min_speakers"] = min_speakers

        if max_speakers is not None:
            kwargs["max_speakers"] = max_speakers

        output = self.pipeline(
            audio,
            **kwargs
        )

        diarization = output.speaker_diarization

        segments = []

        for turn, speaker in diarization:

            segments.append(
                {
                    "start": round(turn.start, 3),
                    "end": round(turn.end, 3),
                    "duration": round(
                        turn.end - turn.start,
                        3
                    ),
                    "speaker": speaker,
                }
            )

        print(
            f"\nRaw segments: {len(segments)}"
        )

        return self._clean_segments(
            segments
        )

    # ---------------------------------------------------------
    # Clean fragmented segments
    # ---------------------------------------------------------

    def _clean_segments(
        self,
        segments: List[Dict[str, Any]],
        min_segment_duration: float = 0.30,
        merge_gap: float = 0.20,
    ) -> List[Dict[str, Any]]:

        if not segments:
            return []

        # Remove extremely tiny fragments.
        filtered = [
            segment
            for segment in segments
            if segment["duration"]
            >= min_segment_duration
        ]

        cleaned = []

        for segment in filtered:

            if not cleaned:
                cleaned.append(segment)
                continue

            previous = cleaned[-1]

            gap = (
                segment["start"]
                - previous["end"]
            )

            # Same speaker + very small gap:
            # merge them into one turn.
            if (
                previous["speaker"]
                == segment["speaker"]
                and gap <= merge_gap
            ):

                previous["end"] = segment["end"]

                previous["duration"] = round(
                    previous["end"]
                    - previous["start"],
                    3
                )

            else:
                cleaned.append(segment)

        print(
            f"Cleaned segments: {len(cleaned)}"
        )

        return cleaned

    # ---------------------------------------------------------
    # Speaker summary
    # ---------------------------------------------------------

    def speaker_summary(
        self,
        segments: List[Dict[str, Any]]
    ) -> Dict[str, float]:

        summary = {}

        for segment in segments:

            speaker = segment["speaker"]

            summary[speaker] = (
                summary.get(speaker, 0)
                + segment["duration"]
            )

        return {
            speaker: round(time, 2)
            for speaker, time
            in summary.items()
        }


# =============================================================
# Standalone test
# =============================================================

if __name__ == "__main__":

    AUDIO_FILE = (
        "test_audio/"
        "ElevenLabs_Untitled_project.wav"
    )

    diarizer = SpeakerDiarizer()

    segments = diarizer.diarize(
        AUDIO_FILE
    )

    summary = diarizer.speaker_summary(
        segments
    )

    print("\n" + "=" * 60)
    print("SPEAKER SUMMARY")
    print("=" * 60)

    for speaker, duration in sorted(
        summary.items()
    ):
        print(
            f"{speaker}: "
            f"{duration:.2f} seconds"
        )

    print(
        f"\nDetected speakers: "
        f"{len(summary)}"
    )

    print("\n" + "=" * 60)
    print("SPEAKER SEGMENTS")
    print("=" * 60)

    for segment in segments:

        print(
            f"{segment['start']:7.2f}s -> "
            f"{segment['end']:7.2f}s | "
            f"{segment['speaker']}"
        )