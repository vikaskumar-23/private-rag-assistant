"""Can a question find the right image? A small check of images as searchable documents.

    uv run python -m evals.run_images --where "college GPU server"

Each test-set page that holds a table question is rendered to a PNG, the local vision model
describes it (what it shows plus its visible text) exactly as the app does on "Process
documents", and the app's search runs over those descriptions only. Reported on its own: it is
not part of the 63-question results. Descriptions are cached, so a stopped run can resume.
"""

import argparse
from typing import Any

import pypdfium2 as pdfium

from app.config import load_settings
from app.rag.embed import Embedder, EmbeddingCache
from app.rag.ingest import make_chunks
from app.rag.llm import model_options
from app.rag.prompt import DESCRIBE_IMAGE
from app.rag.retrieve import Reranker
from app.rag.vectors import VectorStore
from app.services.ingest import DESCRIPTION_TOKENS
from evals.common import (
    CORPUS_DIR,
    append_jsonl,
    load_testset,
    make_retriever,
    ollama_client,
    read_jsonl,
    run_metadata,
    write_report,
)
from evals.metrics import hit_at_k, mrr


def image_questions(testset: list[dict[str, Any]]) -> tuple[list[dict], list[tuple[str, int]]]:
    """The table questions, and the pages (one image each) that answer them."""
    questions = [q for q in testset if q["type"] == "table"]
    pages = sorted({(g["doc"], g["page"]) for q in questions for g in q["gold"]})
    return questions, pages


def rank_of(document_ids: list[str], gold: list[tuple[str, int]]) -> int | None:
    """Position of the first passage from a right image (each image is one document)."""
    wanted = {f"img:{doc}:{page}" for doc, page in gold}
    return next((rank for rank, d in enumerate(document_ids, 1) if d in wanted), None)


def render(doc: str, page: int, out_dir) -> bytes:
    path = out_dir / f"{doc}-{page}.png"
    if not path.exists():
        pdf = pdfium.PdfDocument(str(CORPUS_DIR / doc))
        pdf[page - 1].render(scale=1.5).to_pil().save(path)
        pdf.close()
    return path.read_bytes()


def saved_descriptions(rows: list[dict], made_with: dict) -> dict[tuple[str, int], str]:
    """Only those written by the same model with the same prompt and options."""
    return {
        (r["doc"], r["page"]): r["text"]
        for r in rows
        if all(r.get(key) == value for key, value in made_with.items())
    }


def main() -> None:
    import base64

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--device",
        default="cpu",
        help="where the re-ranker runs; cuda needs a CUDA build of PyTorch (this project pins CPU)",
    )
    parser.add_argument("--where", required=True)
    args = parser.parse_args()
    settings = load_settings()
    questions, pages = image_questions(load_testset())
    work = settings.data_dir / "eval" / "images"
    work.mkdir(parents=True, exist_ok=True)
    cache_path = work.parent / "image_descriptions.jsonl"
    client = ollama_client(settings)
    vision = settings.ollama.vision_model
    options = model_options(settings, DESCRIPTION_TOKENS)
    made_with = {"model": vision, "prompt": DESCRIBE_IMAGE, "options": options}
    described = saved_descriptions(read_jsonl(cache_path), made_with)
    for doc, page in pages:
        if (doc, page) in described:
            continue
        image = base64.b64encode(render(doc, page, work)).decode()
        message = {"role": "user", "content": DESCRIBE_IMAGE, "images": [image]}
        text = client.chat(vision, [message], options=options)
        described[(doc, page)] = text.strip()
        append_jsonl(cache_path, {"doc": doc, "page": page, "text": text.strip(), **made_with})
        print(f"described {doc} page {page}", flush=True)

    embedder = Embedder(
        client,
        settings.ollama.embed_model,
        EmbeddingCache(settings.data_dir / "cache" / "eval_embeddings.sqlite"),
    )
    chunks = [
        c
        for (doc, page), text in described.items()
        for c in make_chunks(f"img:{doc}:{page}", [text], settings.chunking)
    ]
    store = VectorStore(None, "eval-images")
    store.add(chunks, embedder.embed_documents([c.text for c in chunks]))
    retrieval = settings.retrieval.model_copy(update={"top_k": settings.eval.depth})
    retriever = make_retriever(
        store, chunks, embedder, retrieval, Reranker(settings.retrieval.reranker_model, args.device)
    )
    ranks, rows = [], []
    for q in questions:
        passages = retriever.retrieve(q["question"], document_ids=None)
        gold = [(g["doc"], g["page"]) for g in q["gold"]]
        rank = rank_of([p.document_id for p in passages], gold)
        ranks.append(rank)
        rows.append({"id": q["id"], "question": q["question"], "rank": rank})
    write_report(
        "images",
        {
            **run_metadata(),
            "where": args.where,
            "vision_model": vision,
            "images": len(pages),
            "questions": len(questions),
            "hits_at_5": sum(1 for r in ranks if r is not None and r <= 5),
            "hit_at_1": round(hit_at_k(ranks, 1), 4),
            "hit_at_5": round(hit_at_k(ranks, 5), 4),
            "mrr": round(mrr(ranks), 4),
            "note": "Table pages rendered as images; search runs over the vision model's "
            "descriptions only. The questions were drafted with AI assistance and are not "
            "yet reviewed by a person.",
            "per_question": rows,
            "descriptions": [
                {"doc": d, "page": p, "text": t} for (d, p), t in sorted(described.items())
            ],
        },
    )


if __name__ == "__main__":
    main()
