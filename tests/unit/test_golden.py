"""Tests for the golden dataset: the loader's rules and the committed file's ground truth."""

import json
import re
from collections import Counter
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from ask_the_docs.evals.dataset import GoldenDatasetError, GoldenExample, load_golden
from ask_the_docs.ingest.corpus import load_corpus

ROOT = Path(__file__).parents[2]
GOLDEN = ROOT / "evals" / "golden.jsonl"
CORPUS = ROOT / "corpus"
MIN_EXAMPLES = 30


def _normalize(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


@cache
def _corpus_text() -> dict[str, str]:
    return {doc.doc_id: _normalize(doc.text) for doc in load_corpus(CORPUS)}


def _row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "id": "cricket-999",
        "category": "factual",
        "sport": "cricket",
        "question": "How many balls in an over?",
        "answerable": True,
        "expected_answer": "Six.",
        "expected_sources": ["cricket/over-cricket"],
        "evidence": ["six legal deliveries"],
    }
    return row | overrides


# --- loader rules ---------------------------------------------------------


def test_valid_row_parses() -> None:
    assert GoldenExample.model_validate(_row()).sport == "cricket"


@pytest.mark.parametrize(
    "overrides",
    [
        {"expected_sources": []},
        {"evidence": []},
        {"answerable": False},  # unanswerable but still lists sources
        {"category": "unanswerable"},  # category contradicts answerable=true
        {"category": "trivia"},
        {"id": "Cricket 1"},
        {"surprise": "field"},
    ],
)
def test_invalid_rows_are_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        GoldenExample.model_validate(_row(**overrides))


def test_unanswerable_row_without_truth_parses() -> None:
    row = _row(
        category="unanswerable", sport=None, answerable=False, expected_sources=[], evidence=[]
    )
    assert GoldenExample.model_validate(row).answerable is False


def test_load_rejects_duplicate_ids(tmp_path: Path) -> None:
    path = tmp_path / "golden.jsonl"
    path.write_text(f"{json.dumps(_row())}\n\n{json.dumps(_row())}\n", encoding="utf-8")
    with pytest.raises(GoldenDatasetError, match=":3: duplicate id"):
        load_golden(path)


def test_load_reports_bad_line_number(tmp_path: Path) -> None:
    path = tmp_path / "golden.jsonl"
    path.write_text(f"{json.dumps(_row())}\n{{not json\n", encoding="utf-8")
    with pytest.raises(GoldenDatasetError, match=":2:"):
        load_golden(path)


# --- the committed dataset --------------------------------------------------

EXAMPLES = load_golden(GOLDEN)


def test_dataset_size_and_mix() -> None:
    categories = Counter(ex.category for ex in EXAMPLES)
    assert len(EXAMPLES) >= MIN_EXAMPLES
    assert set(categories) == {"factual", "cross_sport", "ambiguous_sport", "unanswerable"}
    assert {ex.sport for ex in EXAMPLES if ex.category == "factual"} == {
        "soccer",
        "cricket",
        "basketball",
    }


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda ex: ex.id)
def test_expected_sources_exist(example: GoldenExample) -> None:
    missing = set(example.expected_sources) - _corpus_text().keys()
    assert not missing, f"unknown doc_ids: {sorted(missing)}"


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda ex: ex.id)
def test_evidence_is_quoted_from_an_expected_source(example: GoldenExample) -> None:
    corpus = _corpus_text()
    for quote in example.evidence:
        needle = _normalize(quote)
        assert any(needle in corpus.get(doc_id, "") for doc_id in example.expected_sources), (
            f"evidence not found verbatim in {example.expected_sources}: {quote!r}"
        )


@pytest.mark.parametrize("example", EXAMPLES, ids=lambda ex: ex.id)
def test_sport_matches_sources(example: GoldenExample) -> None:
    if example.sport is None or example.category == "ambiguous_sport":
        return
    assert all(doc_id.startswith(f"{example.sport}/") for doc_id in example.expected_sources)
