"""faster-whisper 1.2.1 calls av.open(..., metadata_errors="ignore"); PyAV 19 removed that
argument, which broke every transcription. Guard the contract without downloading a model."""

import wave
from pathlib import Path

import av


def test_pyav_accepts_the_arguments_faster_whisper_uses(tmp_path: Path) -> None:
    path = tmp_path / "silence.wav"
    with wave.open(str(path), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(16000)
        out.writeframes(b"\x00\x00" * 1600)
    with av.open(str(path), mode="r", metadata_errors="ignore") as container:
        assert container.streams.audio
