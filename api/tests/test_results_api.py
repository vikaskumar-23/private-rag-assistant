import json

from fastapi.testclient import TestClient


def test_results_serves_available_reports_and_nulls_for_missing(client: TestClient, tmp_path):
    reports = tmp_path / "reports"
    reports.mkdir()
    (reports / "retrieval.json").write_text(json.dumps({"default_setup": 4}), encoding="utf-8")
    client.state.reports_dir = reports

    body = client.get("/api/results").json()

    assert body["retrieval"] == {"default_setup": 4}
    assert body["answers"] is None and body["benchmark"] is None and body["threshold"] is None
    assert body["latency"] is None and body["burst"] is None
