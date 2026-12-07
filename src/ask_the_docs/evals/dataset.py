"""The golden dataset: hand-checked questions with expected answers and sources.

Each line of ``evals/golden.jsonl`` is one ``GoldenExample``. Answerable examples
name the corpus documents that contain the answer and quote the supporting text
verbatim, so a unit test can prove the ground truth really is in the corpus.
"""

from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from ask_the_docs.ingest.corpus import Sport

Category = Literal["factual", "cross_sport", "ambiguous_sport", "unanswerable"]


class GoldenExample(BaseModel):
    """One question with its expected behaviour and ground-truth evidence."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^[a-z]+-\d{3}$")  # e.g. "soccer-001"
    category: Category
    sport: Sport | None  # None when the question does not name a sport
    question: str = Field(min_length=1)
    answerable: bool
    expected_answer: str = Field(min_length=1)
    expected_sources: list[str]  # doc_ids such as "cricket/no-ball"
    evidence: list[str]  # verbatim quotes from the expected sources

    @model_validator(mode="after")
    def _ground_truth_matches_answerability(self) -> Self:
        """Answerable examples need sources and evidence; unanswerable ones have neither."""
        has_truth = bool(self.expected_sources) and bool(self.evidence)
        if self.answerable and not has_truth:
            raise ValueError(f"{self.id}: answerable examples need expected_sources and evidence")
        if not self.answerable and (self.expected_sources or self.evidence):
            raise ValueError(f"{self.id}: unanswerable examples must not list sources or evidence")
        if (self.category == "unanswerable") == self.answerable:
            raise ValueError(f"{self.id}: category 'unanswerable' must match answerable=false")
        return self


class GoldenDatasetError(ValueError):
    """The golden file is malformed; the message names the offending line."""


def load_golden(path: Path) -> list[GoldenExample]:
    """Load and validate every example; blank lines are skipped, ids must be unique."""
    examples: list[GoldenExample] = []
    seen: set[str] = set()
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            example = GoldenExample.model_validate_json(line)
        except ValidationError as exc:
            raise GoldenDatasetError(f"{path}:{line_no}: {exc}") from exc
        if example.id in seen:
            raise GoldenDatasetError(f"{path}:{line_no}: duplicate id {example.id!r}")
        seen.add(example.id)
        examples.append(example)
    return examples
