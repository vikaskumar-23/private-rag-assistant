"""Validation helpers for user uploads: sniff real file types instead of trusting names."""

import threading

from fastapi import HTTPException, UploadFile

from app.state import AppState

_IMAGE_MAGIC = {b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpg"}
# One upload at a time, so two of them cannot both take the last room of an account.
UPLOAD = threading.Lock()
IMAGE_TYPES = {"png": "image/png", "jpg": "image/jpeg", "webp": "image/webp"}


def image_extension(head: bytes) -> str | None:
    for magic, ext in _IMAGE_MAGIC.items():
        if head.startswith(magic):
            return ext
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    return None


def read_limited(upload: UploadFile, max_mb: int) -> bytes:
    """Read an upload fully, refusing anything larger than max_mb."""
    max_bytes = max_mb * 2**20
    data = upload.file.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise HTTPException(413, f"{upload.filename or 'File'} is larger than {max_mb} MB")
    return data


def account_room(state: AppState) -> int:
    """Accounts on the hosted copy hold M MB of documents and chat images; the bytes left."""
    limit = state.settings.accounts.max_account_mb
    left = limit * 2**20 - sum(
        f.stat().st_size for f in state.uploads_dir.rglob("*") if f.is_file()
    )
    if left <= 0:
        raise HTTPException(413, f"This account has used its {limit} MB")
    return left


def require_room(size: int, room: int) -> None:
    if size > room:
        raise HTTPException(413, f"This account has {room / 2**20:.1f} MB left")
