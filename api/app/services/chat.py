"""Turns one user message into a streamed, persisted answer (Server-Sent Events).

Step 03: plain chat with the local model. Documents, citations and refusals come later.
"""

import logging
import sqlite3
import textwrap
from collections.abc import Iterator

from app import repo
from app.rag.llm import OllamaError
from app.rag.prompt import build_messages
from app.sse import sse
from app.state import AppState

DEFAULT_TITLE = "New chat"

log = logging.getLogger(__name__)


def stream_answer(
    state: AppState, *, session_id: str, content: str, kind: str, model: str | None
) -> Iterator[str]:
    settings = state.settings
    model = model or settings.ollama.chat_model
    conn = state.connect()
    answer: list[str] = []
    saved = False

    def finish() -> str:
        nonlocal saved
        message = repo.add_message(conn, session_id, "assistant", "text", "".join(answer))
        saved = True
        payload = {"message_id": message["id"], "citations": [], "refused": False}
        return sse("done", {**payload, "mode": "chat"})

    try:
        history = repo.list_messages(conn, session_id, limit=settings.chat.memory_messages)
        user_message = repo.add_message(conn, session_id, "user", kind, content)
        session = repo.get_session(conn, session_id)
        if session and session["title"] == DEFAULT_TITLE:
            repo.rename_session(conn, session_id, textwrap.shorten(content, 60, placeholder="…"))
        yield sse("meta", {"user_message_id": user_message["id"], "model": model})

        options = {
            "temperature": settings.chat.temperature,
            "num_ctx": settings.chat.num_ctx,
            "num_predict": settings.chat.max_tokens,
            "seed": settings.chat.seed,
        }
        if settings.ollama.num_gpu is not None:
            options["num_gpu"] = settings.ollama.num_gpu
        messages = build_messages(content, history)
        for part in state.ollama.chat_stream(model, messages, options=options):
            if part.content:
                answer.append(part.content)
                yield sse("token", {"t": part.content})
        yield finish()
    except OllamaError as exc:
        yield sse("error", {"detail": str(exc)})
    except Exception as exc:
        log.exception("Answering failed in session %s", session_id)
        yield sse("error", {"detail": f"Something went wrong while answering: {exc}"})
    finally:
        # Keep whatever was generated if the model failed or the client went away mid-stream.
        try:
            if not saved and answer:
                repo.add_message(conn, session_id, "assistant", "text", "".join(answer))
        except sqlite3.Error:
            log.exception("Could not save the partial answer in session %s", session_id)
        finally:
            conn.close()
