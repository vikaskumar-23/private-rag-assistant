"""Guide-only test file: the health check and the cross-site guard from step 01."""

from fastapi.testclient import TestClient


def test_health_answers_ok(client: TestClient) -> None:
    assert client.get("/health").json()["status"] == "ok"


def test_a_state_changing_request_without_the_app_header_is_refused(client: TestClient) -> None:
    response = client.post("/health", headers={"X-PrivateRAG": ""})
    assert response.status_code == 403
    assert response.json() == {"detail": "Missing X-PrivateRAG header"}


def test_the_web_app_origin_may_call_the_api(client: TestClient) -> None:
    response = client.options(
        "/health",
        headers={"Origin": "http://localhost:5181", "Access-Control-Request-Method": "POST"},
    )
    assert response.headers["access-control-allow-origin"] == "http://localhost:5181"
