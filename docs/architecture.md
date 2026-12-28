# Architecture

PrivateRAG is three processes on one machine: a React app in the browser, a FastAPI service,
and Ollama. The API talks to nothing except Ollama on `localhost` (model weights for the
reranker and Whisper are downloaded once on first use and then read from disk). The hosted demo runs
the same backend on rented servers, with accounts; see [the hosted demo](development.md#the-hosted-demo).

```mermaid
flowchart LR
  subgraph Browser["React app (web/)"]
    Chat["Chat"]
    Docs["Documents panel"]
    Res["Experiments page"]
  end
  subgraph API["FastAPI (api/app)"]
    RChat["POST /api/chat (SSE)"]
    RDocs["/api/documents, /api/documents/process"]
    RAsr["POST /api/transcribe"]
    RRes["GET /api/results"]
    ING["services/ingest: read or describe, chunk, embed"]
    RET["rag/retrieve: BM25 + vector, RRF, rerank"]
    GEN["rag/prompt: grounded prompt, citations, refusal"]
    ASR["speech: faster-whisper (CPU)"]
  end
  subgraph Local["Same machine"]
    OLL["Ollama: chat, vision, embeddings"]
    CH[("ChromaDB: chunk vectors")]
    SQL[("SQLite: sessions, messages, documents, chunks")]
    REP[("reports/*.json")]
  end
  Chat --> RChat
  Chat --> RAsr
  Docs --> RDocs
  Res --> RRes
  RDocs --> ING --> OLL
  ING --> CH
  ING --> SQL
  RChat --> RET --> CH
  RET --> SQL
  RET --> GEN --> OLL
  RChat --> SQL
  RAsr --> ASR
  RRes --> REP
```

## Backend modules

| Module | Responsibility |
|---|---|
| `app/main.py` | App factory (`create_app`), CORS, routers |
| `app/config.py` | Loads `config.yaml` into typed settings; a few environment overrides |
| `app/state.py` | Long-lived objects built once: Ollama client, embedder, vector store, retriever, transcriber |
| `app/db.py`, `app/repo.py` | SQLite schema and every SQL statement |
| `app/routers/*` | HTTP only: validation, status codes, streaming responses |
| `app/services/chat.py` | One message in, a streamed and persisted answer out (modes `chat`, `rag`, `vision`) |
| `app/services/ingest.py` | Background processing of added PDFs and images (Process documents) and its progress |
| `app/uploads.py`, `app/security.py`, `app/sse.py` | File type checks, the cross-site header, event formatting |
| `app/auth/*` | Accounts, off by default: password and Google sign-in, sessions, daily limits |
| `app/rag/ingest.py` | PDF text per page, fixed-size and semantic chunking |
| `app/rag/embed.py` | Embeddings through Ollama with an on-disk cache |
| `app/rag/vectors.py` | ChromaDB collection wrapper |
| `app/rag/retrieve.py` | BM25, Reciprocal Rank Fusion, cross-encoder reranking, the text around each match |
| `app/rag/prompt.py` | Grounded prompt, citation parsing, refusal detection |
| `app/rag/llm.py` | Minimal Ollama HTTP client (streaming chat, embeddings, model list) |
| `app/speech.py` | faster-whisper transcription |
| `hosted/*` | The hosted demo on Modal: web function, GPU worker, saved copies, GPU time limit |
| `evals/*` | Retrieval comparison, answer evaluation with a local judge, model benchmark, CI gate |

## Answering a question

```mermaid
sequenceDiagram
  participant W as React app
  participant A as FastAPI
  participant R as Retriever
  participant O as Ollama
  W->>A: POST /api/chat (multipart: session, text, optional image)
  A->>A: save the user message
  A-->>W: event: meta
  alt image attached
    A->>O: vision model (image + question)
  else the chat has documents
    A->>R: question + scope (all documents unless the chat has a scope)
    R->>O: embed the question
    R->>R: vector top 20 + BM25 top 20, fuse with RRF, rerank, keep top 5, add the chunks around them
    alt no passage found
      A-->>W: "I couldn't find this in your documents." (model not called)
    else
      A->>O: grounded prompt + last messages
    end
  else no documents
    A->>O: plain chat prompt + last messages
  end
  O-->>A: tokens
  A-->>W: event: token (repeated)
  A->>A: map [n] markers to (document, page), save the answer
  A-->>W: event: done {citations, refused, mode}
```

The model decides whether the passages answer the question: the prompt tells it to reply with the
fixed sentence when they do not. A limit on the rerank score before the model is possible
(`refusal_threshold`) but off, because it refused too many everyday questions. The chat service detects that sentence and drops any
citations from a refusal.

## Data

SQLite holds sessions, messages, documents, chunk text and each chat's document scope
(`ON DELETE CASCADE`, with `PRAGMA foreign_keys = ON` on every connection). ChromaDB holds one
vector per chunk under the same id, with `document_id` and `page` metadata so scope filtering
happens inside the vector search. Deleting a document deletes its rows (cascade), its vectors,
its file, and rebuilds the in-memory BM25 index. Uploaded files live in `data/uploads/`;
messages store only an image's path, never its bytes.

Chunks never cross a page boundary, so every citation points at exactly one page. The source
drawer re-extracts the page from the stored PDF and highlights the cited chunk inside it.

## Streaming

`POST /api/chat` returns Server-Sent Events from a synchronous generator (Starlette runs it in
a thread). The browser cannot use `EventSource` for a POST, so `web/src/api/sse.ts` parses the
stream from `fetch`'s body. If the model fails or the client disconnects mid-answer, the
partial answer is still saved.

## Frontend

`web/` is a Vite + React + TypeScript (strict) app styled with Tailwind. All backend access
goes through the `ApiClient` interface in `web/src/api/`: `http.ts` implements it over HTTP
(`VITE_API_BASE_URL`), and `showcase.ts` implements it from recorded answers for the public
showcase build (`VITE_SHOWCASE=1`), where the Experiments page reads the committed reports bundled
at build time. The hosted demo (`VITE_HOSTED=1`) uses `http.ts` with an account session and plays no
recordings.
