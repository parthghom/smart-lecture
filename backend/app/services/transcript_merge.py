"""
Merge overlapping transcript windows.

The frontend sends rolling audio windows with overlap.
This service removes the portion of the new transcript that
has already been emitted in the previous window.
"""

import re


def normalize_words(text: str) -> list[str]:
    return re.findall(r"\b[\w']+\b", text.lower())


def merge_transcripts(previous_text: str, new_text: str) -> str:
    if not previous_text:
        return new_text.strip()

    if not new_text:
        return ""

    previous_words = normalize_words(previous_text)
    new_words = normalize_words(new_text)

    if not previous_words or not new_words:
        return new_text.strip()

    max_overlap = min(
        len(previous_words),
        len(new_words),
        80,
    )

    best_overlap = 0

    for size in range(max_overlap, 2, -1):
        if previous_words[-size:] == new_words[:size]:
            best_overlap = size
            break

    if best_overlap == 0:
        return new_text.strip()

    remaining_words = new_words[best_overlap:]

    if not remaining_words:
        return ""

    return " ".join(remaining_words)
