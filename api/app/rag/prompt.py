"""Prompt construction. Grounded answers and citations come in step 07."""

from typing import Any

CHAT_SYSTEM = "You are PrivateRAG, a helpful assistant running locally. Answer clearly and briefly."

DESCRIBE_IMAGE = (
    "Describe this image so it can be found by search. First say what it shows in two or three "
    "sentences. Then copy every piece of visible text exactly, including numbers, labels and "
    "headings. Do not guess at text you cannot read."
)


def build_messages(question: str, history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    turns = [{"role": m["role"], "content": m["content"]} for m in history]
    return [
        {"role": "system", "content": CHAT_SYSTEM},
        *turns,
        {"role": "user", "content": question},
    ]
