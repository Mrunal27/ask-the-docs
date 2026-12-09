"""Unit tests for the CI quality gate."""

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from ask_the_docs.evals.gate import (
    Bound,
    Thresholds,
    evaluate_gate,
    load_thresholds,
    passed,
    render_markdown,
)
from ask_the_docs.evals.runner import EvalReport, Summary

ROOT = Path(__file__).parents[2]


def summary(**overrides: Any) -> Summary:
    values: dict[str, Any] = {
        "examples": 30,
        "errors": 0,
        "hit_rate": 1.0,
        "recall_at_k": 0.95,
        "mrr": 0.87,
        "abstention_accuracy": 0.97,
        "correctness": 0.93,
        "faithfulness": 0.96,
        "hallucination_rate": 0.04,
    }
    return Summary.model_validate(values | overrides)


def report(mode: str = "full", **overrides: Any) -> EvalReport:
    return EvalReport(
        metadata={"mode": mode, "git_commit": "abc123", "top_k": 5, "chunk_size": 1000},
        summary=summary(**overrides),
        by_category={"unanswerable": summary(correctness=1.0)},
        results=[],
    )


THRESHOLDS = Thresholds.model_validate(
    {
        "overall": {
            "errors": {"max": 0},
            "recall_at_k": {"min": 0.9},
            "correctness": {"min": 0.85},
            "hallucination_rate": {"max": 0.1},
        },
        "by_category": {"unanswerable": {"correctness": {"min": 0.75}}},
    }
)


def statuses(rep: EvalReport, thresholds: Thresholds = THRESHOLDS) -> dict[str, str]:
    return {f"{c.scope}.{c.metric}": c.status for c in evaluate_gate(rep, thresholds)}


def test_baseline_passes() -> None:
    checks = evaluate_gate(report(), THRESHOLDS)
    assert passed(checks)
    assert len(checks) == 5


@pytest.mark.parametrize(
    ("overrides", "failing"),
    [
        ({"recall_at_k": 0.89}, "overall.recall_at_k"),
        ({"hallucination_rate": 0.11}, "overall.hallucination_rate"),
        ({"errors": 1}, "overall.errors"),
        ({"correctness": None}, "overall.correctness"),  # not measured in a full run = fail
    ],
)
def test_metric_outside_bound_fails(overrides: dict[str, Any], failing: str) -> None:
    result = statuses(report(**overrides))
    assert result[failing] == "fail"
    assert [k for k, v in result.items() if v == "fail"] == [failing]


def test_bounds_are_inclusive() -> None:
    assert passed(evaluate_gate(report(recall_at_k=0.9, hallucination_rate=0.1), THRESHOLDS))


def test_retrieval_only_skips_generation_metrics() -> None:
    rep = report(
        "retrieval-only",
        abstention_accuracy=None,
        correctness=None,
        faithfulness=None,
        hallucination_rate=None,
    )
    result = statuses(rep)
    assert result["overall.correctness"] == "skip"
    assert result["unanswerable.correctness"] == "skip"
    assert result["overall.recall_at_k"] == "pass"
    assert passed(evaluate_gate(rep, THRESHOLDS))


def test_missing_category_fails() -> None:
    rep = report().model_copy(update={"by_category": {}})
    checks = evaluate_gate(rep, THRESHOLDS)
    [missing] = [c for c in checks if c.scope == "unanswerable"]
    assert (missing.status, missing.note) == ("fail", "category missing from report")


def test_bound_needs_a_limit_and_unknown_metrics_are_rejected() -> None:
    with pytest.raises(ValidationError):
        Bound()
    with pytest.raises(ValidationError):
        Thresholds.model_validate({"overall": {"vibes": {"min": 1}}})


def test_markdown_summary_marks_failures() -> None:
    md = render_markdown(evaluate_gate(report(recall_at_k=0.5), THRESHOLDS), report())
    assert "Quality gate: FAILED" in md
    assert "| ❌ | overall | recall_at_k | 50.0% | >= 0.9 |" in md
    assert "| ✅ | overall | errors | 0 | <= 0 |" in md


def test_committed_thresholds_file_is_valid_and_baseline_passes() -> None:
    thresholds = load_thresholds(ROOT / "evals" / "thresholds.yaml")
    assert "hallucination_rate" in thresholds.overall
    rep = report().model_copy(
        update={"by_category": {c: summary() for c in ("unanswerable", "cross_sport")}}
    )
    assert passed(evaluate_gate(rep, thresholds))
