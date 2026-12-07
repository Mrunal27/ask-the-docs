# Ask-the-Docs: Sports Rulebook Assistant

A retrieval-augmented generation (RAG) system that answers rules questions about
**soccer, cricket and basketball** with cited sources, plus an **automated eval
suite and CI quality gate** that blocks regressions in retrieval and answer
quality.

> **Status:** 🚧 Phase 5 of 8 done: cited answers via CLI and HTTP API, plus a verified golden dataset. See [Roadmap](#roadmap).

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
- [ ] 6. Eval suite: retrieval + generation metrics, JSON report
- [ ] 7. CI gate: GitHub Actions blocks PRs below thresholds
- [ ] 8. Experiments: chunk size × top-k comparison