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

    previous_matches = list(re.finditer(r"\b[\w']+\b", previous_text))
    new_matches = list(re.finditer(r"\b[\w']+\b", new_text))

    if not previous_matches or not new_matches:
        return new_text.strip()

    max_overlap = min(
        len(previous_matches),
        len(new_matches),
        40,
    )

    best_overlap = 0

    for size in range(max_overlap, 0, -1):
        previous_words = [
            match.group(0).lower()
            for match in previous_matches[-size:]
        ]
        new_words = [
            match.group(0).lower()
            for match in new_matches[:size]
        ]
        if previous_words == new_words:
            best_overlap = size
            break

    if best_overlap == 0:
        return new_text.strip()

    remaining = new_text[new_matches[best_overlap - 1].end():]
    return remaining.lstrip(" \t,;:.!?—-…\r\n").strip()
