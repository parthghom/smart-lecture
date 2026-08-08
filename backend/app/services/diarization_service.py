"""
Placeholder for pyannote.audio speaker diarization + speaker verification.

Planned interface (to be implemented next):

    def enroll_teacher(reference_wav_path: str) -> None:
        # Compute and store the teacher's voice embedding.
        ...

    def is_teacher_segment(wav_path: str) -> bool:
        # Compare a transcribed chunk's speaker embedding against the
        # enrolled teacher embedding; return True if it matches.
        ...

Keeping this as its own service (rather than inline in the router) means
the WebSocket route doesn't need to change when this gets implemented —
only this file does.
"""