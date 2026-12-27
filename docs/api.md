# HTTP API

FastAPI serves interactive documentation at `http://localhost:8101/docs` (OpenAPI schema at
`/openapi.json`). Summary:

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | `{status, ollama}`: liveness and whether Ollama is reachable |
| GET | `/api/models` | Chat models installed in Ollama (`name`, `parameter_size`, `quantization`, `vision`, `default`) |
| GET / POST | `/api/sessions` | List / create chats |
| DELETE | `/api/sessions/{id}` | Delete a chat and its messages |
| GET | `/api/sessions/{id}/messages` | Message history with citations |
| GET / PUT | `/api/sessions/{id}/scope` | Documents the chat may answer from (`{document_ids}`); empty means all. The web app does not set it |
| POST | `/api/chat` | Send a message; the answer streams as Server-Sent Events |
| POST | `/api/sessions/{id}/stop` | End the answer being written in this chat; replies (204) once the part written so far is stored |
| POST | `/api/transcribe` | Audio file in, `{text, language, duration_s}` out |
| GET / POST | `/api/documents` | List / add PDFs and images (PNG, JPEG, WebP; multipart field `files`, repeatable) |
| POST / GET | `/api/documents/process` | Process every added or failed document / progress of the run |
| DELETE | `/api/documents/{id}` | Delete a document, its chunks, vectors and file |
| GET | `/api/documents/{id}/pages/{n}` | Text of page `n` for the source drawer |
| GET | `/api/documents/{id}/file` | The original file, to show a cited image |
| GET | `/api/attachments/{name}` | An image attached to a message |
| GET | `/api/results` | The evaluation reports (`retrieval`, `threshold`, `answers`, `benchmark`, `latency`, `burst`, `extra_comparisons`, `images`, `extra_reworded`, `hr_choose`, `hr_report`, `neighbours`); `null` for one not generated yet |

## `POST /api/chat`

Multipart form fields: `session_id`, `content` (1 to 8000 characters), `kind` (`text` or
`voice`), optional `model`, optional `image` (PNG, JPEG or WebP up to 10 MB).

The response is `text/event-stream`:

```text
event: meta
data: {"user_message_id": 12, "model": "qwen3.5:4b-q4_K_M"}

event: token
data: {"t": "The minimum length is 15 characters "}

event: done
data: {"message_id": 13, "citations": [{"n": 1, "document_id": "…", "filename": "nist-sp-800-63b-4.pdf", "page": 25, "chunk_id": "…", "text": "…"}], "refused": false, "mode": "rag"}
```

`mode` is `chat` (no documents at all), `rag` (answered from documents) or `vision` (image
attached). On failure, for example when Ollama is not running, the stream ends with
`event: error` and `data: {"detail": "…"}`; the user's message is kept. An answer that was stopped ends
without `done`, and what was written so far is kept.

## Hosted copy only

On your own computer (`accounts.enabled` off) these routes do not exist.

| Method | Path | Purpose |
|---|---|---|
| POST | `/api/auth/signup`, `/api/auth/login` | `{email, password}` in, a session out |
| GET | `/api/auth/config` | `{google_client_id}`; empty means Google sign-in is off |
| POST | `/api/auth/google` | `{credential}`, the ID token of Google's button, in; a session out. The first time it creates the account |
| POST | `/api/auth/refresh`, `/api/auth/logout` | New access token from the cookie / end every session |
| GET | `/api/auth/me` | `{email, has_password}` |
| POST / GET | `/api/worker/start`, `/api/worker/status` | Start the GPU worker / its `state` (`asleep`, `starting`, `ready`, `limit`). At the daily limit, start also sends a `detail` text. Start takes the same headers as a question (`Authorization` or `X-Visitor`) and answers 429 if the caller has no question or GPU time left today, 401 for a token that has ended |
| DELETE | `/api/auth/account` | `{password}`, or `{credential}`: a Google token at most 5 minutes old for the account's own Google id |

A session is `{access_token, email, has_password}` plus an httpOnly refresh cookie.

`POST /api/auth/google` answers 401 for a token that is not valid for this app, 403 if Google has not
verified the email, 503 if Google's certificates cannot be fetched, and 409 with
`detail: {code, message}` in two cases: `link_required` (a password account has this email: send the
token again with `link_password`) and `email_taken` (the email belongs to another Google account).
`link_required` also has `can_replace`: if it is true (Google runs the mailbox: Gmail or Workspace),
`replace_password: true` removes that password and ends its sessions instead.
Ten failed attempts from one address in 15 minutes, of any kind, give 429. New accounts are limited to
3 a day for each address (10 on the hosted copy), whichever way they are made. The day starts at 00:00 UTC. The other daily limits are in
[development.md](development.md); reaching one gives 429 with the reason in `detail`.

## Cross-site protection

On your own computer the API has no login, because it only listens there. To stop other websites open in
the same browser from posting to it, every `POST`, `PUT` and `DELETE` must carry the header
`X-PrivateRAG: 1` (requests without it get 403). A custom header makes the browser send a CORS
preflight, and CORS only allows the origins in `cors_origins`.

## Errors

Validation failures return 422, unknown ids 404, oversized uploads 413 and wrong file types
400, each with a `{"detail": "…"}` body that the web app shows as is.
