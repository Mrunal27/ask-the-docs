# Ask-the-Docs developer commands. Run `make` or `make help` to list them.
# Recipes only call `uv run` / `echo`, so they behave the same in cmd, PowerShell,
# Git Bash and CI. Recipe lines MUST be indented with a TAB, not spaces.

.DEFAULT_GOAL := help
.PHONY: help install lint format typecheck test test-integration check corpus ingest ask serve eval eval-retrieval gate docker-build

help:
	@echo install    - create .venv and install all dependencies from uv.lock
	@echo lint       - ruff lint + format check (read-only, used by CI)
	@echo format     - auto-fix formatting and safe lint issues
	@echo typecheck  - mypy strict on src, tests and scripts
	@echo test       - run unit tests (fast, offline)
	@echo test-integration - tests that load real models (slow, first run downloads)
	@echo check      - lint + typecheck + test (run before every commit)
	@echo corpus     - snapshot pinned Wikipedia revisions into corpus/ (network)
	@echo ingest     - chunk, embed and index corpus/ into Chroma (no document downloads)
	@echo ask        - ask one question, e.g. make ask Q="Is a batter out LBW off a no-ball?"
	@echo serve      - start the API at http://localhost:8000 (docs at /docs)
	@echo eval       - full eval: retrieval + answers + LLM judge (needs API key; ARGS="--limit 5")
	@echo eval-retrieval - retrieval-only eval: free, no API key
	@echo gate       - fail if the latest eval report misses evals/thresholds.yaml
	@echo docker-build - build the API image (bakes in the model and index)

install:
	uv sync

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

typecheck:
	uv run mypy src tests scripts

test:
	uv run pytest

test-integration:
	uv run pytest -m integration

check: lint typecheck test

corpus:
	uv run python scripts/build_corpus.py

ingest:
	uv run python scripts/ingest.py

ask:
	uv run python scripts/ask.py "$(Q)"

serve:
	uv run uvicorn ask_the_docs.api.main:create_app --factory --reload

eval:
	uv run python scripts/run_eval.py $(ARGS)

eval-retrieval:
	uv run python scripts/run_eval.py --retrieval-only $(ARGS)

gate:
	uv run python scripts/check_gate.py $(ARGS)

docker-build:
	docker build -t ask-the-docs .
