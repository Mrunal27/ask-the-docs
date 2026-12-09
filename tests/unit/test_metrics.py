"""Unit tests for the pure eval metrics."""

import pytest

from ask_the_docs.evals.metrics import hit_at_k, mean, rate, recall_at_k, reciprocal_rank

RETRIEVED = ["soccer/offside", "cricket/lbw", "soccer/offside", "cricket/no-ball"]


@pytest.mark.parametrize(
    ("expected", "k", "recall"),
    [
        (["cricket/lbw"], 4, 1.0),
        (["cricket/lbw"], 1, 0.0),  # outside the top 1
        (["cricket/lbw", "cricket/no-ball"], 2, 0.5),
        (["cricket/lbw", "cricket/lbw"], 4, 1.0),  # duplicates in expected don't count twice
        (["basketball/jump-ball"], 4, 0.0),
    ],
)
def test_recall_at_k(expected: list[str], k: int, recall: float) -> None:
    assert recall_at_k(RETRIEVED, expected, k) == recall


def test_recall_needs_expected_docs() -> None:
    with pytest.raises(ValueError, match="undefined"):
        recall_at_k(RETRIEVED, [], 3)


@pytest.mark.parametrize(
    ("expected", "rr"),
    [
        (["soccer/offside"], 1.0),
        (["cricket/lbw"], 0.5),
        (["cricket/no-ball", "cricket/lbw"], 0.5),  # first relevant hit wins
        (["cricket/no-ball"], 0.25),
        (["basketball/jump-ball"], 0.0),
    ],
)
def test_reciprocal_rank(expected: list[str], rr: float) -> None:
    assert reciprocal_rank(RETRIEVED, expected) == rr


def test_mean_and_rate_return_none_when_not_applicable() -> None:
    assert mean([]) is None
    assert rate([]) is None
    assert mean([0.5, 1.0]) == 0.75
    assert rate([True, False, True, True]) == 0.75


def test_hit_at_k_needs_only_one_expected_doc() -> None:
    assert hit_at_k(RETRIEVED, ["cricket/no-ball", "basketball/jump-ball"], 4) is True
    assert hit_at_k(RETRIEVED, ["cricket/no-ball"], 3) is False
    assert hit_at_k(RETRIEVED, ["basketball/jump-ball"], 4) is False
