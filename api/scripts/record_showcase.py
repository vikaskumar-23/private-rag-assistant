"""Record real chats from a running local API into the fixtures of the public showcase build.

    cd api && uv run python scripts/record_showcase.py [--sessions ID ...]

Writes web/src/showcase/fixtures.json and copies attached images to web/public/showcase/.
Only what the selected chats need is recorded: their messages, scope, the documents table,
and the text of every cited page.
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "web" / "src" / "showcase" / "fixtures.json"
PUBLIC = ROOT / "web" / "public" / "showcase"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://localhost:8101")
    parser.add_argument("--sessions", nargs="*", help="chat ids to record (default: all)")
    args = parser.parse_args()
    api = httpx.Client(base_url=args.api, timeout=30)

    def get(path: str):
        response = api.get(path)
        response.raise_for_status()
        return response

    wanted = set(args.sessions or [])
    sessions = [s for s in get("/api/sessions").json() if not wanted or s["id"] in wanted]
    fixtures = {
        "recorded_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "models": get("/api/models").json(),
        "sessions": sessions,
        "messages": {},
        "scopes": {},
        "documents": get("/api/documents").json(),
        "pages": {},
        "attachments": {},
    }
    PUBLIC.mkdir(parents=True, exist_ok=True)
    for session in sessions:
        messages = get(f"/api/sessions/{session['id']}/messages").json()
        fixtures["messages"][session["id"]] = messages
        fixtures["scopes"][session["id"]] = get(f"/api/sessions/{session['id']}/scope").json()[
            "document_ids"
        ]
        for message in messages:
            for citation in message["citations"] or []:
                key = f"{citation['document_id']}:{citation['page']}"
                if key not in fixtures["pages"]:
                    path = f"/api/documents/{citation['document_id']}/pages/{citation['page']}"
                    fixtures["pages"][key] = get(path).json()
            if message["attachment_path"]:
                name = message["attachment_path"].split("/")[-1]
                (PUBLIC / name).write_bytes(get(f"/api/attachments/{name}").content)
                fixtures["attachments"][message["attachment_path"]] = f"/showcase/{name}"

    FIXTURES.write_text(json.dumps(fixtures, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"recorded {len(sessions)} chats, {len(fixtures['pages'])} pages -> {FIXTURES}")


if __name__ == "__main__":
    main()
