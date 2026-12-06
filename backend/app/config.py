"""
Centralized settings. Keep constants here instead of scattering them
across routers/services, so tuning the pipeline is a one-file change.
"""

# --- Whisper ---
WHISPER_MODEL_SIZE = (
    "medium"  # "base" for more speed, "medium"/"large-v3" for more accuracy
)
WHISPER_DEVICE = "cuda"  # "cuda" if you have a GPU
WHISPER_COMPUTE_TYPE = "float16"  # "float16" on GPU
WHISPER_LANGUAGE = None

# --- Audio chunking ---
# Frontend sends one MediaRecorder chunk every TIMESLICE_MS (see frontend/app.js).
# The backend accumulates CHUNK_WINDOW_SECONDS worth of chunks before transcribing.
CHUNK_WINDOW_SECONDS = 15

# --- CORS ---
ALLOWED_ORIGINS = ["*"]  # tighten this to your frontend's actual origin in production
