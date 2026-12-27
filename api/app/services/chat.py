"""Turns one user message into a streamed, persisted answer (Server-Sent Events).

Modes: "chat" (no documents in scope), "rag" (answer only from retrieved passages),
"vision" (an attached image goes to the vision model; documents are not searched).
"""

import base64
import logging
import sqlite3
import textwrap
from collections.abc import Callable, Iterator
from typing import Any

from app import repo
from app.rag.llm import OllamaError, chat_options
from app.rag.prompt import (
    NOT_FOUND,
    build_messages,
    build_vision_messages,
    is_refusal,
    parse_citations,
)
from app.rag.retrieve import should_refuse
from app.sse import sse
from app.state import AppState

DEFAULT_TITLE = "New chat"
CUT_OFF = "\n\n*The answer stops here because it reached the length limit. Ask for the rest.*"

log = logging.getLogger(__name__)


def stream_answer(
    state: AppState,
    *,
    session_id: str,
    content: str,
    kind: str,
    model: str | None,
    attachment: str | None = None,
    on_failure: Callable[[], None] = lambda: None,
) -> Iterator[str]:
    """`attachment` is an image path relative to the uploads folder (already saved). `on_failure` is
    called when an error, not the reader, ends it before the first word."""
    settings = state.settings
    if attachment is not None:
        kind, model = "image", settings.ollama.vision_model
    model = model or settings.ollama.chat_model
    conn = state.connect()
    answer: list[str] = []
    saved = failed = False

    def finish(citations: list[dict[str, Any]] | None, refused: bool, mode: str) -> str:
        nonlocal saved
        text = "".join(answer)
        message = repo.add_message(conn, session_id, "assistant", "text", text, citations=citations)
        saved = True
        payload = {"message_id": message["id"], "citations": citations or [], "refused": refused}
        return sse("done", {**payload, "mode": mode})

    try:
        history = repo.list_messages(conn, session_id, limit=settings.chat.memory_messages)
        user_message = repo.add_message(conn, session_id, "user", kind, content, attachment)
        session = repo.get_session(conn, session_id)
        if session and session["title"] == DEFAULT_TITLE:
            repo.rename_session(conn, session_id, textwrap.shorten(content, 60, placeholder="…"))
        yield sse("meta", {"user_message_id": user_message["id"], "model": model})

        # No scope chosen means every document; a chat with no documents at all is a plain chat.
        scope = (
            []
            if attachment
            else repo.get_scope(conn, session_id) or [d["id"] for d in repo.list_documents(conn)]
        )
        passages, filenames = None, {}
        if scope:
            documents = [repo.get_document(conn, d) for d in scope]
            running = bool(state.progress and state.progress.running)
            processing = [d for d in documents if d and d["status"] == "processing"]
            busy = [d["filename"] for d in processing] if running else []
            # "processing" with no run going was left by a stopped server: it needs processing
            new = [d["filename"] for d in documents if d and d["status"] == "added"]
            new += [] if running else [d["filename"] for d in processing]
            if busy or new:
                detail = (
                    f"{', '.join(busy)} is still being indexed. Ask again when it shows Ready."
                    if busy
                    else f"{', '.join(new)} is not processed yet. Click Process documents first."
                )
                failed = True
                yield sse("error", {"detail": detail})
                return
            passages = state.retriever.retrieve(content, scope)
            if should_refuse(passages, settings.retrieval.refusal_threshold):
                answer.append(NOT_FOUND)
                yield sse("token", {"t": NOT_FOUND})
                yield finish([], refused=True, mode="rag")
                return
            passages = state.retriever.with_neighbours(passages)
            filenames = repo.document_names(conn, sorted({p.document_id for p in passages}))

        options = chat_options(settings)
        if attachment is not None:
            image = base64.b64encode((state.uploads_dir / attachment).read_bytes()).decode()
            messages = build_vision_messages(content, history, image)
        else:
            messages = build_messages(content, history, passages, filenames)
        for part in state.ollama.chat_stream(model, messages, options=options):
            if part.content:
                answer.append(part.content)
                yield sse("token", {"t": part.content})
            if (part.stats or {}).get("eval_count", 0) >= options["num_predict"]:
                answer.append(CUT_OFF)
                yield sse("token", {"t": CUT_OFF})

        if passages is None:
            yield finish(None, refused=False, mode="vision" if attachment else "chat")
        else:
            refused = is_refusal("".join(answer))
            citations = [] if refused else parse_citations("".join(answer), passages, filenames)
            yield finish(citations, refused=refused, mode="rag")
    except OllamaError as exc:
        failed = True
        yield sse("error", {"detail": str(exc)})
    except Exception as exc:
        failed = True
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
            if failed and not answer:
                on_failure()
