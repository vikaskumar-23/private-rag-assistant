"""Write the results tables in README.md and docs/evaluation.md from the committed reports,
so the numbers in the docs can never drift from the measured ones.

    uv run python -m evals.render_results
"""

import json
import re
from typing import Any

from evals.common import API_DIR, REPORTS_DIR

ROOT = API_DIR.parent
TARGETS = [ROOT / "README.md", ROOT / "docs" / "evaluation.md"]


def pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def replace_block(text: str, name: str, body: str) -> str:
    pattern = re.compile(rf"(<!-- results:{name} -->\n)(?:.*?\n)?(<!-- /results:{name} -->)", re.S)
    return pattern.sub(lambda m: f"{m.group(1)}{body}\n{m.group(2)}", text)


def retrieval_table(report: dict[str, Any]) -> str:
    rows = ["| Setup | Hit@1 | Hit@5 | MRR | Median latency |", "|---|---|---|---|---|"]
    for s in report["setups"]:
        name = f"{s['id']}. {s['name']}"
        if s["id"] == report["default_setup"]:
            name = f"**{name}** (app default)"
        n = report["questions"]
        hits = round(s["hit_at_5"] * n)
        rows.append(
            f"| {name} | {pct(s['hit_at_1'])} | {pct(s['hit_at_5'])} ({hits} of {n}) "
            f"| {s['mrr']:.3f} | {s['latency_ms_p50']:.0f} ms |"
        )
    fixed = report["best_fixed_size"]
    return "\n".join(rows) + (
        f"\n\nFixed chunks: {fixed['size']} characters with {fixed['overlap']} overlap, "
        "the best size in the sweep. A gap of one or two questions out of "
        f"{report['questions']} is within noise."
    )


def reranker_table(report: dict[str, Any], threshold: dict[str, Any] | None) -> str:
    rows = [
        "| Cross-encoder | Hit@5 | MRR | Median latency | Correct refusals* | False refusals* |",
        "|---|---|---|---|---|---|",
    ]
    by = (threshold or {}).get("by_reranker", {})
    for r in report["reranker_ablation"]:
        cv = by.get(r["model"], {}).get("cross_validated")
        refusals = (
            f"{pct(cv['correct_refusal'])} | {pct(cv['false_refusal'])}" if cv else "n/a | n/a"
        )
        rows.append(
            f"| `{r['model']}` | {pct(r['hit_at_5'])} | {r['mrr']:.3f} "
            f"| {r['latency_ms_p50']:.0f} ms | {refusals} |"
        )
    return "\n".join(rows) + "\n\n*Refusal threshold picked on held-out folds (5-fold)."


def sweep_table(report: dict[str, Any]) -> str:
    rows = ["| Chunk size / overlap (chars) | Chunks | Hit@5 | MRR |", "|---|---|---|---|"]
    for s in report["chunk_size_sweep"]:
        rows.append(
            f"| {s['size']} / {s['overlap']} | {s['chunks']} | {pct(s['hit_at_5'])} "
            f"| {s['mrr']:.3f} |"
        )
    return "\n".join(rows)


def answers_table(report: dict[str, Any]) -> str:
    agreement = report.get("judge_agreement")
    who = {"person": "a person", "second_ai": "a second AI (Claude), not a person"}
    judge = (
        f"{round(agreement['overall'] * agreement['n'])} of {agreement['n']} "
        f"(labels by {who.get(agreement.get('labelled_by', 'person'), 'a person')})"
        if agreement and agreement["n"]
        else "not yet checked"
    )
    rows = [
        "| Metric | Value |",
        "|---|---|",
        f"| Faithful to the passages (answered questions) | {pct(report['faithfulness'])} |",
        f"| Correct (answerable questions, n = {report['answerable']}) "
        f"| {pct(report['correctness'])} |",
        f"| Correct refusals (unanswerable, n = {report['unanswerable']}) "
        f"| {pct(report['correct_refusal'])} |",
        f"| Refused although answerable | {pct(report['false_refusal'])} |",
        f"| Judge agreement with labels written blind to it | {judge} |",
        f"| Time to full answer, p50 / p95{' (CPU only)' if report.get('device') == 'cpu' else ''} "
        f"| {report['latency_ms']['p50'] / 1000:.1f} s "
        f"/ {report['latency_ms']['p95'] / 1000:.1f} s |",
    ]
    family = report["model"].split(":")[0] == report["judge_model"].split(":")[0]
    caveat = (
        " (same model family as the answer model, so its verdicts may be generous)"
        if family
        else ""
    )
    return "\n".join(rows) + (
        f"\n\nAnswer model `{report['model']}`, judge `{report['judge_model']}`{caveat}."
        + who_refused(report.get("items", []))
    )


def who_refused(items: list[dict[str, Any]]) -> str:
    """Split refusals between the score threshold (before the model) and the model itself."""
    if not items:
        return ""

    def split(group: list[dict[str, Any]]) -> tuple[int, int]:
        refused = [i for i in group if i["refused"]]
        before = sum(i["refused_before_model"] for i in refused)
        return before, len(refused) - before

    un = [i for i in items if i["type"] == "unanswerable"]
    ans = [i for i in items if i["type"] != "unanswerable"]
    (u_thr, u_model), (a_thr, a_model) = split(un), split(ans)
    return (
        f" Of the {len(un)} unanswerable questions, the score threshold stopped {u_thr} before "
        f"the model and the model refused {u_model} itself. Of the {a_thr + a_model} answerable "
        f"questions refused by mistake, {a_thr} by the threshold and {a_model} by the model."
    )


def benchmark_table(report: dict[str, Any], burst: dict[str, Any] | None = None) -> str:
    cool = {m["tag"]: m for m in burst["models"]} if burst else {}
    speed = "Cool start tok/s | Sustained tok/s" if cool else "Tokens/s"
    rows = [
        f"| Model | {speed} | First token p50 / p95 | GPU memory | On GPU | Faithful | Correct |",
        "|---|---|---|---|---|---|---|" + ("---|" if cool else ""),
    ]
    for m in report["models"]:
        first = (
            f"{cool[m['tag']]['tokens_per_s']:.1f} | "
            if m["tag"] in cool
            else ("n/a | " if cool else "")
        )
        rows.append(
            f"| `{m['tag']}` | {first}{m['tokens_per_s']:.1f} | {m['ttft_ms_p50']:.0f} / "
            f"{m['ttft_ms_p95']:.0f} ms | {m['vram_gb']:.1f} GB | {pct(m['gpu_share'])} "
            f"| {pct(m['faithfulness'])} | {pct(m['correctness'])} |"
        )
    caption = (
        f"{report['gpu']}; {report['prompts']} prompts x {report['runs']} runs after one "
        f"warm-up, up to {report['max_tokens']} new tokens each."
    )
    temps = [
        (m["gpu_before"]["gpu_temperature_c"], m["gpu_after"]["gpu_temperature_c"])
        for m in report["models"]
        if m.get("gpu_before") and m.get("gpu_after")
    ]
    if temps:
        before, after = [b for b, _ in temps], [a for _, a in temps]
        caption += (
            f" GPU temperature {min(before):.0f}-{max(before):.0f} C before each model and "
            f"{min(after):.0f}-{max(after):.0f} C after the sustained runs (the laptop GPU "
            "throttles its clock under sustained load)."
        )
    if burst:
        before = [m["gpu_before"]["gpu_temperature_c"] for m in burst["models"]]
        clocks = [m["gpu_after"]["gpu_sm_clock_mhz"] for m in burst["models"]]
        caption += (
            f" Cool start: the first {burst['prompts']} prompts, starting at "
            f"{min(before):.0f}-{max(before):.0f} C (the idle temperature; clock "
            f"{min(clocks):.0f}-{max(clocks):.0f} MHz at the end), about what one question gets "
            "after a pause. Sustained: all runs back to "
            "back, what a long session gets. Both describe this laptop, not the models."
        )
    return "\n".join(rows) + "\n\n" + caption


def latency_table(report: dict[str, Any]) -> str:
    def s(stage: dict[str, float], key: str) -> str:
        return f"{stage[key] / 1000:.1f} s" if stage else "n/a"

    stages = [
        ("Retrieve (embed, BM25, vector search, rerank)", "retrieve_ms"),
        ("of which rerank (CPU)", "rerank_ms"),
        ("First word of the answer", "first_token_ms"),
        ("Generation (streaming the answer)", "generation_ms"),
        ("Full answer", "total_ms"),
    ]
    rows = ["| Stage | p50 | p95 |", "|---|---|---|"]
    rows += [f"| {label} | {s(report[k], 'p50')} | {s(report[k], 'p95')} |" for label, k in stages]
    load = report.get("load_before") or {}
    cpu, temp = load.get("cpu_percent"), load.get("gpu_temperature_c")
    machine = ", ".join(
        part
        for part in (
            f"{cpu:.0f}% CPU in use" if cpu is not None else "",
            f"GPU at {temp:.0f} C" if temp is not None else "",
        )
        if part
    )
    where = f"on the GPU ({report['gpu']})" if report["device"] == "gpu" else "CPU only"
    return (
        "\n".join(rows) + f"\n\nThe app's own path, {where}: `{report['model']}`, reranker "
        f"`{report['reranker']}` on the CPU, up to {report['max_tokens']} new tokens. "
        f"{report['reached_model']} of {report['questions']} questions reached the model "
        "(the rest were refused by the threshold, which is faster)."
        + (f" Before the run: {machine}." if machine else "")
    )


def extra_table(report: dict[str, Any], reworded: dict[str, Any] | None = None) -> str:
    n = report["questions"]
    other = {v["id"]: v for v in reworded["variants"]} if reworded else {}
    if other:
        rows = [
            "| Setup | Right page, test set | Right page, reworded | MRR, test | MRR, reworded |",
            "|---|---|---|---|---|",
        ]
    else:
        rows = ["| Setup | Right page in top 5 | MRR |", "|---|---|---|"]
    for v in report["variants"]:
        name = f"**{v['name']}** (used)" if v["id"] == "app" else v["name"]
        if other and v["id"] in other:
            w = other[v["id"]]
            rows.append(
                f"| {name} | {v['hits_at_5']} of {n} | {w['hits_at_5']} of {n} "
                f"| {v['mrr']:.3f} | {w['mrr']:.3f} |"
            )
        else:
            rows.append(f"| {name} | {v['hits_at_5']} of {n} | {v['mrr']:.3f} |")
    return "\n".join(rows) + (
        f"\n\nRun on {report['where']}, quality only (no timings from that machine). The app's "
        "own setup is re-run there so the rows compare fairly."
    )


def _load(name: str) -> dict[str, Any] | None:
    path = REPORTS_DIR / f"{name}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def main() -> None:
    retrieval, threshold = _load("retrieval"), _load("threshold")
    answers, benchmark, latency = _load("answers"), _load("benchmark"), _load("latency")
    blocks: dict[str, str] = {}
    if retrieval:
        blocks |= {
            "retrieval": retrieval_table(retrieval),
            "rerankers": reranker_table(retrieval, threshold),
            "sweep": sweep_table(retrieval),
        }
    if answers:
        blocks["answers"] = answers_table(answers)
    if benchmark:
        blocks["benchmark"] = benchmark_table(benchmark, _load("burst"))
    if latency:
        blocks["latency"] = latency_table(latency)
    if extra := _load("extra_comparisons"):
        blocks["extra"] = extra_table(extra, _load("extra_reworded"))
    for target in TARGETS:
        if not target.exists():
            continue
        text = target.read_text(encoding="utf-8")
        for name, body in blocks.items():
            text = replace_block(text, name, body)
        target.write_text(text, encoding="utf-8", newline="\n")
        print(f"updated {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
