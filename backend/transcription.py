from faster_whisper import WhisperModel


class Transcriber:
   

    def __init__(
        self,
        model_size="medium",
        device=None,
        compute_type=None
    ):
        import torch
        if device is None:
            device = "cuda" if torch.cuda.is_available() else "cpu"
        if compute_type is None:
            compute_type = "float16" if device == "cuda" else "int8"
        print(f"Loading Whisper model: {model_size}...")

        self.model = WhisperModel(
            model_size,
            device=device,
            compute_type=compute_type
        )

        print("Whisper loaded successfully.")

    def transcribe(self, audio_path):

        print(f"\nTranscribing: {audio_path}")
        print("Please wait...")

        segments, info = self.model.transcribe(
            audio_path,

            # Automatic language detection
            language=None,

            # Better accuracy than greedy decoding
            beam_size=5,

            # Include word-level timestamps.
            # We need these later for speaker alignment.
            word_timestamps=True,

            # Helps prevent hallucinated text during silence.
            vad_filter=True
        )

        results = []

        for segment in segments:

            words = []

            if segment.words:
                for word in segment.words:
                    words.append({
                        "start": word.start,
                        "end": word.end,
                        "word": word.word
                    })

            results.append({
                "start": segment.start,
                "end": segment.end,
                "text": segment.text.strip(),
                "words": words
            })

        return {
            "language": info.language,
            "language_probability": info.language_probability,
            "duration": info.duration,
            "segments": results
        }


if __name__ == "__main__":

    AUDIO_FILE = (
        "test_audio/"
        "ElevenLabs_Untitled_project.wav"
    )

    transcriber = Transcriber(
        model_size="medium"
    )

    result = transcriber.transcribe(
        AUDIO_FILE
    )

    print("\n" + "=" * 60)
    print("TRANSCRIPTION")
    print("=" * 60)

    print(
        f"Detected language: "
        f"{result['language']}"
    )

    print(
        f"Language probability: "
        f"{result['language_probability']:.2f}"
    )

    print(
        f"Duration: "
        f"{result['duration']:.2f}s"
    )

    print("\n" + "=" * 60)

    for segment in result["segments"]:

        print(
            f"{segment['start']:7.2f}s -> "
            f"{segment['end']:7.2f}s | "
            f"{segment['text']}"
        )