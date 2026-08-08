"""
Since consecutive audio windows now overlap by ~1 second (see frontend
app.js), the same words get transcribed twice: once at the tail of window
N, once at the head of window N+1. This module detects that duplicated
overlap and strips it, so the stitched transcript reads naturally instead
of repeating words at every window boundary.
"""

from app.utils.logger import get_logger

logger = get_logger(__name__)

# How many trailing/leading words to check for a match. Overlap is only
# ~1s of audio, so a handful of words is plenty — checking too many risks
# false-matching on common short words.
MAX_OVERLAP_WORDS = 12


def merge_transcripts(previous_text: str, new_text: str) -> str:
    """
    Given the previous window's raw transcript and the new window's raw
    transcript, find the longest suffix of `previous_text` that matches a
    prefix of `new_text`, and return `new_text` with that duplicated
    portion removed from the front.
    """
    prev_words = previous_text.split()
    new_words = new_text.split()

    max_check = min(MAX_OVERLAP_WORDS, len(prev_words), len(new_words))

    best_overlap = 0
    for size in range(max_check, 0, -1):
        if prev_words[-size:] == new_words[:size]:
            best_overlap = size
            break

    trimmed = new_words[best_overlap:]
    return " ".join(trimmed)