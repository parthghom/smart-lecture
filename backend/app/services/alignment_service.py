"""
Align Faster-Whisper word timestamps with Pyannote speaker
diarization segments.
"""

from app.utils.logger import get_logger

logger = get_logger(__name__)


def calculate_overlap(start1, end1, start2, end2):
    overlap_start = max(start1, start2)
    overlap_end = min(end1, end2)

    if overlap_end <= overlap_start:
        return 0.0

    return overlap_end - overlap_start


def assign_speaker_to_word(word, diarization_segments):
    best_speaker = "UNKNOWN"
    best_overlap = 0.0

    word_start = word["start"]
    word_end = word["end"]

    for diarization_segment in diarization_segments:
        overlap = calculate_overlap(
            word_start,
            word_end,
            diarization_segment["start"],
            diarization_segment["end"],
        )

        if overlap > best_overlap:
            best_overlap = overlap
            best_speaker = diarization_segment["speaker"]

    if best_speaker == "UNKNOWN":
        word_midpoint = (word_start + word_end) / 2

        for diarization_segment in diarization_segments:
            if (
                diarization_segment["start"]
                <= word_midpoint
                <= diarization_segment["end"]
            ):
                best_speaker = diarization_segment["speaker"]
                break

    return best_speaker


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
                    "text": segment["text"],
                }
            )

            continue

        current_speaker = None
        current_words = []
        current_start = None
        current_end = None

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
                continue

            if speaker == current_speaker:
                current_words.append(word_text)
                current_end = word["end"]
                continue

            aligned_segments.append(
                {
                    "start": round(current_start, 3),
                    "end": round(current_end, 3),
                    "speaker": current_speaker,
                    "text": " ".join(current_words).strip(),
                }
            )

            current_speaker = speaker
            current_words = [word_text]
            current_start = word["start"]
            current_end = word["end"]

        if current_speaker is not None and current_words:
            aligned_segments.append(
                {
                    "start": round(current_start, 3),
                    "end": round(current_end, 3),
                    "speaker": current_speaker,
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
        else:
            merged.append(current.copy())

    return merged
