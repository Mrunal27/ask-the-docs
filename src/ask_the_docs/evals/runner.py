"""Run golden examples through the system, score each one and summarize.

Two modes share the scoring code:
- full: retrieve + generate + judge (needs an API key, costs a few cents)
- retrieval-only: just the retriever (free, offline, fast; used for experiments)

A failing example is recorded with its error instead of aborting the run, so one
API hiccup cannot hide the other results; the report counts errors separately.
"""

import time
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from typing import Protocol

from pydantic import BaseModel, ConfigDict

from ask_the_docs.evals.dataset import Category, GoldenExample
from ask_the_docs.evals.judge import Judge
from ask_the_docs.evals.metrics import hit_at_k, mean, rate, recall_at_k, reciprocal_rank
from ask_the_docs.ingest.corpus import Sport
from ask_the_docs.ingest.store import ScoredChunk
from ask_the_docs.rag.pipeline import Answer


class AnswerService(Protocol):
    """The part of RagPipeline the full eval needs."""

    def ask(self, question: str, sport: Sport | None = None, top_k: int | None = None) -> Answer:
        """Answer one question."""
        ...


class RetrievalService(Protocol):
    """The part of Retriever the retrieval-only eval needs."""

    def retrieve(
        self, question: str, sport: Sport | None = None, top_k: int | None = None
    ) -> list[ScoredChunk]:
        """Return the top chunks for a question."""
        ...


class ExampleResult(BaseModel):
    """Everything measured for one golden example. None means 'not applicable'."""

    model_config = ConfigDict(frozen=True)

    id: str
    category: Category
    question: str
    expected_answerable: bool
    retrieved_doc_ids: list[str] = []
    hit_at_k: bool | None = None  # None for unanswerable examples (nothing to find)
    recall_at_k: float | None = None
    reciprocal_rank: float | None = None
    predicted_answerable: bool | None = None  # None in retrieval-only mode
    answer: str | None = None
    cited_doc_ids: list[str] = []
    abstention_correct: bool | None = None
    correct: bool | None = None
    faithful: bool | None = None  # judged only when the system gave an answer
    hallucinated: bool | None = None
    judge_reason: str | None = None
    latency_ms: int = 0
    error: str | None = None


class Summary(BaseModel):
    """Aggregate metrics over all examples that ran without error."""

    model_config = ConfigDict(frozen=True)

    examples: int
    errors: int
    hit_rate: float | None
    recall_at_k: float | None
    mrr: float | None
    abstention_accuracy: float | None
    correctness: float | None
    faithfulness: float | None
    hallucination_rate: float | None


class EvalReport(BaseModel):
    """One eval run: settings it ran with, the summary, per-category summaries, all rows."""

    metadata: dict[str, str | int | float | bool]
    summary: Summary
    by_category: dict[str, Summary]
    results: list[ExampleResult]


def _retrieval_scores(
    example: GoldenExample, retrieved: Sequence[ScoredChunk]
) -> dict[str, object]:
    doc_ids = [s.chunk.doc_id for s in retrieved]
    scores: dict[str, object] = {"retrieved_doc_ids": doc_ids}
    if example.expected_sources:
        scores["hit_at_k"] = hit_at_k(doc_ids, example.expected_sources, k=len(doc_ids))
        scores["recall_at_k"] = recall_at_k(doc_ids, example.expected_sources, k=len(doc_ids))
        scores["reciprocal_rank"] = reciprocal_rank(doc_ids, example.expected_sources)
    return scores


def evaluate_retrieval(
    example: GoldenExample, retriever: RetrievalService, top_k: int | None = None
) -> ExampleResult:
    """Score retrieval only. No sport filter: cross-sport confusion is part of the test."""
    start = time.perf_counter()
    retrieved = retriever.retrieve(example.question, top_k=top_k)
    return ExampleResult.model_validate(
        _base(example) | _retrieval_scores(example, retrieved) | {"latency_ms": _ms_since(start)}
    )


def evaluate_full(
    example: GoldenExample,
    pipeline: AnswerService,
    judge: Judge,
    top_k: int | None = None,
) -> ExampleResult:
    """Answer the question, then score retrieval, abstention, correctness and faithfulness."""
    start = time.perf_counter()
    answer = pipeline.ask(example.question, top_k=top_k)
    latency = _ms_since(start)  # system latency only; judging is not part of it
    fields = _base(example) | _retrieval_scores(example, answer.retrieved)
    fields |= {
        "predicted_answerable": answer.answerable,
        "answer": answer.answer,
        "cited_doc_ids": list(dict.fromkeys(c.doc_id for c in answer.citations)),
        "abstention_correct": answer.answerable == example.answerable,
        "latency_ms": latency,
    }
    if not answer.answerable:
        # Abstaining is right for unanswerable questions and wrong otherwise; never a hallucination.
        fields |= {"correct": not example.answerable, "hallucinated": False}
    elif not example.answerable:
        # Answering a question the corpus cannot answer means inventing an answer.
        fields |= {"correct": False, "hallucinated": True}
    else:
        verdict = judge.grade(
            example.question, answer.retrieved, answer.answer, example.expected_answer
        )
        fields |= {
            "correct": verdict.correct,
            "faithful": verdict.faithful,
            "hallucinated": not verdict.faithful,
            "judge_reason": verdict.reason,
        }
    return ExampleResult.model_validate(fields)


def run_eval(
    examples: Sequence[GoldenExample],
    evaluate: Callable[[GoldenExample], ExampleResult],
    concurrency: int = 1,
) -> list[ExampleResult]:
    """Evaluate every example (in parallel threads), keeping input order and isolating errors."""

    def safe(example: GoldenExample) -> ExampleResult:
        try:
            return evaluate(example)
        except Exception as exc:  # noqa: BLE001 - record and keep going; reported as an error
            return ExampleResult.model_validate(
                _base(example) | {"error": f"{type(exc).__name__}: {exc}"}
            )

    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        return list(pool.map(safe, examples))


def summarize(results: Iterable[ExampleResult]) -> Summary:
    """Average each metric over the examples it applies to; errored examples are excluded."""
    rows = list(results)
    ok = [r for r in rows if r.error is None]
    answered = [r for r in ok if r.predicted_answerable]
    return Summary(
        examples=len(rows),
        errors=len(rows) - len(ok),
        hit_rate=rate([r.hit_at_k for r in ok if r.hit_at_k is not None]),
        recall_at_k=mean([r.recall_at_k for r in ok if r.recall_at_k is not None]),
        mrr=mean([r.reciprocal_rank for r in ok if r.reciprocal_rank is not None]),
        abstention_accuracy=rate(
            [r.abstention_correct for r in ok if r.abstention_correct is not None]
        ),
        correctness=rate([r.correct for r in ok if r.correct is not None]),
        faithfulness=rate([r.faithful for r in answered if r.faithful is not None]),
        hallucination_rate=rate([r.hallucinated for r in answered if r.hallucinated is not None]),
    )


def build_report(
    results: list[ExampleResult], metadata: dict[str, str | int | float | bool]
) -> EvalReport:
    """Bundle results with overall and per-category summaries."""
    categories = sorted({r.category for r in results})
    return EvalReport(
        metadata=metadata,
        summary=summarize(results),
        by_category={c: summarize(r for r in results if r.category == c) for c in categories},
        results=results,
    )


def _base(example: GoldenExample) -> dict[str, object]:
    return {
        "id": example.id,
        "category": example.category,
        "question": example.question,
        "expected_answerable": example.answerable,
    }


def _ms_since(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)
