# Ask-the-Docs: Sports Rulebook Assistant

[![CI](https://github.com/Mrunal27/ask-the-docs/actions/workflows/ci.yml/badge.svg)](https://github.com/Mrunal27/ask-the-docs/actions/workflows/ci.yml)

A retrieval-augmented generation (RAG) system that answers rules questions about
**soccer, cricket and basketball** with cited sources, plus an **automated eval
suite and CI quality gate** that blocks regressions in retrieval and answer
quality.

> **Status:** 🚧 Phase 7 of 8 done: cited answers via CLI, HTTP API and Docker, an eval suite, and a CI gate that blocks quality regressions. See [Roadmap](#roadmap).

## Why this project

Most RAG demos stop at "it answered my question." This one treats answer quality
as something to **measure and enforce**, the way a test suite enforces
correctness:

- **Golden dataset** of question / expected answer / expected source triples
- **Retrieval metrics:** recall@k, MRR
- **Generation metrics:** faithfulness, correctness, hallucination rate
- **CI gate:** a pull request fails if any metric drops below its threshold

Three sports in one index make retrieval deliberately harder. "Offside" is an
offence in soccer but "off side" is half of the field in cricket, "travel" and
"carry" mean different things in each sport, and some questions have no answer in
the rules at all, so the eval suite also tests **cross-sport confusion** and
**abstention** ("that isn't in the rules").

## Tech stack

| Concern        | Choice                                         |
|----------------|------------------------------------------------|
| Language       | Python 3.12, managed with uv                   |
| API            | FastAPI                                        |
| Vector store   | ChromaDB (local, persistent)                   |
| Embeddings     | sentence-transformers `all-MiniLM-L6-v2` (local, free) |
| Generation     | Claude API (Anthropic SDK)                     |
| Quality        | pytest, ruff, mypy (strict), GitHub Actions    |
| Packaging      | Docker (model and index baked into the image)  |

## Quickstart

Prerequisites: [uv](https://docs.astral.sh/uv/) and GNU make.

```bash
git clone https://github.com/Mrunal27/ask-the-docs.git && cd ask-the-docs
make install                 # create .venv from uv.lock
cp .env.example .env         # then add your ANTHROPIC_API_KEY
make check                   # lint + typecheck + tests
make ingest                  # build the vector index from corpus/ (~1-2 min on CPU)
```

Run `make` to list every command.

## Example

```text
$ make ask Q="Can a batter be out LBW off a no-ball?"

No. In cricket, a batter may not be given out leg before wicket (LBW) off a no-ball;
a batter can only be dismissed off a no-ball by being run out, hitting the ball twice,
or obstructing the field.
  [1] No-ball > Effects > Dismissal  (cricket, similarity 0.65)
      https://en.wikipedia.org/w/index.php?title=No-ball&oldid=1387739919

$ make ask Q="What is the penalty for icing?"

The provided rules don't cover icing...  (not covered by the indexed rules)
```

Answers come back as structured output (`answer`, `answerable`, `cited_sources`), so
citations and abstentions are machine-checkable by the eval suite.

## HTTP API

`make serve` starts the API on http://localhost:8000; interactive docs are at `/docs`.

| Endpoint | Purpose | Errors |
|----------|---------|--------|
| `POST /ask` | `{"question": "...", "sport": "cricket", "top_k": 5}` → answer, `answerable`, citations, `latency_ms` | 422 invalid input · 502 model failed · 503 index missing or model busy (`Retry-After`) |
| `GET /health` | Index size and model names | 503 until `make ingest` has run |

```bash
curl -X POST localhost:8000/ask -H "Content-Type: application/json" \
     -d '{"question": "Can a batter be out LBW off a no-ball?", "sport": "cricket"}'
```

## Golden dataset

[`evals/golden.jsonl`](evals/golden.jsonl) holds 30 hand-checked examples (growing
to 150+): 21 factual (7 per sport), 3 cross-sport, 2 with no sport named, and 4
that the rules don't cover, where the right answer is to abstain. Each answerable
example names the corpus documents that hold the answer and quotes the supporting
text, and a unit test checks that every quote appears in those documents, so the
ground truth can't drift from the corpus.

## Eval suite

```bash
make eval-retrieval   # retrieval metrics only: free, offline, ~20 s
make eval             # + generated answers graded by an LLM judge (needs API key)
make eval ARGS="--limit 5 --category factual"
```

Each run prints a table and writes a JSON report (settings, git commit, every
example's answer and verdict) to `evals/reports/`.

| Metric | Meaning |
|--------|---------|
| hit@k | an expected source document is among the top-k chunks |
| recall@k | share of expected source documents in the top-k |
| MRR | 1 / rank of the first chunk from an expected document |
| abstention accuracy | answered when the corpus covers the question, abstained when it doesn't |
| correctness | answer agrees with the golden answer (LLM judge), or abstained correctly |
| faithfulness | every claim is supported by the retrieved sources (LLM judge) |
| hallucination rate | share of answers with unsupported claims, including answers to unanswerable questions |

The judge (Claude Sonnet) sees exactly the sources the generator (Claude Haiku)
saw, plus the reference answer, and returns structured verdicts with a reason.
Retrieval runs without a sport filter so cross-sport confusion is measured.

Baseline (30 examples, chunk size 1000, top-k 5):

| hit@k | recall@k | MRR | abstention | correctness | faithfulness | hallucination |
|------:|---------:|----:|-----------:|------------:|-------------:|--------------:|
| 100% | 94.9% | 87.0% | 96.7% | 93.3% | 96.0% | 4.0% |

The suite has already earned its keep: it showed a golden label was missing a
valid source, and that the "basketball team size" failure is a generation
problem (the right documents are retrieved, but the fact is only mentioned in
passing and the model abstains), not a retrieval one.

## CI quality gate

Every push and pull request runs [GitHub Actions](.github/workflows/ci.yml):

| Job | Runs on | Fails when |
|-----|---------|------------|
| Lint, typecheck, unit tests | every push and PR | ruff, mypy `--strict` or pytest fails |
| Retrieval eval + gate | every push and PR (free) | hit@k, recall@k or MRR drops below its threshold |
| Full eval + gate | PRs from this repo, manual runs | correctness, faithfulness, abstention or hallucination rate misses its threshold, or any example errors |

Bounds live in [`evals/thresholds.yaml`](evals/thresholds.yaml), a little below the
baseline so normal LLM variance doesn't fail builds, and are raised when a change
improves the system. `make gate` applies them to the latest report locally; in CI
the pass/fail table appears on the run's summary page and the JSON report is
attached as an artifact. The vector index is cached and rebuilt only when the
corpus, ingestion code, settings or dependencies change.

Sanity check of the gate itself: a retrieval run with `top_k=1` drops hit@k to
80.8% and recall@k to 75.0%, and the gate fails.

## Docker

```bash
make docker-build
docker run -p 8000:8000 --env-file .env ask-the-docs
```

The embedding model and vector index are built into the image (the corpus is
pinned, so the build is reproducible). The container needs no volume, makes no
network calls except to the Claude API, runs as a non-root user and reports
readiness through `/health`.

## Configuration

All settings live in [`src/ask_the_docs/config.py`](src/ask_the_docs/config.py)
and can be overridden with environment variables or `.env` (see
[`.env.example`](.env.example)). Invalid values fail fast at startup, and a unit
test keeps `.env.example` in sync with the real defaults.

## Corpus and license

The documents are English Wikipedia articles about the rules of each sport,
**pinned to exact revision IDs** and committed under `corpus/`. Pinning keeps the
golden dataset's ground truth stable, and committing the snapshot means CI never
depends on the network for documents.

Wikipedia text is licensed under
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). Each corpus file
records its source article URL and revision ID for attribution. The corpus
keeps that license; the project's code is licensed separately.

## Roadmap

- [x] 1. Scaffold: config, tooling, quality gate
- [x] 2. Ingestion: snapshot pinned Wikipedia revisions, chunk, embed, store in Chroma
- [x] 3. RAG pipeline: retrieve, build prompt, generate cited answers
- [x] 4. API: FastAPI `/ask` and `/health`
- [x] 5. Golden dataset: 30 → 150+ Q&A pairs
- [x] 6. Eval suite: retrieval + generation metrics, JSON report
- [x] 7. CI gate: GitHub Actions blocks PRs below thresholds
- [ ] 8. Experiments: chunk size × top-k comparison