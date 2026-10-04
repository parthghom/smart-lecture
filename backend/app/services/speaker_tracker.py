"""
Session-level speaker tracking.

Keeps stable display names for speakers detected during one
live transcription session.
"""


class SpeakerTracker:
    def __init__(self):
        self.speaker_map = {}
        self.next_speaker_number = 1

    def reset(self):
        self.speaker_map.clear()
        self.next_speaker_number = 1

    def get_display_name(self, speaker_id):
        if speaker_id not in self.speaker_map:
            self.speaker_map[speaker_id] = (
                f"Speaker {self.next_speaker_number}"
            )
            self.next_speaker_number += 1

        return self.speaker_map[speaker_id]

    def convert_segments(self, segments):
        converted = []

        for segment in segments:
            converted.append({
                "start": segment["start"],
                "end": segment["end"],
                "speaker": self.get_display_name(segment["speaker"]),
                "text": segment["text"],
            })

        return converted