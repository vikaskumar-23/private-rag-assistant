"""Prompt construction. Step 03 has plain chat only; grounded answers come in step 07."""

from typing import Any

CHAT_SYSTEM = "You are PrivateRAG, a helpful assistant running locally. Answer clearly and briefly."


def build_messages(question: str, history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    turns = [{"role": m["role"], "content": m["content"]} for m in history]
    return [
        {"role": "system", "content": CHAT_SYSTEM},
        *turns,
        {"role": "user", "content": question},
    ]
