# Ask-the-Docs developer commands. Run `make` or `make help` to list them.
# Recipes only call `uv run` / `echo`, so they behave the same in cmd, PowerShell,
# Git Bash and CI. Recipe lines MUST be indented with a TAB, not spaces.

.DEFAULT_GOAL := help
.PHONY: help install lint format typecheck test check ingest eval

help:
	@echo install    - create .venv and install all dependencies from uv.lock
	@echo lint       - ruff lint + format check (read-only, used by CI)
	@echo format     - auto-fix formatting and safe lint issues
	@echo typecheck  - mypy strict on src and tests
	@echo test       - run unit tests
	@echo check      - lint + typecheck + test (run before every commit)
	@echo ingest     - build the vector store (Phase 2)
	@echo eval       - run the eval suite (Phase 6)

install:
	uv sync

lint:
	uv run ruff check .
	uv run ruff format --check .

format:
	uv run ruff format .
	uv run ruff check --fix .

typecheck:
	uv run mypy src tests

test:
	uv run pytest

check: lint typecheck test

ingest:
	@echo Not implemented yet - arrives in Phase 2
	@exit 1

eval:
	@echo Not implemented yet - arrives in Phase 6
	@exit 1