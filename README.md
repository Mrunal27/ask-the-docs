# Ask-the-Docs: Sports Rulebook Assistant

A retrieval-augmented generation (RAG) system that answers rules questions about
**soccer, cricket and basketball** with cited sources, plus an **automated eval
suite and CI quality gate** that blocks regressions in retrieval and answer
quality.

> **Status:** 🚧 Phase 2 of 8 done: 66 pinned articles indexed as 1,468 chunks. See [Roadmap](#roadmap).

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
- [ ] 3. RAG pipeline: retrieve, build prompt, generate cited answers
- [ ] 4. API: FastAPI `/ask` and `/health`
- [ ] 5. Golden dataset: 30 → 150+ Q&A pairs
- [ ] 6. Eval suite: retrieval + generation metrics, JSON report
- [ ] 7. CI gate: GitHub Actions blocks PRs below thresholds
- [ ] 8. Experiments: chunk size × top-k comparison