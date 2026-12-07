"""Ask one rules question from the command line. Run with `make ask Q="..."`.

Example:
    uv run python scripts/ask.py "Can a batter be out LBW off a no-ball?" --sport cricket
"""

import argparse
import logging
import os
import sys
from typing import get_args

from chromadb.errors import NotFoundError

from ask_the_docs.config import get_settings
from ask_the_docs.ingest.corpus import Sport
from ask_the_docs.rag.generator import GenerationError
from ask_the_docs.rag.pipeline import build_pipeline


def main(argv: list[str] | None = None) -> int:
    """Parse arguments, answer the question, print answer and sources."""
    parser = argparse.ArgumentParser(description="Ask the sports rulebook assistant.")
    parser.add_argument("question")
    parser.add_argument("--sport", choices=get_args(Sport), help="only search one sport")
    parser.add_argument("--top-k", type=int, help="number of chunks to retrieve")
    args = parser.parse_args(argv)

    settings = get_settings()
    logging.basicConfig(level=logging.WARNING)
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_VERBOSITY", "error")  # hide Hub rate-limit notices
    if settings.anthropic_api_key is None and "ANTHROPIC_API_KEY" not in os.environ:
        print("Set ANTHROPIC_API_KEY in .env first (see .env.example).", file=sys.stderr)
        return 2

    try:
        answer = build_pipeline(settings).ask(args.question, sport=args.sport, top_k=args.top_k)
    except NotFoundError:
        print("No index found. Run `make ingest` first.", file=sys.stderr)
        return 2
    except GenerationError as exc:
        print(f"Generation failed: {exc}", file=sys.stderr)
        return 1

    status = "" if answer.answerable else "  (not covered by the indexed rules)"
    print(f"\n{answer.answer}{status}\n")
    for c in answer.citations:
        print(f"  [{c.number}] {c.section}  ({c.sport}, similarity {c.score:.2f})")
        print(f"      {c.source_url}")
    if answer.invalid_citations:
        print(f"\n  Warning: model cited unknown sources {answer.invalid_citations}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
