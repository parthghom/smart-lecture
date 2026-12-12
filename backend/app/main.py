"""
App entrypoint. Keep this file minimal — it should only create the app,
attach middleware, and include routers. All real logic lives in
routers/ and services/.

Run from the backend/ directory:
    uvicorn app.main:app --reload --port 8000
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import ALLOWED_ORIGINS, WHISPER_MODEL_SIZE
from app.routers import materials, notes, questions, subjects, transcribe_ws

app = FastAPI(title="SmartLecture AI")

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(transcribe_ws.router)
app.include_router(subjects.router)
app.include_router(materials.router)
app.include_router(notes.router)
app.include_router(questions.router)


@app.get("/health")
async def health():
    return {"status": "ok", "model": WHISPER_MODEL_SIZE}
