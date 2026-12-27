from pathlib import Path

from fastapi.testclient import TestClient

from tests.pdfs import make_pdf

POLICY = [
    "Leave policy. The notice period for resignation is 30 days for confirmed staff.",
    "Probation rules. During probation the notice period is 15 days.",
]


def _upload(client: TestClient, path: Path, name: str | None = None):
    with path.open("rb") as fh:
        return client.post(
            "/api/documents", files=[("files", (name or path.name, fh, "application/pdf"))]
        )


def _process(client: TestClient) -> dict:
    response = client.post("/api/documents/process")
    assert response.status_code == 202
    return client.get("/api/documents/process").json()


def _ready_doc(client: TestClient, tmp_path: Path, pages=POLICY, name="policy.pdf") -> dict:
    response = _upload(client, make_pdf(tmp_path / name, pages))
    assert response.status_code == 201
    (doc,) = response.json()
    _process(client)
    return next(d for d in client.get("/api/documents").json() if d["id"] == doc["id"])


def test_upload_only_stores_the_file_until_processing(client: TestClient, tmp_path: Path) -> None:
    (doc,) = _upload(client, make_pdf(tmp_path / "policy.pdf", POLICY)).json()
    assert (doc["status"], doc["chunks"], doc["kind"]) == ("added", 0, "pdf")
    assert client.state.store.count() == 0


def test_processing_reports_its_steps_and_is_safe_to_repeat(client: TestClient, tmp_path: Path):
    _upload(client, make_pdf(tmp_path / "policy.pdf", POLICY))
    progress = _process(client)
    assert progress["running"] is False
    assert (progress["done"], progress["total"]) == (1, 1)
    assert (progress["pages"], progress["chunks"]) == (2, 2)
    assert progress["step"] == "ready"
    _process(client)  # nothing left to do: no duplicate chunks
    (doc,) = client.get("/api/documents").json()
    assert (doc["status"], doc["chunks"]) == ("ready", 2)
    assert client.state.store.count() == 2


def test_upload_indexes_pdf_page_by_page(client: TestClient, tmp_path: Path) -> None:
    doc = _ready_doc(client, tmp_path)
    assert doc["filename"] == "policy.pdf"
    assert doc["status"] == "ready"
    assert doc["pages"] == 2
    assert doc["chunks"] == 2
    assert client.state.store.count() == 2


def test_non_pdf_upload_is_rejected(client: TestClient, tmp_path: Path) -> None:
    fake = tmp_path / "notes.pdf"
    fake.write_text("just some text", encoding="utf-8")
    response = _upload(client, fake)
    assert response.status_code == 400
    assert client.get("/api/documents").json() == []


def test_corrupt_pdf_is_marked_failed(client: TestClient, tmp_path: Path) -> None:
    bad = tmp_path / "broken.pdf"
    bad.write_bytes(b"%PDF-1.7\n" + b"\x00garbage" * 50)
    _upload(client, bad)
    _process(client)
    (doc,) = client.get("/api/documents").json()
    assert doc["status"] == "failed"
    assert "Could not read PDF" in client.get("/api/documents/process").json()["error"]


def test_scanned_pdf_without_text_is_ready_with_no_chunks(client: TestClient, tmp_path: Path):
    doc = _ready_doc(client, tmp_path, pages=["", ""], name="scan.pdf")
    assert (doc["status"], doc["pages"], doc["chunks"]) == ("ready", 2, 0)


def test_oversized_upload_is_rejected(client: TestClient, tmp_path: Path) -> None:
    client.state.settings.limits.max_upload_mb = 0
    response = _upload(client, make_pdf(tmp_path / "big.pdf", POLICY))
    assert response.status_code == 413
    assert client.get("/api/documents").json() == []


def test_page_text_for_source_drawer(client: TestClient, tmp_path: Path) -> None:
    doc = _ready_doc(client, tmp_path)
    page = client.get(f"/api/documents/{doc['id']}/pages/2").json()
    assert page["page"] == 2 and page["pages"] == 2 and page["filename"] == "policy.pdf"
    assert "15 days" in page["text"]
    assert client.get(f"/api/documents/{doc['id']}/pages/3").status_code == 404
    assert client.get("/api/documents/missing/pages/1").status_code == 404


def test_delete_removes_chunks_vectors_file_and_scope(client: TestClient, tmp_path: Path):
    doc = _ready_doc(client, tmp_path)
    session_id = client.post("/api/sessions", json={}).json()["id"]
    client.put(f"/api/sessions/{session_id}/scope", json={"document_ids": [doc["id"]]})

    assert client.delete(f"/api/documents/{doc['id']}").status_code == 204

    state = client.state
    assert state.store.count() == 0
    assert not list((state.settings.data_dir / "uploads").glob("*.pdf"))
    assert client.get(f"/api/sessions/{session_id}/scope").json() == {"document_ids": []}
    assert state.retriever.retrieve("notice period", document_ids=None) == []
    assert client.delete(f"/api/documents/{doc['id']}").status_code == 404


def test_scope_rejects_unknown_documents(client: TestClient) -> None:
    session_id = client.post("/api/sessions", json={}).json()["id"]
    response = client.put(f"/api/sessions/{session_id}/scope", json={"document_ids": ["nope"]})
    assert response.status_code == 422


PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_images_become_searchable_documents(client: TestClient, fake_ollama) -> None:
    fake_ollama.reply = "A bar chart of hit rate at 5. Visible text: Fixed + hybrid + rerank 0.952"
    response = client.post("/api/documents", files=[("files", ("chart.png", PNG, "image/png"))])
    assert response.status_code == 201
    (doc,) = response.json()
    assert (doc["kind"], doc["status"]) == ("image", "added")

    _process(client)

    (doc,) = client.get("/api/documents").json()
    assert (doc["status"], doc["pages"], doc["chunks"]) == ("ready", 1, 1)
    vision_call = fake_ollama.chat_calls[-1]
    assert vision_call["model"] == client.state.settings.ollama.vision_model
    assert vision_call["messages"][-1]["images"]
    options = vision_call["options"]  # as in a chat, but long enough for a full page of text
    assert options["num_ctx"] == client.state.settings.chat.num_ctx
    assert options["num_predict"] == 4096
    page = client.get(f"/api/documents/{doc['id']}/pages/1").json()
    assert page["kind"] == "image" and "0.952" in page["text"]
    image = client.get(f"/api/documents/{doc['id']}/file")
    assert image.status_code == 200 and image.headers["content-type"] == "image/png"
    passages = client.state.retriever.retrieve("hit rate chart", document_ids=None)
    assert passages[0].document_id == doc["id"]


def test_unknown_file_types_are_rejected(client: TestClient) -> None:
    response = client.post("/api/documents", files=[("files", ("x.txt", b"hello", "text/plain"))])
    assert response.status_code == 400


def test_processing_tells_the_state_when_its_index_changed(
    client: TestClient, tmp_path: Path
) -> None:
    calls = []
    client.state.on_change = lambda chroma: calls.append(chroma)
    _upload(client, make_pdf(tmp_path / "policy.pdf", POLICY))
    _process(client)
    assert calls == [True]  # the hosted copy saves the new index after processing


def test_a_store_failure_fails_that_document_and_the_run_goes_on(client, tmp_path, monkeypatch):
    first = _upload(client, make_pdf(tmp_path / "a.pdf", POLICY)).json()[0]["id"]
    _upload(client, make_pdf(tmp_path / "b.pdf", POLICY))
    real = client.state.store.delete_document

    def broken(document_id: str) -> None:  # the clean-up itself fails for the first document
        if document_id == first:
            raise RuntimeError("vector store unavailable")
        real(document_id)

    monkeypatch.setattr(client.state.store, "delete_document", broken)
    progress = _process(client)
    assert (progress["running"], progress["done"], progress["failed"]) == (False, 2, 1)
    status = {d["filename"]: d["status"] for d in client.get("/api/documents").json()}
    assert status == {"a.pdf": "failed", "b.pdf": "ready"}


def test_documents_left_processing_by_a_stopped_process_are_processed_again(client, tmp_path):
    (doc,) = _upload(client, make_pdf(tmp_path / "a.pdf", POLICY)).json()
    with client.state.connect() as conn:  # a run that died with the process
        conn.execute("UPDATE documents SET status = 'processing' WHERE id = ?", (doc["id"],))
    _process(client)
    (doc,) = client.get("/api/documents").json()
    assert doc["status"] == "ready"


def test_a_document_still_being_processed_is_not_claimed_again(client, tmp_path):
    from app.services import ingest

    (doc,) = _upload(client, make_pdf(tmp_path / "a.pdf", POLICY)).json()
    with client.state.connect() as conn:
        conn.execute("UPDATE documents SET status = 'processing' WHERE id = ?", (doc["id"],))
    key = (str(client.state.db_path), doc["id"])
    ingest.RUNNING.add(key)  # another state object of the same account is processing it now
    try:
        assert ingest.start_processing(client.state) == []
    finally:
        ingest.RUNNING.discard(key)
