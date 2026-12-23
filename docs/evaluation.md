# Evaluation

Every number below is generated from a JSON report in [`api/reports/`](../api/reports) by the
scripts in [`api/evals/`](../api/evals); the tables are written into this file by
`uv run python -m evals.render_results`, never typed by hand.

## Test set

**Corpus.** Six public PDFs, 310 pages, chosen to resemble documents people keep private:
security and identity policies (NIST CSF 2.0, SP 800-63B-4, SP 800-61r3), an AI risk framework
(NIST AI RMF 1.0), a tax guide full of dollar limits and tables (IRS Publication 15-B for 2026),
and a technical manual with exact command names (PostgreSQL 17, Backup and Restore chapter).
Sources, licences and checksums: [`api/evals/corpus/SOURCES.md`](../api/evals/corpus/SOURCES.md).

**Questions.** [`api/evals/testset.jsonl`](../api/evals/testset.jsonl) holds 78 questions,
written by reading the documents page by page:

| Type | Count | What it tests |
|---|---|---|
| `exact` | 24 | An exact term, code or number (e.g. `--globals-only`, 16MB WAL segments) |
| `fact` | 22 | A stated fact or rule in running text |
| `table` | 12 | A value that only appears inside a table |
| `multi` | 5 | An answer that needs two pages |
| `unanswerable` | 15 | Plausible questions the corpus does not answer (some adversarial, e.g. GDPR password length, PostgreSQL's default port) |

Each answerable question stores a reference answer and its gold pages (PDF page index, 1-based).
Before committing, a script checked that the key terms of every reference answer appear on its
gold pages, and every unanswerable topic was grepped across the corpus to confirm it is absent.
`api/tests/test_testset.py` keeps the file well-formed in CI.

**CI subset.** The 20 questions whose gold pages are in the two smallest documents (CSF 2.0
and the PostgreSQL chapter) form the corpus for the CI regression gate.

## Retrieval

For each question the retriever returns its top 10 passages. A passage is a hit if it comes
from a gold page; the question's rank is the position of the first hit.
**Hit@k** is the share of questions with a hit in the top k; **MRR** is the mean of 1/rank
(0 when no hit in the top 10). Only the 63 answerable questions count.

The four setups (all with `nomic-embed-text` embeddings, 20 vector + 20 BM25 candidates):

1. Fixed-size chunks (800 characters, 150 overlap) + vector search
2. Semantic chunks (split where neighbouring sentences' embeddings diverge, 90th percentile) + vector search
3. The better of 1 and 2 + hybrid search (BM25 and vector, fused with Reciprocal Rank Fusion, k = 60)
4. Setup 3 + cross-encoder reranking

<!-- results:retrieval -->
| Setup | Hit@1 | Hit@5 | MRR | Median latency |
|---|---|---|---|---|
| 1. Fixed chunks + vector | 61.9% | 84.1% | 0.714 | 1 ms |
| 2. Semantic chunks + vector | 55.6% | 81.0% | 0.671 | 2 ms |
| 3. Best chunks + hybrid (BM25 + vector, RRF) | 63.5% | 87.3% | 0.745 | 9 ms |
| **4. Setup 3 + cross-encoder rerank** (app default) | 65.1% | 95.2% | 0.771 | 3994 ms |
<!-- /results:retrieval -->

### Reranker comparison

Two cross-encoders on setup 3's candidates. Latency is the median per question for the whole
retrieval (both searches, fusion and reranking), with the reranker on the CPU. Query embeddings
come from the evaluation's embedding cache, so these latencies leave out the embedding call
(tens of milliseconds through Ollama); the setups without a reranker are therefore not
realistic end-to-end figures. End-to-end timing is in the Answers section.

<!-- results:rerankers -->
| Cross-encoder | Hit@5 | MRR | Median latency | Correct refusals* | False refusals* |
|---|---|---|---|---|---|
| `cross-encoder/ms-marco-MiniLM-L-6-v2` | 88.9% | 0.784 | 652 ms | 73.3% | 19.0% |
| `BAAI/bge-reranker-base` | 95.2% | 0.771 | 4066 ms | 66.7% | 6.3% |

*Refusal threshold picked on held-out folds (5-fold).
<!-- /results:rerankers -->

### Chunk size (fixed-size chunks, vector search)

<!-- results:sweep -->
| Chunk size / overlap (chars) | Chunks | Hit@5 | MRR |
|---|---|---|---|
| 400 / 75 | 2589 | 84.1% | 0.714 |
| 800 / 150 | 1333 | 81.0% | 0.619 |
| 1200 / 200 | 911 | 84.1% | 0.681 |
<!-- /results:sweep -->

### Refusal threshold

Before calling the model, the app refuses when the best rerank score is below a threshold. The
threshold is the one that maximises balanced accuracy (the mean of the correct-refusal rate on
the 15 unanswerable questions and the answer rate on the 63 answerable ones). Because it is
tuned on the same test set, `reports/threshold.json` also reports 5-fold cross-validated rates:
the threshold is chosen on four folds and measured on the fifth.

## Answers

`evals/run_answers.py` sends every question through the app's own pipeline (retrieval, refusal
threshold, grounded prompt, the default chat model) and times question to full answer. A local
judge model then grades each answer that was not a refusal, with structured JSON output:

- **faithful**: every factual claim is supported by the passages the system was given;
- **correct**: the answer states the key facts of the reference answer.

Metrics: faithfulness over answered questions; correctness over answerable questions (a refusal
counts as wrong); correct refusals over unanswerable questions; false refusals over answerable
ones.

<!-- results:answers -->
<!-- /results:answers -->

### Judge validation

A small local judge makes mistakes, so its verdicts must be checked against human labels before
the answer metrics are trusted. **Status: not yet validated.** The labels have to be written by a
person, blind to the judge's verdict, with:

```bash
cd api
uv run python -m evals.label_answers --list            # answered questions
uv run python -m evals.label_answers --show q001       # question, reference, passages, answer
uv run python -m evals.label_answers --label q001 --faithful yes --correct yes
uv run python -m evals.judge_agreement                  # writes the agreement into answers.json
```

Labels go to [`api/evals/judge_labels.jsonl`](../api/evals/judge_labels.jsonl). Each stores a hash
of the answer text it was written for, and agreement only counts labels whose answer is unchanged
in the current report, so regenerating answers cannot silently reuse stale labels. Until 30
labels exist, the judge-based numbers above should be read as unvalidated.

## Model benchmark

`evals/benchmark_models.py` runs each model build on the same 30 retrieval-augmented prompts
(the first 30 answerable questions with their retrieved passages): one warm-up request, then
three passes. Tokens per second is Ollama's `eval_count / eval_duration`; time to first token
is measured in the client while streaming; GPU memory and the GPU/CPU split come from
`/api/ps` after warm-up. Quality is the judge's verdict on the first pass. The laptop's GPU
also drives the display, so less than the full 6 GB is free; builds that do not fit spill
layers to the CPU, which the "On GPU" column shows.

<!-- results:benchmark -->
<!-- /results:benchmark -->

## Limitations

- 63 answerable questions is small: one question moves hit@5 by about 1.6 points. Differences
  of a point or two between setups are within noise.
- One person wrote the questions and the hand labels.
- The refusal threshold is tuned on the test set; use the cross-validated rates as the honest
  estimate.
- Latencies were measured on a shared laptop and vary with background load.
