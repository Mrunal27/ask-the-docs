"""The CI quality gate: compare an eval report with the bounds in evals/thresholds.yaml."""

from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, model_validator

from ask_the_docs.evals.dataset import Category
from ask_the_docs.evals.runner import EvalReport, Summary

Metric = Literal[
    "examples",
    "errors",
    "hit_rate",
    "recall_at_k",
    "mrr",
    "abstention_accuracy",
    "correctness",
    "faithfulness",
    "hallucination_rate",
]
# Only measured when answers are generated; skipped (not failed) in retrieval-only runs.
GENERATION_METRICS: frozenset[Metric] = frozenset(
    {"abstention_accuracy", "correctness", "faithfulness", "hallucination_rate"}
)
Status = Literal["pass", "fail", "skip"]


class Bound(BaseModel):
    """A lower and/or upper limit for one metric (inclusive)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    min: float | None = None
    max: float | None = None

    @model_validator(mode="after")
    def _at_least_one_limit(self) -> Self:
        """A bound with neither limit would silently check nothing."""
        if self.min is None and self.max is None:
            raise ValueError("a bound needs min, max or both")
        return self

    def allows(self, value: float) -> bool:
        """True if ``value`` is within the bound."""
        return (self.min is None or value >= self.min) and (self.max is None or value <= self.max)

    def describe(self) -> str:
        """Human-readable form, e.g. '>= 0.85'."""
        parts = []
        if self.min is not None:
            parts.append(f">= {self.min:g}")
        if self.max is not None:
            parts.append(f"<= {self.max:g}")
        return " and ".join(parts)


class Thresholds(BaseModel):
    """The parsed thresholds file."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    overall: dict[Metric, Bound]
    by_category: dict[Category, dict[Metric, Bound]] = {}


class Check(BaseModel):
    """The outcome of one bound applied to one metric in one scope."""

    model_config = ConfigDict(frozen=True)

    scope: str  # "overall" or a category name
    metric: Metric
    value: float | None
    bound: str
    status: Status
    note: str = ""


def load_thresholds(path: Path) -> Thresholds:
    """Read and validate the thresholds YAML."""
    return Thresholds.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def evaluate_gate(report: EvalReport, thresholds: Thresholds) -> list[Check]:
    """Apply every bound to the report. A metric with no value fails unless it is skipped."""
    retrieval_only = report.metadata.get("mode") == "retrieval-only"
    checks = _check_scope("overall", report.summary, thresholds.overall, retrieval_only)
    for category, bounds in thresholds.by_category.items():
        summary = report.by_category.get(category)
        if summary is None:
            checks += [
                Check(
                    scope=category,
                    metric=metric,
                    value=None,
                    bound=bound.describe(),
                    status="fail",
                    note="category missing from report",
                )
                for metric, bound in bounds.items()
            ]
            continue
        checks += _check_scope(category, summary, bounds, retrieval_only)
    return checks


def passed(checks: list[Check]) -> bool:
    """The gate passes when no check failed."""
    return all(c.status != "fail" for c in checks)


def _check_scope(
    scope: str, summary: Summary, bounds: dict[Metric, Bound], retrieval_only: bool
) -> list[Check]:
    checks = []
    for metric, bound in bounds.items():
        value: float | None = getattr(summary, metric)
        status: Status
        note = ""
        if retrieval_only and metric in GENERATION_METRICS:
            status, note = "skip", "retrieval-only run"
        elif value is None:
            status, note = "fail", "not measured"
        else:
            status = "pass" if bound.allows(value) else "fail"
        checks.append(
            Check(
                scope=scope,
                metric=metric,
                value=value,
                bound=bound.describe(),
                status=status,
                note=note,
            )
        )
    return checks


def format_value(metric: Metric, value: float | None) -> str:
    """Counts as integers, rates as percentages."""
    if value is None:
        return "n/a"
    return str(int(value)) if metric in ("examples", "errors") else f"{value:.1%}"


def render_markdown(checks: list[Check], report: EvalReport) -> str:
    """A table for the GitHub Actions job summary."""
    icon = {"pass": "✅", "fail": "❌", "skip": "⏭️"}
    meta = report.metadata
    lines = [
        f"### Quality gate: {'passed' if passed(checks) else 'FAILED'}",
        "",
        f"Mode `{meta.get('mode')}`, commit `{meta.get('git_commit')}`, "
        f"top_k {meta.get('top_k')}, chunk_size {meta.get('chunk_size')}",
        "",
        "| | scope | metric | value | threshold | note |",
        "|---|---|---|---:|---|---|",
    ]
    lines += [
        f"| {icon[c.status]} | {c.scope} | {c.metric} | {format_value(c.metric, c.value)} "
        f"| {c.bound} | {c.note} |"
        for c in checks
    ]
    return "\n".join(lines) + "\n"
