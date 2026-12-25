"""PDF -> page text -> chunks. Chunks never cross a page, so every chunk cites exactly one page."""

import re
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pypdfium2 as pdfium

from app.config import ChunkingSettings
from app.rag.types import ChunkRecord

EmbedFn = Callable[[list[str]], list[list[float]]]

# Split after . ! ? (optionally followed by a closing quote or bracket) before a capital or digit.
_SENTENCE_END = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][\"')\]]))\s+(?=[\"'(\[]?[A-Z0-9])")
_LINE_HYPHEN = re.compile(r"(\w)-\n(?=[a-z])")


class PdfError(ValueError):
    """The file could not be read as a PDF."""


def clean_page(raw: str) -> str:
    # PDFium reports a hyphen at a line break as U+FFFE.
    raw = raw.replace("\ufffe", "-").replace("\r\n", "\n").replace("\r", "\n")
    text = _LINE_HYPHEN.sub(r"\1", raw)
    lines = (" ".join(line.split()) for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


def extract_pages(path: Path) -> list[str]:
    """Text of each page, in order (index 0 is page 1). Image-only pages give ''."""
    try:
        pdf = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as exc:
        raise PdfError(f"Could not read PDF: {exc}") from exc
    try:
        return [clean_page(page.get_textpage().get_text_range()) for page in pdf]
    finally:
        pdf.close()


def extract_page(path: Path, page: int) -> tuple[str, int]:
    """Text of one page (1-based) and the page count; IndexError if out of range."""
    try:
        pdf = pdfium.PdfDocument(path)
    except pdfium.PdfiumError as exc:
        raise PdfError(f"Could not read PDF: {exc}") from exc
    try:
        if not 1 <= page <= len(pdf):
            raise IndexError(page)
        return clean_page(pdf[page - 1].get_textpage().get_text_range()), len(pdf)
    finally:
        pdf.close()


def page_count(path: Path) -> int:
    pdf = pdfium.PdfDocument(str(path))
    try:
        return len(pdf)
    finally:
        pdf.close()


def _flatten(text: str) -> str:
    return " ".join(text.split())


def chunk_fixed(text: str, size: int, overlap: int) -> list[str]:
    """Character windows of at most `size`, cut at spaces, each starting `overlap` chars back."""
    text = _flatten(text)
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = text.rfind(" ", start + 1, end + 1)
            if cut > start:
                end = cut
        chunks.append(text[start:end].strip())
        if end >= len(text):
            break
        back = text.find(" ", end - overlap, end) if overlap else -1
        start = back + 1 if back > start else end
    return [c for c in chunks if c]


# Coarsest first: paragraphs, lines, sentences, then words.
_RECURSIVE_SEPARATORS = [r"\n\s*\n", r"\n", r"(?<=[.!?;:])\s+", r"\s+"]


def chunk_recursive(
    text: str, size: int, overlap: int, separators: list[str] = _RECURSIVE_SEPARATORS
) -> list[str]:
    """Split at the coarsest boundary that keeps pieces under `size`, then pack pieces together."""
    if len(_flatten(text)) <= size:
        return [_flatten(text)] if text.strip() else []
    sep = next((s for s in separators if re.search(s, text.strip())), None)
    if sep is None:  # one long run with no boundary at all
        return chunk_fixed(text, size, overlap)
    finer = separators[separators.index(sep) + 1 :]
    pieces: list[str] = []
    for part in re.split(sep, text.strip()):
        if len(_flatten(part)) > size:
            pieces.extend(chunk_recursive(part, size, overlap, finer))
        elif part.strip():
            pieces.append(_flatten(part))
    chunks: list[str] = []
    current: list[str] = []
    for piece in pieces:
        if current and len(" ".join([*current, piece])) > size:
            chunks.append(" ".join(current))
            kept: list[str] = []  # trailing pieces carried over as overlap
            while current and len(" ".join([current[-1], *kept])) <= overlap:
                kept.insert(0, current.pop())
            current = kept if len(" ".join([*kept, piece])) <= size else []
        current.append(piece)
    if current:
        chunks.append(" ".join(current))
    return chunks


def split_sentences(text: str) -> list[str]:
    pieces = [p.strip() for p in _SENTENCE_END.split(_flatten(text)) if p.strip()]
    sentences: list[str] = []
    for piece in pieces:
        # "4." or "(a)" on its own is list numbering, not a sentence.
        if sentences and len(sentences[-1]) <= 4:
            sentences[-1] = f"{sentences[-1]} {piece}"
        else:
            sentences.append(piece)
    return sentences


def neighbour_distances(embeddings: list[list[float]]) -> list[float]:
    """Cosine distance between each sentence and the next."""
    if len(embeddings) < 2:
        return []
    vectors = np.asarray(embeddings, dtype=np.float32)
    vectors /= np.linalg.norm(vectors, axis=1, keepdims=True) + 1e-12
    return (1.0 - np.sum(vectors[:-1] * vectors[1:], axis=1)).tolist()


def chunk_semantic(
    sentences: list[str], distances: list[float], threshold: float, min_chars: int, max_chars: int
) -> list[str]:
    """Split where the meaning shifts (distance >= threshold), then fix up chunk sizes."""
    if not sentences:
        return []
    groups = [sentences[0]]
    for sentence, distance in zip(sentences[1:], distances, strict=True):
        if distance >= threshold:
            groups.append(sentence)
        else:
            groups[-1] = f"{groups[-1]} {sentence}"

    merged: list[str] = []
    for group in groups:
        if merged and len(merged[-1]) < min_chars and len(merged[-1]) + len(group) < max_chars:
            merged[-1] = f"{merged[-1]} {group}"
        else:
            merged.append(group)
    if (
        len(merged) > 1
        and len(merged[-1]) < min_chars
        and len(merged[-2]) + len(merged[-1]) < max_chars
    ):
        last = merged.pop()
        merged[-1] = f"{merged[-1]} {last}"

    chunks: list[str] = []
    for text in merged:
        chunks.extend([text] if len(text) <= max_chars else chunk_fixed(text, max_chars, 0))
    return chunks


def make_chunks(
    document_id: str,
    pages: list[str],
    cfg: ChunkingSettings,
    embed_sentences: EmbedFn | None = None,
) -> list[ChunkRecord]:
    if cfg.strategy == "fixed":
        per_page = [chunk_fixed(text, cfg.size, cfg.overlap) for text in pages]
    elif cfg.strategy == "recursive":
        per_page = [chunk_recursive(text, cfg.size, cfg.overlap) for text in pages]
    else:
        if embed_sentences is None:
            raise ValueError("semantic chunking needs a sentence embedding function")
        per_page = _semantic_pages(pages, cfg, embed_sentences)
    return [
        ChunkRecord(f"{document_id}:{page}:{idx}", document_id, page, idx, text)
        for page, chunks in enumerate(per_page, start=1)
        for idx, text in enumerate(chunks)
    ]


def _semantic_pages(pages: list[str], cfg: ChunkingSettings, embed: EmbedFn) -> list[list[str]]:
    sentences = [split_sentences(text) for text in pages]
    flat = [s for page in sentences for s in page]
    vectors = embed(flat) if flat else []
    distances: list[list[float]] = []
    offset = 0
    for page in sentences:
        distances.append(neighbour_distances(vectors[offset : offset + len(page)]))
        offset += len(page)
    every = [d for page in distances for d in page]
    # One threshold per document: a page with two sentences has no meaningful percentile.
    threshold = float(np.percentile(every, cfg.breakpoint_percentile)) if every else 1.0
    return [
        chunk_semantic(s, d, threshold, cfg.min_chars, cfg.max_chars)
        for s, d in zip(sentences, distances, strict=True)
    ]
