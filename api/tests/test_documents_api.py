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


def _ready_doc(client: TestClient, tmp_path: Path, pages=POLICY, name="policy.pdf") -> dict:
    response = _upload(client, make_pdf(tmp_path / name, pages))
    assert response.status_code == 201
    (doc,) = response.json()
    return next(d for d in client.get("/api/documents").json() if d["id"] == doc["id"])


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
    (doc,) = client.get("/api/documents").json()
    assert doc["status"] == "failed"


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
