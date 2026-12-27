"""Choose the settings on one part of the ViDoRe V3 HR questions, then report on the rest once.

    uv run python -m evals.run_hr choose --where "college GPU server" --device cuda
    uv run python -m evals.run_hr report --where "college GPU server" --device cuda

The rules were fixed before the first run (docs/evaluation.md, "A public question set"):
- 118 of the 318 questions choose, the other 200 only report. The split is random with a fixed seed.
- Search: every variant is scored by "a labelled page is in the top 5". Another search setup joins
  the answer test only if it finds at least MIN_GAIN more questions than the app's.
- Answers: the setup with the most correct answers wins. Setups within TIE questions of the
  best count as equal, and the one that sends the model the least text wins.
- `report` runs today's app and the winner once on the 200 and is published whatever it shows.
A stopped run goes on with --resume, which refuses answers made with other settings.
Needs evals.fetch_hr first. Quality only: no timings, because this runs on another machine.
"""

import argparse
import json
import math
import random
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from typing import Any

from app.config import Settings, load_settings
from app.rag.embed import Embedder, EmbeddingCache
from app.rag.ingest import extract_pages
from app.rag.llm import chat_options
from app.rag.prompt import build_messages, is_refusal, parse_citations
from app.rag.retrieve import Reranker, Retriever
from app.rag.types import Passage
from evals.common import (
    REPORTS_DIR,
    append_jsonl,
    build_index,
    generate,
    guard_checkpoint,
    load_testset,
    make_retriever,
    ollama_client,
    passage_texts,
    read_jsonl,
    run_metadata,
    testset_sha,
    write_report,
)
from evals.judge import VERDICT_SCHEMA, build_judge_messages, parse_verdict
from evals.metrics import first_hit_rank

CHOOSE, SEED, MIN_GAIN, TIE = 118, 42, 5, 2
JUDGE = "gemma4:31b"  # not the family of the answering model
JUDGE_CTX = 16384
PARALLEL = 4


@dataclass(frozen=True)
class Setup:
    id: str
    size: int = 400
    overlap: int = 75
    chunking: str = "fixed"
    mode: str = "hybrid"
    rerank: bool = True
    embed_model: str | None = None
    neighbours: int = 0


APP = Setup("app")
VECTOR = Setup("vector", mode="vector", rerank=False)
HYBRID = Setup("hybrid", rerank=False)
BIGGER = [Setup("app-800", 800, 150), Setup("app-1200", 1200, 200)]
SEARCH = [
    APP,
    VECTOR,
    HYBRID,
    Setup("keyword", mode="keyword", rerank=False),
    Setup("vector-rerank", mode="vector"),
    Setup("recursive-app", chunking="recursive"),
    Setup("mxbai-vector", mode="vector", rerank=False, embed_model="mxbai-embed-large"),
    Setup("mxbai-app", embed_model="mxbai-embed-large"),
    *BIGGER,
]
ANSWERS = [
    APP,
    Setup("app-near1", neighbours=1),
    Setup("app-near2", neighbours=2),
    *BIGGER,
]


def split(questions: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    ids = sorted(q["id"] for q in questions)
    random.Random(SEED).shuffle(ids)
    chosen = set(ids[:CHOOSE])
    return [q for q in questions if q["id"] in chosen], [
        q for q in questions if q["id"] not in chosen
    ]


def ndcg(passages: list[Passage], gold: list[dict[str, Any]], k: int = 10) -> float:
    """nDCG@k over pages: a page counts once, at its best passage."""
    grades = {(g["doc"], g["page"]): g["grade"] for g in gold}
    pages = list(dict.fromkeys((p.document_id, p.page) for p in passages))[:k]
    got = sum(grades.get(page, 0) / math.log2(i + 2) for i, page in enumerate(pages))
    best = sorted(grades.values(), reverse=True)[:k]
    return got / sum(g / math.log2(i + 2) for i, g in enumerate(best))


def sign_test(wins: int, losses: int) -> float:
    """Two-sided exact sign test on the questions where two setups differ."""
    n = wins + losses
    tail = sum(math.comb(n, i) for i in range(min(wins, losses) + 1)) / 2**n
    return min(1.0, 2 * tail)


def paired(a: dict[str, bool], b: dict[str, bool]) -> dict[str, Any]:
    wins = sum(a[q] and not b[q] for q in a)
    losses = sum(b[q] and not a[q] for q in a)
    return {"only_first": wins, "only_second": losses, "p": round(sign_test(wins, losses), 4)}


def pick(rows: list[dict[str, Any]]) -> str:
    """The least text among the setups within TIE correct answers of the best."""
    best = max(r["correct"] for r in rows)
    return min((r for r in rows if r["correct"] >= best - TIE), key=lambda r: r["mean_chars"])["id"]


class Bench:
    def __init__(self, settings: Settings, device: str, resume: bool = False) -> None:
        self.settings = settings
        self.resume = resume
        self.dir = settings.data_dir / "eval" / "hr"
        self.client = ollama_client(settings)
        self.cache = EmbeddingCache(settings.data_dir / "cache" / "eval_embeddings.sqlite")
        self.reranker = Reranker(settings.retrieval.reranker_model, device)
        self.pages = {p.name: extract_pages(p) for p in sorted((self.dir / "pdfs").glob("*.pdf"))}
        self.indexes: dict[tuple[Any, ...], Any] = {}

    def retriever(self, s: Setup, depth: int) -> Retriever:
        model = s.embed_model or self.settings.ollama.embed_model
        embedder = Embedder(self.client, model, self.cache)
        key = (s.chunking, s.size, s.overlap, model)
        if key not in self.indexes:
            print(f"indexing with {key}", flush=True)
            chunking = self.settings.chunking.model_copy(
                update={"strategy": s.chunking, "size": s.size, "overlap": s.overlap}
            )
            self.indexes[key] = build_index(self.pages, chunking, embedder)
        cfg = self.settings.retrieval.model_copy(
            update={
                "mode": s.mode,
                "rerank": s.rerank,
                "top_k": depth,
                "neighbours": s.neighbours,
                "refusal_threshold": None,
            }
        )
        store, chunks = self.indexes[key]
        reranker = self.reranker if s.rerank else None
        return make_retriever(store, chunks, embedder, cfg, reranker, s.overlap)

    def search(self, s: Setup, questions: list[dict[str, Any]]) -> dict[str, Any]:
        # The whole candidate list, so that ten different pages are ranked where possible.
        retriever = self.retriever(s, depth=40)
        ranks, scores, full = {}, [], {}
        for q in questions:
            passages = retriever.retrieve(q["question"], None)
            ranks[q["id"]] = first_hit_rank(passages, q["gold"])
            scores.append(ndcg(passages, q["gold"]))
            if whole := [g for g in q["gold"] if g["grade"] == 2]:
                full[q["id"]] = first_hit_rank(passages, whole)
        row = {
            "id": s.id,
            "setup": asdict(s),
            "questions": len(questions),
            "found_top5": sum(r is not None and r <= 5 for r in ranks.values()),
            "one_page_questions": len(full),
            "one_page_found_top5": sum(r is not None and r <= 5 for r in full.values()),
            "ndcg_at_10": round(sum(scores) / len(scores), 4),
            "ranks": ranks,
        }
        print({k: v for k, v in row.items() if k not in ("ranks", "setup")}, flush=True)
        return row

    def answers(self, s: Setup, questions: list[dict[str, Any]], part: str) -> dict[str, Any]:
        """Answers as the app gives them, graded against the dataset's reference answer. Each
        graded answer is saved at once, so a stopped run can go on with --resume."""
        name = f"answers_{part}_{s.id}"
        path = self.dir / f"{name}.jsonl"
        if self.resume and path.exists() and not (self.dir / f"{name}_meta.json").exists():
            raise SystemExit(f"{path} does not say which settings made it. Run without --resume.")
        model, options = self.settings.eval.answer_model, chat_options(self.settings)
        guard_checkpoint(
            self.dir,
            name,
            {
                "setup": asdict(s),
                "answer_model": model,
                "judge_model": JUDGE,
                "retrieval": self.settings.retrieval.model_dump(),
                "options": options,
                "testset_sha": testset_sha(self.dir / "questions.jsonl"),
            },
            self.resume,
        )
        if not self.resume:
            path.unlink(missing_ok=True)
        done = {r["id"]: r for r in read_jsonl(path)}
        todo = [q for q in questions if q["id"] not in done]
        retriever = self.retriever(s, self.settings.retrieval.top_k)
        found = {
            q["id"]: retriever.with_neighbours(retriever.retrieve(q["question"], None))
            for q in todo
        }

        def write(q: dict[str, Any]) -> str:
            messages = build_messages(q["question"], [], found[q["id"]])
            return generate(self.client, model, messages, options)["answer"]

        def grade(q: dict[str, Any], answer: str) -> dict[str, Any]:
            passages = found[q["id"]]
            refused = is_refusal(answer)
            verdict = None
            if not refused:
                raw = self.client.chat(
                    JUDGE,
                    build_judge_messages(
                        q["question"], passage_texts(passages), q["answer"], answer
                    ),
                    options={"temperature": 0, "seed": SEED, "num_ctx": JUDGE_CTX},
                    format=VERDICT_SCHEMA,
                )
                verdict = parse_verdict(raw)
            return {
                "id": q["id"],
                "question": q["question"],
                "reference": q["answer"],
                "answer": answer,
                "refused": refused,
                "verdict": verdict,
                "pages": [f"{p.document_id}:{p.page}" for p in passages],
                "cited": [c["n"] for c in parse_citations(answer, passages, {})],
                "chars": sum(len(p.text) for p in passages),
            }

        with ThreadPoolExecutor(PARALLEL) as pool:
            for start in range(0, len(todo), 40):  # both models fit on the GPU together
                block = todo[start : start + 40]
                for row in pool.map(grade, block, pool.map(write, block)):
                    done[row["id"]] = row
                    append_jsonl(path, row)
        rows = [done[q["id"]] for q in questions]
        answered = [r for r in rows if not r["refused"]]
        result = {
            "id": s.id,
            "setup": asdict(s),
            "questions": len(rows),
            "correct": sum(r["verdict"]["correct"] for r in answered),
            "refused": len(rows) - len(answered),
            "supported": sum(r["verdict"]["faithful"] for r in answered),
            "mean_chars": round(sum(r["chars"] for r in rows) / len(rows)),
            "correct_by_question": {
                r["id"]: bool(r["verdict"] and r["verdict"]["correct"]) for r in rows
            },
        }
        print(
            {k: v for k, v in result.items() if k not in ("setup", "correct_by_question")},
            flush=True,
        )
        return result


def answer_setups(search: list[dict[str, Any]]) -> list[Setup]:
    """The setups that write answers: ANSWERS, plus the best search if it beats the app's enough."""
    best = max(search, key=lambda r: (r["found_top5"], r["ndcg_at_10"]))
    app = next(r for r in search if r["id"] == APP.id)
    if best["found_top5"] < app["found_top5"] + MIN_GAIN or best["id"] in {s.id for s in ANSWERS}:
        return ANSWERS
    return [*ANSWERS, next(s for s in SEARCH if s.id == best["id"])]


def choose(bench: Bench, questions: list[dict[str, Any]]) -> dict[str, Any]:
    search = [bench.search(s, questions) for s in SEARCH]
    answers = [bench.answers(s, questions, "choose") for s in answer_setups(search)]
    return {"search": search, "answers": answers, "winner": pick(answers)}


def final_report(
    bench: Bench, questions: list[dict[str, Any]], chosen: dict[str, Any]
) -> dict[str, Any]:
    winner = Setup(**next(a["setup"] for a in chosen["answers"] if a["id"] == chosen["winner"]))
    search = [
        bench.search(s, questions)
        for s in {s.id: s for s in [APP, VECTOR, HYBRID, winner]}.values()
    ]
    answers = {
        s.id: bench.answers(s, questions, "report")
        for s in {APP.id: APP, winner.id: winner}.values()
    }
    found = {r["id"]: {q: k is not None and k <= 5 for q, k in r["ranks"].items()} for r in search}
    pairs = {f"search: app, {o}": paired(found["app"], found[o]) for o in found if o != "app"}
    if winner != APP:
        pairs[f"answers: {winner.id}, app"] = paired(
            answers[winner.id]["correct_by_question"], answers["app"]["correct_by_question"]
        )
    return {
        "winner": winner.id,
        "search": search,
        "answers": list(answers.values()),
        "paired": pairs,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("part", choices=["choose", "report"])
    parser.add_argument("--where", required=True, help="the machine, for the report")
    parser.add_argument("--device", default="cpu", help="where the re-ranker runs")
    parser.add_argument("--resume", action="store_true", help="keep the answers already saved")
    args = parser.parse_args()
    settings = load_settings()
    bench = Bench(settings, args.device, args.resume)
    choosing, reporting = split(load_testset(bench.dir / "questions.jsonl"))
    meta = {
        **run_metadata(),
        "where": args.where,
        "dataset": "ViDoRe V3 HR (CC BY 4.0), English questions",
        "answer_model": settings.eval.answer_model,
        "judge_model": JUDGE,
        "rules": {"choose": CHOOSE, "seed": SEED, "min_gain": MIN_GAIN, "tie": TIE},
    }
    if args.part == "choose":
        report = choose(bench, choosing)
        print("winner:", report["winner"], flush=True)
    else:
        chosen = json.loads((REPORTS_DIR / "hr_choose.json").read_text(encoding="utf-8"))
        report = final_report(bench, reporting, chosen)
        print(report["paired"], flush=True)
    write_report(f"hr_{args.part}", {**meta, **report})


if __name__ == "__main__":
    main()
