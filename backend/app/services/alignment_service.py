"""
Align Faster-Whisper word timestamps with Pyannote speaker
diarization segments.
"""

from app.utils.logger import get_logger

logger = get_logger(__name__)


def _best_diarization_segment(start, end, diarization_segments):
    best_segment = None
    best_overlap = 0.0
    for segment in diarization_segments:
        overlap = calculate_overlap(start, end, segment["start"], segment["end"])
        if overlap > best_overlap:
            best_overlap = overlap
            best_segment = segment

    if best_segment is None:
        midpoint = (start + end) / 2
        best_segment = next(
            (
                segment
                for segment in diarization_segments
                if segment["start"] <= midpoint <= segment["end"]
            ),
            None,
        )
    return best_segment


def calculate_overlap(start1, end1, start2, end2):
    overlap_start = max(start1, start2)
    overlap_end = min(end1, end2)

    if overlap_end <= overlap_start:
        return 0.0

    return overlap_end - overlap_start


def assign_speaker_to_word(word, diarization_segments):
    best_segment = _best_diarization_segment(
        word["start"], word["end"], diarization_segments
    )
    return best_segment["speaker"] if best_segment else "UNKNOWN"


def assign_role_to_word(word, diarization_segments):
    best_segment = _best_diarization_segment(
        word["start"], word["end"], diarization_segments
    )
    return best_segment.get("role") if best_segment else None


def align_transcript(transcription, diarization_segments):
    aligned_segments = []

    for segment in transcription.get("segments", []):
        words = segment.get("words", [])

        if not words:
            speaker = assign_speaker_to_word(
                {
                    "start": segment["start"],
                    "end": segment["end"],
                },
                diarization_segments,
            )

            aligned_segments.append(
                {
                    "start": segment["start"],
                    "end": segment["end"],
                    "speaker": speaker,
                    "role": assign_role_to_word(
                        {"start": segment["start"], "end": segment["end"]},
                        diarization_segments,
                    ),
                    "text": segment["text"],
                }
            )

            continue

        current_speaker = None
        current_words = []
        current_start = None
        current_end = None
        current_role = None

        for word in words:
            speaker = assign_speaker_to_word(
                word,
                diarization_segments,
            )

            word_text = word["text"].strip()

            if not word_text:
                continue

            if current_speaker is None:
                current_speaker = speaker
                current_words = [word_text]
                current_start = word["start"]
                current_end = word["end"]
                current_role = assign_role_to_word(word, diarization_segments)
                continue

            if speaker == current_speaker:
                current_words.append(word_text)
                current_end = word["end"]
                word_role = assign_role_to_word(word, diarization_segments)
                if current_role is None:
                    current_role = word_role
                elif word_role is not None and word_role != current_role:
                    current_role = None
                continue

            aligned_segments.append(
                {
                    "start": round(current_start, 3),
                    "end": round(current_end, 3),
                    "speaker": current_speaker,
                    "role": current_role,
                    "text": " ".join(current_words).strip(),
                }
            )

            current_speaker = speaker
            current_words = [word_text]
            current_start = word["start"]
            current_end = word["end"]
            current_role = assign_role_to_word(word, diarization_segments)

        if current_speaker is not None and current_words:
            aligned_segments.append(
                {
                    "start": round(current_start, 3),
                    "end": round(current_end, 3),
                    "speaker": current_speaker,
                    "role": current_role,
                    "text": " ".join(current_words).strip(),
                }
            )

    return aligned_segments


def merge_speaker_segments(aligned_segments):
    if not aligned_segments:
        return []

    merged = [aligned_segments[0].copy()]

    for current in aligned_segments[1:]:
        previous = merged[-1]

        if current["speaker"] == previous["speaker"]:
            previous["end"] = current["end"]
            previous["text"] = previous["text"].strip() + " " + current["text"].strip()
            if previous.get("role") is None:
                previous["role"] = current.get("role")
            elif current.get("role") is not None and current["role"] != previous["role"]:
                previous["role"] = None
        else:
            merged.append(current.copy())

    return merged
