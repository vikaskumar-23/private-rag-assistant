"""Prompt construction for plain and grounded chat, citation parsing and refusal detection."""

import re
from typing import Any

from app.rag.types import Passage

NOT_FOUND = "I couldn't find this in your documents."

CHAT_SYSTEM = "You are PrivateRAG, a helpful assistant running locally. Answer clearly and briefly."

VISION_SYSTEM = (
    "You are PrivateRAG, running locally. Answer the user's question about the attached image. "
    "Describe only what you can see; say so if the image does not show the answer."
)

DESCRIBE_IMAGE = (
    "Describe this image so it can be found by search. First say what it shows in two or three "
    "sentences. Then copy every piece of visible text exactly, including numbers, labels and "
    "headings. Do not guess at text you cannot read."
)

RAG_SYSTEM = (
    "You are PrivateRAG. Answer the user's question using only the numbered passages from "
    "their documents. Cite every fact with the number of the passage it came from in square "
    "brackets, for example [1] or [2]. Do not use outside knowledge. If the passages do not "
    f"contain the answer, reply with exactly this sentence and nothing else: {NOT_FOUND}"
)

_MARKER = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")


def build_messages(
    question: str,
    history: list[dict[str, Any]],
    passages: list[Passage] | None = None,
    filenames: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    turns = [{"role": m["role"], "content": m["content"]} for m in history]
    if passages is None:
        return [
            {"role": "system", "content": CHAT_SYSTEM},
            *turns,
            {"role": "user", "content": question},
        ]
    names = filenames or {}
    context = "\n\n".join(
        f"[{n}] ({names.get(p.document_id, p.document_id)}, page {p.page})\n{p.text}"
        for n, p in enumerate(passages, start=1)
    )
    prompt = f"Passages:\n\n{context}\n\nQuestion: {question}"
    return [{"role": "system", "content": RAG_SYSTEM}, *turns, {"role": "user", "content": prompt}]


def build_vision_messages(
    question: str, history: list[dict[str, Any]], image_b64: str
) -> list[dict[str, Any]]:
    turns = [{"role": m["role"], "content": m["content"]} for m in history]
    user = {"role": "user", "content": question, "images": [image_b64]}
    return [{"role": "system", "content": VISION_SYSTEM}, *turns, user]


def parse_citations(
    answer: str, passages: list[Passage], filenames: dict[str, str]
) -> list[dict[str, Any]]:
    """Map [n] markers to (document, page) in order of first use; drop numbers with no passage."""
    seen: list[int] = []
    for match in _MARKER.finditer(answer):
        for number in (int(x) for x in match.group(1).split(",")):
            if 1 <= number <= len(passages) and number not in seen:
                seen.append(number)
    return [
        {
            "n": n,
            "document_id": passages[n - 1].document_id,
            "filename": filenames.get(passages[n - 1].document_id, passages[n - 1].document_id),
            "page": passages[n - 1].page,
            "chunk_id": passages[n - 1].chunk_id,
            "text": passages[n - 1].text,
        }
        for n in seen
    ]


def _normalise(text: str) -> str:
    return " ".join(re.sub(r"[^a-z ]", "", text.lower()).split())


def is_refusal(answer: str) -> bool:
    """The fixed sentence at the start, or anywhere in an answer that cites nothing."""
    text, sentence = _normalise(answer), _normalise(NOT_FOUND)
    return text.startswith(sentence) or (sentence in text and not _MARKER.search(answer))
