"""Validation helpers for user uploads: sniff real file types instead of trusting names."""

from fastapi import HTTPException, UploadFile

_IMAGE_MAGIC = {b"\x89PNG\r\n\x1a\n": "png", b"\xff\xd8\xff": "jpg"}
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
