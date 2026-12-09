"""Run the eval suite over the golden dataset. Run with `make eval` or `make eval-retrieval`.

Writes a JSON report to evals/reports/<timestamp>.json and evals/reports/latest.json,
then prints a summary table, per-category metrics and every failing example.

Examples:
    uv run python scripts/run_eval.py                  # full: retrieval + answers + judge
    uv run python scripts/run_eval.py --retrieval-only # free and offline
    uv run python scripts/run_eval.py --limit 5        # quick smoke run
"""

import argparse
import functools
import logging
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import get_args

from ask_the_docs.config import Settings, get_settings
from ask_the_docs.evals.dataset import Category, load_golden
from ask_the_docs.evals.judge import ClaudeJudge
from ask_the_docs.evals.runner import (
    EvalReport,
    ExampleResult,
    Summary,
    build_report,
    evaluate_full,
    evaluate_retrieval,
    run_eval,
)
from ask_the_docs.rag.pipeline import anthropic_client, build_pipeline, build_retriever

METRICS: list[tuple[str, str]] = [
    ("hit_rate", "hit@k"),
    ("recall_at_k", "recall@k"),
    ("mrr", "MRR"),
    ("abstention_accuracy", "abstention acc."),
    ("correctness", "correctness"),
    ("faithfulness", "faithfulness"),
    ("hallucination_rate", "hallucination rate"),
]


def main(argv: list[str] | None = None) -> int:
    """Parse arguments, run the suite, write the report and print results."""
    parser = argparse.ArgumentParser(description="Evaluate the RAG system on the golden set.")
    parser.add_argument("--retrieval-only", action="store_true", help="skip generation + judge")
    parser.add_argument("--top-k", type=int, help="chunks to retrieve (default: TOP_K)")
    parser.add_argument("--limit", type=int, help="only run the first N examples")
    parser.add_argument("--category", choices=get_args(Category), help="only one category")
    parser.add_argument("--output", type=Path, help="report path (default: timestamped)")
    args = parser.parse_args(argv)

    settings = get_settings()
    logging.basicConfig(level=logging.WARNING)
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    os.environ.setdefault("HF_HUB_VERBOSITY", "error")
    has_key = settings.anthropic_api_key is not None or "ANTHROPIC_API_KEY" in os.environ
    if not args.retrieval_only and not has_key:
        print("Set ANTHROPIC_API_KEY (or use --retrieval-only).", file=sys.stderr)
        return 2

    examples = load_golden(settings.golden_path)
    if args.category:
        examples = [ex for ex in examples if ex.category == args.category]
    examples = examples[: args.limit]
    top_k = args.top_k or settings.top_k

    if args.retrieval_only:
        retriever = build_retriever(settings)
        evaluate = functools.partial(evaluate_retrieval, retriever=retriever, top_k=top_k)
    else:
        judge = ClaudeJudge(
            anthropic_client(settings),
            model=settings.judge_model,
            max_tokens=settings.judge_max_tokens,
            effort=settings.judge_effort,
        )
        evaluate = functools.partial(
            evaluate_full, pipeline=build_pipeline(settings), judge=judge, top_k=top_k
        )

    mode = "retrieval-only" if args.retrieval_only else "full"
    print(f"Evaluating {len(examples)} examples ({mode}, top_k={top_k})...", file=sys.stderr)
    results = run_eval(examples, evaluate, concurrency=settings.eval_concurrency)
    report = build_report(results, _metadata(settings, mode, top_k))

    path = args.output or settings.eval_reports_dir / f"{_stamp()}-{mode}.json"
    _write(report, path)
    _write(report, settings.eval_reports_dir / "latest.json")
    _print_report(report)
    print(f"\nReport: {path}")
    return 1 if report.summary.errors else 0


def _metadata(settings: Settings, mode: str, top_k: int) -> dict[str, str | int | float | bool]:
    meta: dict[str, str | int | float | bool] = {
        "timestamp": datetime.now(UTC).isoformat(timespec="seconds"),
        "mode": mode,
        "git_commit": _git_commit(),
        "embedding_model": settings.embedding_model,
        "chunk_size": settings.chunk_size,
        "chunk_overlap": settings.chunk_overlap,
        "top_k": top_k,
    }
    if mode == "full":
        meta |= {
            "generation_model": settings.generation_model,
            "generation_effort": settings.generation_effort,
            "judge_model": settings.judge_model,
            "judge_effort": settings.judge_effort,
        }
    return meta


def _git_commit() -> str:
    try:
        out = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=True
        )
    except (OSError, subprocess.CalledProcessError):
        return "unknown"
    return out.stdout.strip()


def _stamp() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")


def _write(report: EvalReport, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(report.model_dump_json(indent=2), encoding="utf-8")


def _pct(value: float | None) -> str:
    return "  n/a" if value is None else f"{value:6.1%}"


def _print_report(report: EvalReport) -> None:
    columns = ["overall", *report.by_category]
    summaries: list[Summary] = [report.summary, *report.by_category.values()]
    width = max(len(c) for c in columns) + 2
    print("\n" + "metric".ljust(20) + "".join(c.rjust(width) for c in columns))
    for field, label in METRICS:
        cells = "".join(_pct(getattr(s, field)).rjust(width) for s in summaries)
        print(label.ljust(20) + cells)
    print("examples".ljust(20) + "".join(str(s.examples).rjust(width) for s in summaries))
    print("errors".ljust(20) + "".join(str(s.errors).rjust(width) for s in summaries))

    failures = [r for r in report.results if _failed(r)]
    if failures:
        print(f"\nFailing examples ({len(failures)}):")
    for r in failures:
        print(f"- {r.id}: {r.question}")
        print(f"    {_why(r)}")


def _failed(r: ExampleResult) -> bool:
    return (
        r.error is not None or r.correct is False or r.hallucinated is True or r.hit_at_k is False
    )


def _why(r: ExampleResult) -> str:
    if r.error:
        return f"error: {r.error}"
    parts = []
    if r.hit_at_k is False:
        parts.append(f"no expected source retrieved (got {sorted(set(r.retrieved_doc_ids))})")
    if r.abstention_correct is False:
        parts.append("abstained" if not r.predicted_answerable else "answered; should abstain")
    elif r.correct is False:
        parts.append("incorrect")
    if r.hallucinated:
        parts.append("hallucinated")
    if r.judge_reason and (r.correct is False or r.hallucinated):
        parts.append(f"judge: {r.judge_reason}")
    return "; ".join(parts)


if __name__ == "__main__":
    sys.exit(main())
