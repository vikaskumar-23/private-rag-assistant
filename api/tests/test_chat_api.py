from dataclasses import replace
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.rag.prompt import NOT_FOUND
from tests.sse import parse_sse


def _new_session(client: TestClient) -> str:
    response = client.post("/api/sessions", json={})
    assert response.status_code == 201
    return response.json()["id"]


def _chat(client: TestClient, session_id: str, content: str, **extra: str):
    response = client.post(
        "/api/chat", data={"session_id": session_id, "content": content, **extra}
    )
    return response, parse_sse(response.text) if response.status_code == 200 else []


def test_health_reports_ollama_status(client: TestClient, fake_ollama) -> None:
    assert client.get("/health").json() == {"status": "ok", "ollama": True}
    fake_ollama.up = False
    assert client.get("/health").json()["ollama"] is False


def test_models_lists_chat_models_only_and_flags_the_default(client: TestClient) -> None:
    models = client.get("/api/models").json()
    assert [m["name"] for m in models] == ["qwen3.5:4b-q4_K_M", "llama3.2:3b-instruct-q4_K_M"]
    assert [m["default"] for m in models] == [True, False]


def test_sessions_create_list_delete(client: TestClient) -> None:
    session_id = _new_session(client)
    assert [s["id"] for s in client.get("/api/sessions").json()] == [session_id]
    assert client.delete(f"/api/sessions/{session_id}").status_code == 204
    assert client.get("/api/sessions").json() == []
    assert client.delete(f"/api/sessions/{session_id}").status_code == 404


def test_plain_chat_streams_tokens_and_saves_both_messages(client: TestClient) -> None:
    session_id = _new_session(client)

    response, events = _chat(client, session_id, "Say hello")

    assert response.headers["content-type"].startswith("text/event-stream")
    kinds = [e for e, _ in events]
    assert kinds[0] == "meta" and kinds[-1] == "done"
    assert "".join(d["t"] for e, d in events if e == "token") == "Hello there."
    done = events[-1][1]
    assert done["mode"] == "chat" and done["refused"] is False and done["citations"] == []
    history = client.get(f"/api/sessions/{session_id}/messages").json()
    assert [(m["role"], m["content"]) for m in history] == [
        ("user", "Say hello"),
        ("assistant", "Hello there."),
    ]


def test_an_answer_cut_at_the_length_limit_says_so(client: TestClient) -> None:
    client.state.settings.chat.max_tokens = 2  # the fake answer has two words
    session_id = _new_session(client)
    _chat(client, session_id, "Say hello")
    answer = client.get(f"/api/sessions/{session_id}/messages").json()[1]["content"]
    assert answer.startswith("Hello there.") and "length limit" in answer


def test_first_message_becomes_session_title(client: TestClient) -> None:
    session_id = _new_session(client)
    _chat(client, session_id, "What is the notice period for resignation in the policy? " * 3)
    (session,) = client.get("/api/sessions").json()
    assert session["title"].startswith("What is the notice period")
    assert len(session["title"]) <= 60


def test_history_is_sent_to_the_model(client: TestClient, fake_ollama) -> None:
    session_id = _new_session(client)
    _chat(client, session_id, "first")
    _chat(client, session_id, "second")
    messages = fake_ollama.chat_calls[-1]["messages"]
    contents = [m["content"] for m in messages if m["role"] != "system"]
    assert contents == ["first", "Hello there.", "second"]


def test_requested_model_is_used(client: TestClient, fake_ollama) -> None:
    session_id = _new_session(client)
    _chat(client, session_id, "hi", model="llama3.2:3b-instruct-q4_K_M")
    assert fake_ollama.chat_calls[-1]["model"] == "llama3.2:3b-instruct-q4_K_M"


def test_ollama_failure_streams_error_and_keeps_user_message(client: TestClient, fake_ollama):
    fake_ollama.error = "Ollama is not reachable at http://fake-ollama. Is it running?"
    session_id = _new_session(client)

    _, events = _chat(client, session_id, "hello?")

    assert events[-1] == ("error", {"detail": fake_ollama.error})
    history = client.get(f"/api/sessions/{session_id}/messages").json()
    assert [m["role"] for m in history] == ["user"]


def test_partial_answer_is_saved_when_generation_fails(client: TestClient, fake_ollama) -> None:
    fake_ollama.reply = "one two three four"
    fake_ollama.fail_after = 2
    fake_ollama.error = "out of memory"
    session_id = _new_session(client)

    _, events = _chat(client, session_id, "count")

    assert events[-1][0] == "error"
    history = client.get(f"/api/sessions/{session_id}/messages").json()
    assert history[-1]["role"] == "assistant"
    assert history[-1]["content"] == "one two "


def test_unknown_session_is_404(client: TestClient) -> None:
    response, _ = _chat(client, "missing", "hi")
    assert response.status_code == 404


def test_blank_message_is_rejected(client: TestClient) -> None:
    session_id = _new_session(client)
    response, _ = _chat(client, session_id, "   ")
    assert response.status_code == 422


def _scoped_session(client: TestClient, tmp_path) -> str:
    from tests.test_documents_api import _ready_doc

    doc = _ready_doc(client, tmp_path)
    session_id = _new_session(client)
    client.put(f"/api/sessions/{session_id}/scope", json={"document_ids": [doc["id"]]})
    return session_id


def test_scoped_chat_answers_from_passages_with_page_citations(client, fake_ollama, tmp_path):
    fake_ollama.reply = "Confirmed staff give 30 days [1]; probation is 15 days [2]. [9]"
    session_id = _scoped_session(client, tmp_path)

    _, events = _chat(client, session_id, "What is the notice period during probation?")

    done = events[-1][1]
    assert done["mode"] == "rag" and done["refused"] is False
    assert [c["n"] for c in done["citations"]] == [1, 2]
    assert {c["page"] for c in done["citations"]} == {1, 2}
    assert all(c["filename"] == "policy.pdf" for c in done["citations"])
    prompt = fake_ollama.chat_calls[-1]["messages"][-1]["content"]
    assert prompt.startswith("Passages:") and "page 2" in prompt
    saved = client.get(f"/api/sessions/{session_id}/messages").json()[-1]
    assert [c["n"] for c in saved["citations"]] == [1, 2]


def test_the_model_and_the_source_view_get_the_passages_with_their_neighbours(
    client, fake_ollama, tmp_path
):
    session_id = _scoped_session(client, tmp_path)
    client.state.retriever.with_neighbours = lambda found: [
        replace(p, text=f"The lines before. {p.text}") for p in found
    ]
    fake_ollama.reply = "Probation is 15 days [1]."

    _, events = _chat(client, session_id, "What is the notice period during probation?")

    assert "The lines before." in fake_ollama.chat_calls[-1]["messages"][-1]["content"]
    assert events[-1][1]["citations"][0]["text"].startswith("The lines before.")


def test_chat_without_a_scope_searches_every_document(client, fake_ollama, tmp_path):
    from tests.test_documents_api import _ready_doc

    _ready_doc(client, tmp_path)
    session_id = _new_session(client)
    fake_ollama.reply = "Probation is 15 days [1]."

    _, events = _chat(client, session_id, "What is the notice period during probation?")

    done = events[-1][1]
    assert done["mode"] == "rag" and done["citations"][0]["filename"] == "policy.pdf"


def test_a_low_rerank_score_does_not_stop_the_question(client, fake_ollama, tmp_path):
    """Everyday wording often scores near 0 with the right page found: the model must decide."""
    session_id = _scoped_session(client, tmp_path)
    client.state.retriever.reranker = SimpleNamespace(score=lambda q, texts: [0.001] * len(texts))
    fake_ollama.reply = "Probation is 15 days [1]."

    _, events = _chat(client, session_id, "how long till i can quit when im new?")

    assert len(fake_ollama.chat_calls) == 1
    assert events[-1][1]["refused"] is False and events[-1][1]["citations"]


def test_weak_retrieval_refuses_without_calling_the_model(client, fake_ollama, tmp_path):
    session_id = _scoped_session(client, tmp_path)
    client.state.settings.retrieval.refusal_threshold = 100.0

    _, events = _chat(client, session_id, "Who won the football world cup?")

    assert fake_ollama.chat_calls == []
    assert "".join(d["t"] for e, d in events if e == "token") == NOT_FOUND
    assert events[-1][1]["refused"] is True and events[-1][1]["citations"] == []
    assert client.get(f"/api/sessions/{session_id}/messages").json()[-1]["content"] == NOT_FOUND


def test_model_refusal_is_flagged_and_drops_citations(client, fake_ollama, tmp_path):
    fake_ollama.reply = f"{NOT_FOUND} [1]"
    session_id = _scoped_session(client, tmp_path)

    _, events = _chat(client, session_id, "What is the canteen menu?")

    assert events[-1][1]["refused"] is True
    assert events[-1][1]["citations"] == []


def test_num_gpu_setting_is_passed_to_ollama(client: TestClient, fake_ollama) -> None:
    client.state.settings.ollama.num_gpu = 0
    session_id = _new_session(client)
    _chat(client, session_id, "hi")
    assert fake_ollama.chat_calls[-1]["options"]["num_gpu"] == 0


def test_num_gpu_is_omitted_by_default(client: TestClient, fake_ollama) -> None:
    session_id = _new_session(client)
    _chat(client, session_id, "hi")
    assert "num_gpu" not in fake_ollama.chat_calls[-1]["options"]


def test_question_while_a_scoped_document_is_indexing_is_not_refused(client, fake_ollama):
    from app import repo

    with client.state.connect() as conn:
        repo.create_document(conn, "busy", "big.pdf", status="processing")
    client.state.progress.running = True  # a run is going
    session_id = _new_session(client)
    client.put(f"/api/sessions/{session_id}/scope", json={"document_ids": ["busy"]})

    _, events = _chat(client, session_id, "What does big.pdf say?")

    assert events[-1][0] == "error" and "still being indexed" in events[-1][1]["detail"]
    assert fake_ollama.chat_calls == []
    roles = [m["role"] for m in client.get(f"/api/sessions/{session_id}/messages").json()]
    assert roles == ["user"]


def test_question_about_unprocessed_documents_says_to_process_them(client, fake_ollama):
    from app import repo

    with client.state.connect() as conn:
        repo.create_document(conn, "new", "new.pdf")
    session_id = _new_session(client)
    client.put(f"/api/sessions/{session_id}/scope", json={"document_ids": ["new"]})

    _, events = _chat(client, session_id, "What does new.pdf say?")

    assert events[-1][0] == "error" and "Process documents" in events[-1][1]["detail"]
    assert fake_ollama.chat_calls == []


def test_a_document_left_processing_by_a_stopped_run_says_to_process_it(client, fake_ollama):
    from app import repo

    with client.state.connect() as conn:  # "processing", but no run is going: the server stopped
        repo.create_document(conn, "stale", "old.pdf", status="processing")
    session_id = _new_session(client)

    _, events = _chat(client, session_id, "What does old.pdf say?")

    detail = events[-1][1]["detail"]
    assert events[-1][0] == "error" and "Process documents" in detail
    assert "still being indexed" not in detail


def test_unexpected_failure_still_ends_the_stream_with_an_error(client, fake_ollama):
    def explode(*args, **kwargs):
        raise RuntimeError("disk full")

    fake_ollama.chat_stream = explode
    session_id = _new_session(client)

    _, events = _chat(client, session_id, "hi")

    assert events[-1] == ("error", {"detail": "Something went wrong while answering: disk full"})


def test_deleting_a_chat_removes_its_attached_images(client) -> None:
    from tests.test_multimodal_api import PNG, _ask_with_image

    session_id = _new_session(client)
    _ask_with_image(client, session_id, PNG)
    assert list(client.state.images_dir.glob("*.png"))

    client.delete(f"/api/sessions/{session_id}")

    assert not list(client.state.images_dir.glob("*.png"))


def test_state_changing_requests_need_the_app_header(client) -> None:
    response = client.post("/api/sessions", json={}, headers={"X-PrivateRAG": ""})
    assert response.status_code == 403
    assert client.get("/api/sessions", headers={"X-PrivateRAG": ""}).status_code == 200


def test_another_name_for_this_computer_is_refused(client) -> None:
    """A website can point its own name at this computer; it must not read the chats."""
    for host, status in (("evil.example:8101", 400), ("localhost:8101", 200), ("127.0.0.1", 200)):
        assert client.get("/api/sessions", headers={"Host": host}).status_code == status


def test_a_chat_is_deleted_even_if_its_image_cannot_be(client, monkeypatch) -> None:
    chat = client.post("/api/sessions", json={}).json()["id"]
    image = {"image": ("a.png", b"\x89PNG\r\n\x1a\n" + b"\x00" * 64, "image/png")}
    client.post("/api/chat", data={"session_id": chat, "content": "What is it?"}, files=image)

    def in_use(*_args, **_kwargs):
        raise PermissionError("open in another program")

    monkeypatch.setattr("pathlib.Path.unlink", in_use)
    assert client.delete(f"/api/sessions/{chat}").status_code == 204
    assert client.get("/api/sessions").json() == []
