"""Request and response models for the HTTP API."""

from typing import Literal

from pydantic import BaseModel, Field


class Health(BaseModel):
    status: Literal["ok"]
    ollama: bool


class Model(BaseModel):
    name: str
    parameter_size: str | None
    quantization: str | None
    size_bytes: int
    vision: bool
    default: bool


class SessionCreate(BaseModel):
    title: str = Field(default="New chat", min_length=1, max_length=120)


class Session(BaseModel):
    id: str
    title: str
    created_at: str


class Citation(BaseModel):
    n: int
    document_id: str
    filename: str
    page: int
    chunk_id: str
    text: str


class Message(BaseModel):
    id: int
    session_id: str
    role: Literal["user", "assistant"]
    kind: Literal["text", "image", "voice"]
    content: str
    attachment_path: str | None
    citations: list[Citation] | None
    created_at: str


class Scope(BaseModel):
    document_ids: list[str]


class Document(BaseModel):
    id: str
    filename: str
    pages: int | None
    chunks: int
    status: Literal["added", "processing", "ready", "failed"]
    kind: Literal["pdf", "image"]
    created_at: str


class PageText(BaseModel):
    document_id: str
    filename: str
    page: int
    pages: int
    text: str
    kind: Literal["pdf", "image"] = "pdf"  # for an image, text is its description


class Transcript(BaseModel):
    text: str
    language: str
    duration_s: float
