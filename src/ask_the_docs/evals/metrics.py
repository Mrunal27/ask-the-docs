"""Pure scoring functions for the eval suite: no I/O, no models, easy to test.

Retrieval is scored at document level: a chunk counts as relevant when it comes
from one of the example's expected source documents.
"""

from collections.abc import Sequence


def recall_at_k(retrieved_doc_ids: Sequence[str], expected: Sequence[str], k: int) -> float:
    """Fraction of expected documents that appear among the first ``k`` retrieved chunks."""
    if not expected:
        raise ValueError("recall is undefined without expected documents")
    top = set(retrieved_doc_ids[:k])
    return sum(doc_id in top for doc_id in set(expected)) / len(set(expected))


def hit_at_k(retrieved_doc_ids: Sequence[str], expected: Sequence[str], k: int) -> bool:
    """True if any expected document appears among the first ``k`` retrieved chunks.

    Kinder than recall when expected sources are alternatives (each one answers the
    question on its own); recall still matters when an answer needs several documents.
    """
    return not set(retrieved_doc_ids[:k]).isdisjoint(expected)


def reciprocal_rank(retrieved_doc_ids: Sequence[str], expected: Sequence[str]) -> float:
    """1/rank of the first chunk from an expected document; 0.0 if none was retrieved."""
    wanted = set(expected)
    for rank, doc_id in enumerate(retrieved_doc_ids, start=1):
        if doc_id in wanted:
            return 1.0 / rank
    return 0.0


def mean(values: Sequence[float]) -> float | None:
    """Average of ``values``, or None when there is nothing to average (metric not applicable)."""
    return sum(values) / len(values) if values else None


def rate(flags: Sequence[bool]) -> float | None:
    """Share of True values, or None for an empty sequence."""
    return mean([1.0 if flag else 0.0 for flag in flags])
