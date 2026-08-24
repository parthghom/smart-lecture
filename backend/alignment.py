from diarization import SpeakerDiarizer
from transcription import Transcriber


def calculate_overlap(
    start1,
    end1,
    start2,
    end2
):
    """
    Calculate the amount of time two intervals overlap.
    """

    overlap_start = max(start1, start2)
    overlap_end = min(end1, end2)

    return max(
        0.0,
        overlap_end - overlap_start
    )


def assign_speaker(
    transcription_segment,
    diarization_segments
):
    """
    Assign the speaker whose diarization interval
    has the greatest overlap with the transcription segment.
    """

    best_speaker = "UNKNOWN"
    best_overlap = 0.0

    text_start = transcription_segment["start"]
    text_end = transcription_segment["end"]

    for speaker_segment in diarization_segments:

        overlap = calculate_overlap(
            text_start,
            text_end,
            speaker_segment["start"],
            speaker_segment["end"]
        )

        if overlap > best_overlap:
            best_overlap = overlap
            best_speaker = speaker_segment["speaker"]

    return best_speaker


def align_transcript(
    transcription,
    diarization_segments
):
    """
    Combine Whisper transcription with Pyannote speakers.
    """

    aligned = []

    for segment in transcription["segments"]:

        speaker = assign_speaker(
            segment,
            diarization_segments
        )

        aligned.append({
            "start": round(
                segment["start"],
                3
            ),
            "end": round(
                segment["end"],
                3
            ),
            "speaker": speaker,
            "text": segment["text"],
        })

    return aligned


def merge_speaker_segments(
    aligned_segments
):
    """
    Merge consecutive transcription segments
    belonging to the same speaker.
    """

    if not aligned_segments:
        return []

    merged = []

    for segment in aligned_segments:

        if not merged:
            merged.append({
                "start": segment["start"],
                "end": segment["end"],
                "speaker": segment["speaker"],
                "text": segment["text"],
            })
            continue

        previous = merged[-1]

        if (
            previous["speaker"]
            == segment["speaker"]
        ):

            previous["end"] = segment["end"]

            previous["text"] = (
                previous["text"]
                + " "
                + segment["text"]
            )

        else:

            merged.append({
                "start": segment["start"],
                "end": segment["end"],
                "speaker": segment["speaker"],
                "text": segment["text"],
            })

    return merged


if __name__ == "__main__":

    AUDIO_FILE = (
        "test_audio/"
        "ElevenLabs_Untitled_project.wav"
    )

    print("=" * 60)
    print("SMART LECTURE SPEAKER TRANSCRIPTION")
    print("=" * 60)

    # ---------------------------------------------------------
    # 1. DIARIZATION
    # ---------------------------------------------------------

    print("\n[1/3] Running speaker diarization...")

    diarizer = SpeakerDiarizer()

    diarization_segments = diarizer.diarize(
        AUDIO_FILE
    )

    # ---------------------------------------------------------
    # 2. TRANSCRIPTION
    # ---------------------------------------------------------

    print("\n[2/3] Running transcription...")

    transcriber = Transcriber(
        model_size="medium"
    )

    transcription = transcriber.transcribe(
        AUDIO_FILE
    )

    # ---------------------------------------------------------
    # 3. ALIGNMENT
    # ---------------------------------------------------------

    print("\n[3/3] Aligning speakers with speech...")

    aligned = align_transcript(
        transcription,
        diarization_segments
    )

    final_output = merge_speaker_segments(
        aligned
    )

    # ---------------------------------------------------------
    # RESULT
    # ---------------------------------------------------------

    print("\n")
    print("=" * 60)
    print("FINAL SPEAKER-ATTRIBUTED TRANSCRIPT")
    print("=" * 60)

    for segment in final_output:

        print(
            f"\n[{segment['start']:.2f}s - "
            f"{segment['end']:.2f}s]"
        )

        print(
            f"{segment['speaker']}:"
        )

        print(
            segment["text"]
        )

    # ---------------------------------------------------------
    # SUMMARY
    # ---------------------------------------------------------

    speaker_count = len(
        set(
            segment["speaker"]
            for segment in final_output
        )
    )

    print("\n" + "=" * 60)

    print(
        f"Detected speakers: {speaker_count}"
    )

    print(
        f"Detected language: "
        f"{transcription['language']}"
    )

    print(
        f"Language probability: "
        f"{transcription['language_probability']:.2f}"
    )

    print("=" * 60)