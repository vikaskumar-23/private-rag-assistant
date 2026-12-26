"""Speech-to-text with faster-whisper on CPU. The model loads on first use."""

import threading
from pathlib import Path
from typing import Any

from app.config import WhisperSettings


class TranscriptionError(ValueError):
    """The audio could not be decoded or transcribed."""


class Transcriber:
    def __init__(self, cfg: WhisperSettings, models_dir: Path) -> None:
        self.cfg = cfg
        self.models_dir = models_dir
        self._model: Any = None
        self._lock = threading.Lock()

    def _load(self) -> Any:
        with self._lock:
            if self._model is None:
                from faster_whisper import WhisperModel

                self._model = WhisperModel(
                    self.cfg.model,
                    device=self.cfg.device,
                    compute_type=self.cfg.compute_type,
                    download_root=str(self.models_dir),
                )
        return self._model

    def transcribe(self, path: str) -> dict[str, Any]:
        import av

        model = self._load()
        try:
            segments, info = model.transcribe(path, beam_size=5, vad_filter=True)
            text = " ".join(segment.text.strip() for segment in segments).strip()
        except av.error.FFmpegError as exc:
            raise TranscriptionError("Could not decode the audio file") from exc
        return {"text": text, "language": info.language, "duration_s": round(info.duration, 2)}
