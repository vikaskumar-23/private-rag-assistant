import base64

from fastapi.testclient import TestClient

from tests.sse import parse_sse

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def _session(client: TestClient) -> str:
    return client.post("/api/sessions", json={}).json()["id"]


def _ask_with_image(client: TestClient, session_id: str, data: bytes, name="photo.png"):
    return client.post(
        "/api/chat",
        data={"session_id": session_id, "content": "What does this chart show?"},
        files={"image": (name, data, "image/png")},
    )


def test_image_question_goes_to_vision_model(client: TestClient, fake_ollama) -> None:
    session_id = _session(client)

    response = _ask_with_image(client, session_id, PNG)

    events = parse_sse(response.text)
    assert events[-1][1]["mode"] == "vision"
    call = fake_ollama.chat_calls[-1]
    assert call["model"] == client.state.settings.ollama.vision_model
    assert call["messages"][-1]["images"] == [base64.b64encode(PNG).decode()]


def test_image_is_stored_as_a_file_path_not_bytes(client: TestClient) -> None:
    session_id = _session(client)
    _ask_with_image(client, session_id, PNG)

    user = client.get(f"/api/sessions/{session_id}/messages").json()[0]

    assert user["kind"] == "image"
    assert user["attachment_path"].startswith("images/") and user["attachment_path"].endswith(
        ".png"
    )
    name = user["attachment_path"].removeprefix("images/")
    served = client.get(f"/api/attachments/{name}")
    assert served.status_code == 200 and served.content == PNG
    assert served.headers["content-type"] == "image/png"


def test_image_question_skips_document_retrieval(client: TestClient, tmp_path) -> None:
    from tests.test_chat_api import _scoped_session

    session_id = _scoped_session(client, tmp_path)
    events = parse_sse(_ask_with_image(client, session_id, PNG).text)
    assert events[-1][1]["mode"] == "vision"


def test_non_image_attachment_is_rejected(client: TestClient) -> None:
    response = _ask_with_image(client, _session(client), b"%PDF-1.7 not an image", "x.png")
    assert response.status_code == 400


def test_oversized_image_is_rejected(client: TestClient) -> None:
    client.state.settings.limits.max_image_mb = 0
    assert _ask_with_image(client, _session(client), PNG).status_code == 413


def test_unknown_attachment_is_404(client: TestClient) -> None:
    assert client.get("/api/attachments/privaterag.sqlite").status_code == 404


def _transcribe(client: TestClient, data: bytes, name="note.webm", content_type="audio/webm"):
    return client.post("/api/transcribe", files={"audio": (name, data, content_type)})


def test_transcribe_returns_text_and_cleans_up(client: TestClient) -> None:
    response = _transcribe(client, b"\x1aE\xdf\xa3fake-webm-audio")
    assert response.status_code == 200
    assert response.json() == {
        "text": "what is the notice period",
        "language": "en",
        "duration_s": 1.5,
    }
    assert not list((client.state.settings.data_dir / "tmp").glob("*"))


def test_transcribe_never_uses_an_unknown_suffix_as_a_file_name(client: TestClient) -> None:
    for name in ("a." + "x" * 300, "a.we\x00bm", "a.exe"):
        assert _transcribe(client, b"\x1aE\xdf\xa3fake", name=name).status_code == 200
    assert list(client.state.tmp_dir.iterdir()) == []


def test_transcribe_rejects_non_audio_and_empty_files(client: TestClient) -> None:
    assert _transcribe(client, b"hello", "notes.txt", "text/plain").status_code == 400
    assert _transcribe(client, b"").status_code == 400


def test_transcribe_rejects_oversized_audio(client: TestClient) -> None:
    client.state.settings.limits.max_audio_mb = 0
    assert _transcribe(client, b"audio-bytes").status_code == 413


def test_undecodable_audio_is_a_400(client: TestClient) -> None:
    from app.speech import TranscriptionError

    def broken(path: str):
        raise TranscriptionError("Could not decode the audio file")

    client.state.transcriber.transcribe = broken
    response = _transcribe(client, b"garbage")
    assert response.status_code == 400
    assert "decode" in response.json()["detail"]
