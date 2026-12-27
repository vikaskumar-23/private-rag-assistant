"""Checks the deployed copy end to end: two accounts cannot reach each other's files.

    uv run python -m hosted.live_check https://<site>    (through the Vercel rewrite)

Creates two throwaway accounts, uploads a one-page PDF to the first, and checks that the second
cannot list, open, download, delete or retrieve it; then deletes both accounts. Exits non-zero
on the first failure. Asks only about the uploaded file, so it uses few questions.
"""

import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx

SECRET_FACT = "The emergency door code for lab 7 is 4719."
PASSWORD = "check password 123"


def main(base: str) -> None:
    from tests.pdfs import make_pdf  # the same helper the unit tests use

    tmp = Path(tempfile.mkdtemp())
    pdf_bytes = make_pdf(tmp / "secret.pdf", [SECRET_FACT]).read_bytes()
    common = {"X-PrivateRAG": "1"}
    checks: list[str] = []

    def account(name: str) -> tuple[httpx.Client, dict]:
        client = httpx.Client(base_url=base, timeout=150, headers=common)
        email = f"{name}-{uuid.uuid4().hex[:8]}@example.com"
        r = client.post("/api/auth/signup", json={"email": email, "password": PASSWORD})
        assert r.status_code == 201, r.text
        return client, {"Authorization": f"Bearer {r.json()['access_token']}"}

    def check(label: str, ok: bool) -> None:
        checks.append(f"{'ok  ' if ok else 'FAIL'} {label}")
        print(checks[-1], flush=True)
        if not ok:
            raise SystemExit(1)

    a, ha = account("ann")
    b, hb = account("bob")
    try:
        run(a, ha, b, hb, pdf_bytes, base, common, check)
    finally:
        for client, headers in ((a, ha), (b, hb)):  # never leave test accounts behind
            client.request(
                "DELETE", "/api/auth/account", headers=headers, json={"password": PASSWORD}
            )
    print(f"{len(checks)} checks passed")


def run(a, ha, b, hb, pdf_bytes, base, common, check) -> None:
    r = a.post(
        "/api/documents",
        headers=ha,
        files=[("files", ("secret.pdf", pdf_bytes, "application/pdf"))],
    )
    check("A can upload", r.status_code == 201)
    doc = r.json()[0]["id"]
    a.post("/api/documents/process", headers=ha)
    for _ in range(240):  # processing waits for the GPU worker to boot after a quiet spell
        if a.get("/api/documents/process", headers=ha).json()["running"] is False:
            break
        time.sleep(2)
    check(
        "A's document is ready", a.get("/api/documents", headers=ha).json()[0]["status"] == "ready"
    )
    check("B's list is empty", b.get("/api/documents", headers=hb).json() == [])
    check(
        "B cannot open A's page",
        b.get(f"/api/documents/{doc}/pages/1", headers=hb).status_code == 404,
    )
    check(
        "B cannot download A's file",
        b.get(f"/api/documents/{doc}/file", headers=hb).status_code == 404,
    )
    check(
        "B cannot delete A's file", b.delete(f"/api/documents/{doc}", headers=hb).status_code == 404
    )
    v = {"X-Visitor": str(uuid.uuid4())}
    check(
        "signed out cannot upload",
        httpx.post(
            f"{base}/api/documents",
            headers={**common, **v},
            files=[("files", ("x.pdf", pdf_bytes, "application/pdf"))],
            timeout=60,
        ).status_code
        == 401,
    )
    b.post("/api/worker/start", headers=hb)
    for _ in range(150):  # wait for the GPU worker without holding a request open
        if b.get("/api/worker/status").json()["state"] == "ready":
            break
        time.sleep(2)
    s = b.post("/api/sessions", headers=hb, json={}).json()["id"]
    answer = b.post(
        "/api/chat",
        headers=hb,
        data={"session_id": s, "content": "What is the emergency door code for lab 7?"},
    )
    check("B's question does not see A's text", "4719" not in answer.text)
    gone = a.request("DELETE", "/api/auth/account", headers=ha, json={"password": PASSWORD})
    check("A's account deleted", gone.status_code == 204)
    check("A's token no longer works", a.get("/api/documents", headers=ha).status_code == 401)


if __name__ == "__main__":
    main(sys.argv[1].rstrip("/"))
