import uuid
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, File, HTTPException, UploadFile

from app.deps import StateDep
from app.rag.llm import OllamaError
from app.schemas import Transcript
from app.speech import TranscriptionError
from app.uploads import read_limited

router = APIRouter(prefix="/api")

_AUDIO_SUFFIXES = {".webm", ".ogg", ".oga", ".wav", ".mp3", ".m4a", ".mp4", ".flac"}


@router.post("/transcribe", response_model=Transcript)
def transcribe(state: StateDep, audio: Annotated[UploadFile, File()]) -> dict:
    suffix = Path(audio.filename or "").suffix.lower()
    if suffix not in _AUDIO_SUFFIXES:  # the name comes from outside: never part of a path
        suffix = ""
    if not (audio.content_type or "").startswith("audio/") and not suffix:
        raise HTTPException(400, "Upload an audio file (webm, ogg, wav, mp3, m4a or flac)")
    data = read_limited(audio, state.settings.limits.max_audio_mb)
    if not data:
        raise HTTPException(400, "The audio file is empty")
    path = state.tmp_dir / f"{uuid.uuid4().hex}{suffix or '.webm'}"
    path.write_bytes(data)
    try:
        return state.transcriber.transcribe(str(path))
    except TranscriptionError as exc:
        raise HTTPException(400, str(exc)) from exc
    except OllamaError as exc:  # the hosted copy's GPU is at its daily limit
        raise HTTPException(503, str(exc)) from exc
    finally:
        path.unlink(missing_ok=True)
