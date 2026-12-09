"""Fail (exit 1) if an eval report misses any bound in evals/thresholds.yaml. Run: `make gate`.

In GitHub Actions the result table is also written to the job summary page.
"""

import argparse
import os
import sys
from pathlib import Path

from ask_the_docs.config import get_settings
from ask_the_docs.evals.gate import (
    evaluate_gate,
    format_value,
    load_thresholds,
    passed,
    render_markdown,
)
from ask_the_docs.evals.runner import EvalReport


def main(argv: list[str] | None = None) -> int:
    """Check the report, print a table, and return 0 (pass), 1 (fail) or 2 (no report)."""
    settings = get_settings()
    parser = argparse.ArgumentParser(description="Apply the quality gate to an eval report.")
    parser.add_argument("--report", type=Path, default=settings.eval_reports_dir / "latest.json")
    parser.add_argument("--thresholds", type=Path, default=settings.thresholds_path)
    args = parser.parse_args(argv)

    if not args.report.exists():
        print(f"No report at {args.report}. Run `make eval` first.", file=sys.stderr)
        return 2
    report = EvalReport.model_validate_json(args.report.read_text(encoding="utf-8"))
    checks = evaluate_gate(report, load_thresholds(args.thresholds))

    for c in checks:
        value = format_value(c.metric, c.value)
        note = f"  ({c.note})" if c.note else ""
        print(f"{c.status.upper():5} {c.scope:<16} {c.metric:<20} {value:>7}  {c.bound}{note}")
    ok = passed(checks)
    print(f"\nQuality gate {'PASSED' if ok else 'FAILED'}")

    summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_file:
        with open(summary_file, "a", encoding="utf-8") as fh:
            fh.write(render_markdown(checks, report))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
