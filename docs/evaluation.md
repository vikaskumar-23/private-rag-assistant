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
drafted by an AI agent and checked against the source pages by a second AI model, not by a person: 62
of 63 expected answers matched their page and none of the 15 unanswerable ones is answered anywhere in
the six PDFs. The one mismatch, q061, was corrected (all adoption amounts go
in box 12 with code T, not only the excess); the app had refused q061 in the run of that
time, so no score changed. Each question names
the page that answers it, so a reviewer can check it against the PDF:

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

1. Fixed-size chunks (the best size from the sweep below; the exact size is printed under the table) + vector search
2. Semantic chunks (split where neighbouring sentences' embeddings diverge, 90th percentile) + vector search
3. The better of 1 and 2 + hybrid search (BM25 and vector, fused with Reciprocal Rank Fusion, k = 60)
4. Setup 3 + cross-encoder reranking

<!-- results:retrieval -->
| Setup | Hit@1 | Hit@5 | MRR | Median latency |
|---|---|---|---|---|
| 1. Fixed chunks + vector | 61.9% | 84.1% (53 of 63) | 0.714 | 1 ms |
| 2. Semantic chunks + vector | 55.6% | 81.0% (51 of 63) | 0.671 | 2 ms |
| 3. Best chunks + hybrid (BM25 + vector, RRF) | 63.5% | 87.3% (55 of 63) | 0.745 | 9 ms |
| **4. Setup 3 + cross-encoder rerank** (app default) | 65.1% | 95.2% (60 of 63) | 0.771 | 3994 ms |

Fixed chunks: 400 characters with 75 overlap, the best size in the sweep. A gap of one or two questions out of 63 is within noise.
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

### More comparisons (run on a college GPU server)

`evals/run_extra.py` adds keyword-only search, vector search with re-ranking but no keywords,
recursive chunking (paragraphs, then lines, then sentences) and a second embedding model
(`mxbai-embed-large`), on the same 63 questions. The app's own setup is re-run on the same machine,
and it reproduces the laptop's numbers (60, 55 and 53 of 63 for the app, hybrid and vector).

<!-- results:extra -->
| Setup | Right page, test set | Right page, reworded | MRR, test | MRR, reworded |
|---|---|---|---|---|
| **Fixed chunks + hybrid + re-rank (the app)** (used) | 60 of 63 | 47 of 63 | 0.771 | 0.467 |
| Fixed chunks + vector | 53 of 63 | 45 of 63 | 0.714 | 0.540 |
| Fixed chunks + hybrid | 55 of 63 | 41 of 63 | 0.745 | 0.472 |
| Keywords only (BM25) | 59 of 63 | 27 of 63 | 0.787 | 0.260 |
| Vector + re-rank, no keywords | 54 of 63 | 47 of 63 | 0.743 | 0.494 |
| Recursive chunks + vector | 56 of 63 | 42 of 63 | 0.698 | 0.540 |
| Recursive chunks + hybrid + re-rank | 57 of 63 | 47 of 63 | 0.731 | 0.493 |
| mxbai-embed-large + vector | 52 of 63 | 44 of 63 | 0.731 | 0.521 |
| mxbai-embed-large + hybrid + re-rank | 60 of 63 | 45 of 63 | 0.771 | 0.451 |

Run on an NVIDIA DGX A100 at my college (one A100 GPU), quality only (no timings from that machine). The app's own setup is re-run there so the rows compare fairly.
<!-- /results:extra -->

What changed because of it: nothing. No option found more right pages than the app's setup.
The surprise is keyword search on its own: 59 of 63, within noise of the app's 60 and far ahead of
meaning search alone (53). These documents are full of exact terms, codes and numbers, which is
what BM25 matches. Re-ranking pays off on top of hybrid candidates (55 to 60) but adds only one
question on meaning-search candidates alone (53 to 54), so the keyword half of hybrid search matters.
All choices are still made on the same questions, so treat these as optimistic too.

### Images as searchable documents

`evals/run_images.py` renders the 11 pages that hold the 12 table questions as images,
has the local vision model (`qwen3.5:4b-q4_K_M`) describe each one as the app does on Process
documents, and searches the descriptions only. The right image was in the top 5 for
12 of 12 questions (MRR 1.000), run on an NVIDIA DGX A100 at my college (one A100 GPU). With only 11
images to choose from this is an easy test: it shows the descriptions carry the tables' text, not
that image search matches text search. It is reported on its own and is not part of the
63-question results.

### Reworded questions (rule fixed before the run)

Keyword search alone nearly tied the app (59 against 60 of 63). One possible reason is that the test
questions reuse the documents' own words; that is not established. To test it,
[`api/evals/testset_reworded.jsonl`](../api/evals/testset_reworded.jsonl) asks the same 63 questions
the way someone who has not read the document might, avoiding its distinctive terms where the meaning
allows, with the same answers and gold pages. It was written by an AI agent and committed before any run;
it has not yet been reviewed by a person.

Reading rule, written before the run: if the app's setup finds the right page for more than 2 of the
63 reworded questions beyond keyword search alone, hybrid search with re-ranking is justified by the
reworded questions. If not, keywords alone are as good here, and the choice between the simpler,
faster setup and the current one goes to a person; the app is not switched automatically.

Result (second column of the table above): with reworded questions keyword search alone fell from
59 to 27 of 63, while the app's setup found 47. That is 20 more, so by the rule hybrid search with
re-ranking is justified; the original questions had favoured keywords. Two more things the table
shows: meaning search with re-ranking but no keywords also found 47, and every setup scored lower on
the reworded questions. For people who ask in their own words, 47 of 63 is the fairer number for the
app than 60 of 63.

### A public question set (rules fixed before the run)

The tables above use six documents and questions made for this project. This test uses questions
from outside it: the English part of [ViDoRe V3 HR](https://huggingface.co/datasets/vidore/vidore_v3_hr)
(CC BY 4.0, [paper](https://arxiv.org/abs/2601.08620)), 14 European Commission reports with 1,110
pages and 318 questions. People wrote 167 of them and a language model 151 (`written_by` in the question
file). People checked which pages answer each question. 193 questions have at least one page
with the whole answer; the others need several pages. The reference answers come from people's answers, which a
language model merged into one per question.

The rules, committed before the first run (`evals/run_hr.py`):

1. A random split with a fixed seed: 118 questions choose the settings, 200 only report.
2. Search is scored by "a marked page is in the top 5" and nDCG@10. A search setup other than the
   app's joins the answer test only if it finds at least 5 more of the 118 questions.
3. Answers compare the app with setups that give the model more text around each match: one or two
   neighbouring chunks on each side, or chunks of 800 or 1,200 characters. A judge model of another
   family (`gemma4:31b`) grades each answer against the reference.
4. The most correct answers win. Setups within 2 questions of the best count as equal, and the one that
   sends the least text wins.
5. The winner and the unchanged app then run once on the 200 questions. That result is published
   whatever it shows.

What it cannot show: none of these questions is unanswerable, so refusals are measured on the other
sets only; and the judge is a model, not a person.

**Result for the search: no change.** On the choosing questions the app's search was at most 5 questions
behind the best one. Only the chunks of 1,200 characters reached the 5 of rule 2 (96 against 91); they were in the
answer test already and lost there by rule 4. The search was also run on the 200 others without re-ranking and with
vectors alone, for comparison; this chose nothing. There, re-ranking did not find the right page more often than the same
search without it, or than vectors alone; both differences could be chance (p = 0.30 and 0.20). The
large gain from re-ranking on the project's own questions does not carry over to these documents.

<!-- results:hr_search -->
| Search | Right page in top 5, 118 choosing questions | nDCG@10 | Right page, 200 other questions | nDCG@10 |
|---|---|---|---|---|
| **Hybrid + re-rank (the app's search)** | 91 | 0.525 | 158 | 0.495 |
| Meaning only (vector) | 85 | 0.513 | 166 | 0.502 |
| Hybrid, no re-ranking | 90 | 0.534 | 165 | 0.532 |
| Keywords only (BM25) | 77 | 0.464 | - | - |
| Vector + re-rank | 83 | 0.481 | - | - |
| Hybrid + re-rank, chunks cut at paragraphs and sentences | 92 | 0.503 | - | - |
| Vector, larger embedding model (mxbai-embed-large) | 89 | 0.531 | - | - |
| Hybrid + re-rank, larger embedding model | 95 | 0.537 | - | - |
| Hybrid + re-rank, 800-character chunks | 89 | 0.533 | - | - |
| Hybrid + re-rank, 1,200-character chunks | 96 | 0.599 | - | - |
<!-- /results:hr_search -->

**Result for the text around a match: clearly better.** The model answered more questions correctly when it
also read the chunk before and after each match. Two chunks on each side and chunks of 1,200 characters
were within 2 questions of each other and of the winner, so rule 4 decided: the least text wins.

<!-- results:hr_answers -->
| What the model reads | Correct of 118 (choosing) | Correct of 200 (final) | Characters per question |
|---|---|---|---|
| The matching chunks only (400 characters each) | 25 | 56 | 1,957 |
| **+ one chunk before and after** (used) | 36 | 73 | 4,533 |
| + two chunks before and after | 38 | - | 6,789 |
| Chunks of 800 characters | 29 | - | 3,858 |
| Chunks of 1,200 characters | 38 | - | 5,634 |

Of the 200 final questions, 22 were answered correctly only with the chosen setting and 5 only without it (sign test, p = 0.0015). Judge: `gemma4:31b`. Run on an NVIDIA DGX A100 at my college (one A100 GPU).
<!-- /results:hr_answers -->

Most answers still miss at least one key fact: these questions often need several pages, and the
model is small. No person has checked the judge's marks.

**The project's own questions with the same setting.** These did not choose anything; they show that the
change does not hurt, and that the refusals stay right:

<!-- results:neighbours -->
| Questions | Chunks added on each side | Correct | Refused although answerable | Refused rightly | Faithful |
|---|---|---|---|---|---|
| test set | 0 | 53 of 63 | 6 of 63 | 14 of 15 | 91.4% |
| test set | 1 (used) | 57 of 63 | 3 of 63 | 15 of 15 | 98.3% |
| test set | 2 | 57 of 63 | 1 of 63 | 15 of 15 | 95.2% |
| reworded | 0 | 37 of 63 | 18 of 63 | - | 86.7% |
| reworded | 1 (used) | 46 of 63 | 10 of 63 | - | 92.5% |
| reworded | 2 | 47 of 63 | 11 of 63 | - | 98.1% |

Run on an NVIDIA DGX A100 at my college (one A100 GPU).
<!-- /results:neighbours -->

```bash
cd api
uv run python -m evals.fetch_hr                        # the PDFs and questions, about 14 files
uv run python -m evals.run_hr choose --where "..."     # then: run_hr report --where "..."
uv run python -m evals.compare_neighbours --where "..."
```

### Chunk size (fixed-size chunks, vector search)

<!-- results:sweep -->
| Chunk size / overlap (chars) | Chunks | Hit@5 | MRR |
|---|---|---|---|
| 400 / 75 | 2589 | 84.1% | 0.714 |
| 800 / 150 | 1333 | 81.0% | 0.619 |
| 1200 / 200 | 911 | 84.1% | 0.681 |
<!-- /results:sweep -->

### Refusal threshold

The app no longer uses this threshold (since 27 December 2026): it refused too many everyday questions, see
[decisions](decisions.md#refusal-threshold). It refused before calling the
model when the best rerank score was below a threshold. The threshold is the one that maximises balanced accuracy (the mean of the correct-refusal rate on
the 15 unanswerable questions and the answer rate on the 63 answerable ones). Because it is
tuned on the same test set, `reports/threshold.json` also reports 5-fold cross-validated rates:
the threshold is chosen on four folds and measured on the fifth.

The threshold was only the first of two refusal layers: the prompt also tells the model to say so
when the passages do not answer the question. In the answer run with the threshold it stopped 11 of the
15 unanswerable questions and the model refused the other 4. Without it, the model does the whole job;
the table below shows how well.

## Answers

`evals/run_answers.py` sends every question through the app's own pipeline (retrieval, the text around
each match, grounded prompt, the default chat model). A local
judge model then grades each answer that was not a refusal, with structured JSON output:

- **faithful**: every factual claim is supported by the passages the system was given;
- **correct**: the answer states the key facts of the reference answer.

Metrics: faithfulness over answered questions; correctness over answerable questions (a refusal
counts as wrong); correct refusals over unanswerable questions; false refusals over answerable
ones.

**Hardware for these numbers.** The run used a college GPU server, so the report has no times that
describe the app. Times on a laptop are in the next section.

**The judge is generous by construction.** The judge (`qwen3.5:4b-q8_0`) belongs to the same model
family as the answer model (`qwen3.5:4b-q4_K_M`), so it may favour answers in its own style. Read
faithfulness and correctness as upper estimates; see [Judge validation](#judge-validation).

**What changed since the first run (23 December 2026).** That run had the refusal threshold and only the
matching chunks: 82.5% correct, 12.7% refused by mistake, 94.5% faithful (52, 8 of 63, and 52 of 55).

<!-- results:answers -->
| Metric | Value |
|---|---|
| Faithful to the passages (answered questions) | 98.3% |
| Correct (answerable questions, n = 63) | 90.5% |
| Correct refusals (unanswerable, n = 15) | 100.0% |
| Refused although answerable | 4.8% |
| Judge agreement with labels written blind to it | 48 of 60 (labels by a second AI model, not a person) |

Answer model `qwen3.5:4b-q4_K_M`, judge `qwen3.5:4b-q8_0` (same model family as the answer model, so its verdicts may be generous). Run on an NVIDIA DGX A100 at my college (one A100 GPU). The model itself refused 15 of the 15 unanswerable questions and, by mistake, 3 of the 63 answerable ones.
<!-- /results:answers -->

### End-to-end latency on the GPU

This was measured before the model also read the text around each match, and with the refusal threshold.
Now it reads about twice as much text per question, so the first word comes a little later.

Measured by `evals/measure_latency.py`: every test question through the app's own path (retrieve,
rerank, threshold, then the chat model streaming the answer), after one warm-up question. The
questions run back to back, so this is the sustained case on a throttled laptop GPU; a single
question after a pause generates faster. About 3 s of the 7.3 s median is the cross-encoder
reranker on the CPU: the price of raising hit@5 from 87% to 95%. Running it on the GPU would need a
CUDA build of PyTorch (about 2.5 GB more) and VRAM that the chat model uses; a smaller reranker is
faster but gives more false refusals (see [decisions](decisions.md)).

<!-- results:latency -->
| Stage | p50 | p95 |
|---|---|---|
| Retrieve (embed, BM25, vector search, rerank) | 3.0 s | 6.1 s |
| of which rerank (CPU) | 3.0 s | 6.1 s |
| First word of the answer | 4.6 s | 8.8 s |
| Generation (streaming the answer) | 4.0 s | 8.8 s |
| Full answer | 7.3 s | 14.0 s |

The app's own path, on the GPU (NVIDIA GeForce RTX 3060 Laptop GPU (6144 MiB)): `qwen3.5:4b-q4_K_M`, reranker `BAAI/bge-reranker-base` on the CPU, up to 768 new tokens. 66 of 78 questions reached the model (the rest were refused by the threshold, which is faster). Before the run: 10% CPU in use, GPU at 80 C.
<!-- /results:latency -->

### Judge validation

A small local judge makes mistakes, so its verdicts need checking. **Status: checked by a second
AI, not by a person.** `gemma4:31b`, a much larger model of another family, marked all 60 answers without
seeing the judge's verdicts (`uv run python -m evals.second_judge`). They agreed on both marks for 48 of 60: on "supported"
for 58, on "correct" for 49.

Most disagreements have one pattern: the reference answer holds more than the question asked. "Which publication does it
supersede?" was answered with the right number, and the second judge missed the full title. By its marks 48 of 63 answers are
correct (76%), by the first judge's 57 (90%). The truth is probably between the two.

A person's labels, if written, go to `evals/judge_labels.jsonl` and take precedence:

```bash
cd api
uv run python -m evals.label_answers
```

It shows 30 answered questions one by one (question, reference answer, passages, answer, but not
the judge's verdict), asks two yes/no questions for each, then recomputes the agreement and the
tables. `--list`, `--show qNNN` and `--label qNNN --faithful yes --correct no` do the same one
answer at a time.

Labels go to `api/evals/judge_labels.jsonl` (not there yet). Each stores a hash
of the answer text it was written for, and agreement only counts labels whose answer is unchanged
in the current report, so regenerating answers cannot silently reuse stale labels.
Without this file, agreement is computed from the second AI model's marks in
[`judge_labels_second_ai.jsonl`](../api/evals/judge_labels_second_ai.jsonl).

## Model benchmark

`evals/benchmark_models.py` runs each model build on the same 30 retrieval-augmented prompts
(the first 30 answerable questions with their retrieved passages): one warm-up request, then
three passes. Tokens per second is Ollama's `eval_count / eval_duration`; time to first token
is measured in the client while streaming; GPU memory and the GPU/CPU split come from
`/api/ps` after warm-up. Quality is the judge's verdict on the first pass. The laptop's GPU
also drives the display, so less than the full 6 GB is free; builds that do not fit spill
layers to the CPU, which the "On GPU" column shows.

Measured with the quiet-machine lock held (no other GPU job), on the RTX 3060 Laptop GPU with 6 GB,
of which the desktop itself uses part. CPU load was checked below 20% before each of the two
benchmark sessions started (a 10-second sample, not stored in the report). The report's top-level
`load_before` (46% CPU) was read after the script had built its own index, so it includes that
work; later runs record CPU load and GPU state per model, before the warm-up.

**Two speeds per model, both describing this laptop rather than the model.** Under continuous
load this GPU reaches 90-93 C and drops to its 210 MHz clock floor (the `gpu_after` fields in
`reports/benchmark.json`; `nvidia-smi` reports thermal and power throttling). *Sustained* is the
median over all runs back to back: what a long session of questions gets. *Cool start*
(`evals/burst_speed.py`, `reports/burst.json`) times only the first five prompts, starting once the GPU is back at its
idle temperature in normal use (about 71-73 C; each model's start and end temperature and clock
are in the report): about what one question gets after a pause. A desktop GPU or a better-cooled
laptop will be faster; the ranking between models is what carries over.

Quality columns use the same judge, with the same family caveat as above: it may favour the Qwen
builds. A timing re-run that produces the same answer reuses the cached verdict; in the latest run
all 153 graded (non-refused) answers were identical to the previous run's, so the quality
columns did not change.

<!-- results:benchmark -->
| Model | Cool start tok/s | Sustained tok/s | First token p50 / p95 | GPU memory | On GPU | Faithful | Correct |
|---|---|---|---|---|---|---|---|
| `qwen3.5:4b-q4_K_M` | 73.5 | 16.8 | 180 / 1548 ms | 3.4 GB | 100.0% | 92.6% | 80.0% |
| `qwen3.5:4b-q8_0` | 26.0 | 12.9 | 1732 / 1972 ms | 3.7 GB | 63.4% | 96.2% | 83.3% |
| `ministral-3:3b-instruct-2512-q4_K_M` | 98.9 | 23.1 | 106 / 656 ms | 3.4 GB | 100.0% | 90.9% | 66.7% |
| `ministral-3:3b-instruct-2512-q8_0` | 35.5 | 18.5 | 139 / 1089 ms | 3.6 GB | 67.3% | 96.0% | 73.3% |
| `llama3.2:3b-instruct-q4_K_M` | 108.3 | 29.8 | 105 / 341 ms | 3.1 GB | 100.0% | 85.2% | 73.3% |
| `llama3.2:3b-instruct-q8_0` | 62.1 | 21.5 | 136 / 750 ms | 4.2 GB | 84.9% | 80.8% | 70.0% |

NVIDIA GeForce RTX 3060 Laptop GPU (6144 MiB); 30 prompts x 3 runs after one warm-up, up to 256 new tokens each. GPU temperature 79-80 C before each model and 91-93 C after the sustained runs (the laptop GPU throttles its clock under sustained load). Cool start: the first 5 prompts, starting at 72-78 C (the idle temperature; clock 997-1845 MHz at the end), about what one question gets after a pause. Sustained: all runs back to back, what a long session gets. Both describe this laptop, not the models.
<!-- /results:benchmark -->

## Limitations

- 63 answerable questions is small: one question moves hit@5 by about 1.6 points. Differences
  of a point or two between setups are within noise.
- The questions were drafted by an AI agent. They and the judge's marks were checked by a second AI
  model, not by a person.
- The chunking, search mode, reranker and refusal threshold were all chosen on the same 63 answerable
  questions they are reported on, so the final numbers are optimistic.
  `reports/selection_cv.json` cross-validates only the pick among the four setups
  (5 folds, 10 shuffles): held-out hit@5 is 0.952, the same as in-sample, because the reranked setup
  wins every fold. Chunk size and reranker were not cross-validated, so a fresh
  question set would likely score lower.
- On the public questions, which chose nothing but the text around a match, the app does much worse:
  they are harder and often need several pages. That is the better guess for new, long reports.
- The model benchmark and the latencies were measured before the model read the text around each match.
- Speeds and latencies describe this laptop, whose GPU throttles under sustained load; reports
  record GPU temperature, clock and CPU load before each timed block.
