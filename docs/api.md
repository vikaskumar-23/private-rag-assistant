# HTTP API

FastAPI serves interactive documentation at `http://localhost:8101/docs` (OpenAPI schema at
`/openapi.json`). Summary:

| Method | Path | Purpose |
|---|---|---|
| GET | `/health` | `{status, ollama}`: liveness and whether Ollama is reachable |
| GET | `/api/models` | Installed chat models (`name`, `parameter_size`, `quantization`, `vision`, `default`) |
| GET / POST | `/api/sessions` | List / create chats |
| DELETE | `/api/sessions/{id}` | Delete a chat and its messages |
| GET | `/api/sessions/{id}/messages` | Message history with citations |
| GET / PUT | `/api/sessions/{id}/scope` | Documents the chat may answer from (`{document_ids}`) |
| POST | `/api/chat` | Send a message; the answer streams as Server-Sent Events |
| POST | `/api/transcribe` | Audio file in, `{text, language, duration_s}` out |
| GET / POST | `/api/documents` | List / upload PDFs (multipart field `files`, repeatable) |
| DELETE | `/api/documents/{id}` | Delete a document, its chunks, vectors and file |
| GET | `/api/documents/{id}/pages/{n}` | Text of page `n` for the source drawer |
| GET | `/api/attachments/{name}` | An image attached to a message |
| GET | `/api/results` | The evaluation reports (`retrieval`, `threshold`, `answers`, `benchmark`) |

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

`mode` is `chat` (no documents in scope), `rag` (answered from documents) or `vision` (image
attached). On failure, for example when Ollama is not running, the stream ends with
`event: error` and `data: {"detail": "…"}`; the user's message is kept.

## Cross-site protection

The API has no login because it only listens on this machine. To stop other websites open in
the same browser from posting to it, every `POST`, `PUT` and `DELETE` must carry the header
`X-PrivateRAG: 1` (requests without it get 403). A custom header makes the browser send a CORS
preflight, and CORS only allows the origins in `cors_origins`.

## Errors

Validation failures return 422, unknown ids 404, oversized uploads 413 and wrong file types
400, each with a `{"detail": "…"}` body that the web app shows as is.
