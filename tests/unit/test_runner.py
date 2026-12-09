"""Unit tests for the eval runner: fake pipeline, retriever and judge (no models, no API)."""

from typing import Any

import pytest

from ask_the_docs.evals.dataset import GoldenExample
from ask_the_docs.evals.judge import Verdict
from ask_the_docs.evals.runner import (
    build_report,
    evaluate_full,
    evaluate_retrieval,
    run_eval,
    summarize,
)
from ask_the_docs.ingest.chunker import Chunk
from ask_the_docs.ingest.corpus import Sport
from ask_the_docs.ingest.store import ScoredChunk
from ask_the_docs.rag.pipeline import Answer, Citation


def scored(doc_id: str, n: int = 0) -> ScoredChunk:
    sport, _ = doc_id.split("/")
    chunk = Chunk(
        chunk_id=f"{doc_id}#{n}",
        doc_id=doc_id,
        title=doc_id,
        sport=sport,
        section=doc_id,
        source_url="https://example.org",
        text="text",
    )
    return ScoredChunk(chunk=chunk, score=0.5)


def example(answerable: bool = True, **overrides: Any) -> GoldenExample:
    row: dict[str, Any] = {
        "id": "cricket-001",
        "category": "factual" if answerable else "unanswerable",
        "sport": "cricket" if answerable else None,
        "question": "Can a batter be out LBW off a no-ball?",
        "answerable": answerable,
        "expected_answer": "No." if answerable else "Not covered.",
        "expected_sources": ["cricket/no-ball"] if answerable else [],
        "evidence": ["quote"] if answerable else [],
    }
    return GoldenExample.model_validate(row | overrides)


RETRIEVED = [scored("soccer/offside"), scored("cricket/no-ball"), scored("cricket/lbw")]


class FakeRetriever:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def retrieve(
        self, question: str, sport: Sport | None = None, top_k: int | None = None
    ) -> list[ScoredChunk]:
        self.calls.append({"sport": sport, "top_k": top_k})
        return RETRIEVED


class FakePipeline:
    def __init__(self, answerable: bool, cited: int = 2) -> None:
        self.answerable = answerable
        self.cited = cited

    def ask(self, question: str, sport: Sport | None = None, top_k: int | None = None) -> Answer:
        s = RETRIEVED[self.cited - 1]
        citation = Citation(
            number=self.cited,
            chunk_id=s.chunk.chunk_id,
            doc_id=s.chunk.doc_id,
            title=s.chunk.title,
            section=s.chunk.section,
            sport=s.chunk.sport,
            source_url=s.chunk.source_url,
            score=s.score,
        )
        return Answer(
            question=question,
            answer="No." if self.answerable else "Not covered.",
            answerable=self.answerable,
            citations=[citation] if self.answerable else [],
            retrieved=RETRIEVED,
            invalid_citations=[],
        )


class FakeJudge:
    def __init__(self, faithful: bool = True, correct: bool = True) -> None:
        self.verdict = Verdict(reason="because", faithful=faithful, correct=correct)
        self.calls = 0

    def grade(
        self, question: str, sources: list[ScoredChunk], answer: str, reference: str
    ) -> Verdict:
        self.calls += 1
        return self.verdict


def test_retrieval_only_scores_without_sport_filter() -> None:
    retriever = FakeRetriever()
    result = evaluate_retrieval(example(), retriever, top_k=3)
    assert retriever.calls == [{"sport": None, "top_k": 3}]
    assert result.hit_at_k is True
    assert result.recall_at_k == 1.0
    assert result.reciprocal_rank == 0.5
    assert result.predicted_answerable is None


def test_answered_correctly_and_faithfully() -> None:
    judge = FakeJudge()
    result = evaluate_full(example(), FakePipeline(answerable=True), judge)
    assert judge.calls == 1
    assert result.cited_doc_ids == ["cricket/no-ball"]
    assert (result.abstention_correct, result.correct, result.faithful) == (True, True, True)
    assert result.hallucinated is False


def test_unfaithful_answer_counts_as_hallucination() -> None:
    result = evaluate_full(example(), FakePipeline(True), FakeJudge(faithful=False))
    assert result.hallucinated is True
    assert result.judge_reason == "because"


@pytest.mark.parametrize(
    ("gold_answerable", "predicted", "correct", "hallucinated"),
    [
        (False, False, True, False),  # rightly abstained
        (True, False, False, False),  # wrongly abstained: a miss, not a hallucination
        (False, True, False, True),  # answered the unanswerable: a hallucination
    ],
)
def test_abstention_cases_skip_the_judge(
    gold_answerable: bool, predicted: bool, correct: bool, hallucinated: bool
) -> None:
    judge = FakeJudge()
    result = evaluate_full(example(gold_answerable), FakePipeline(predicted), judge)
    assert judge.calls == 0
    assert result.abstention_correct is (gold_answerable == predicted)
    assert (result.correct, result.hallucinated, result.faithful) == (correct, hallucinated, None)


def test_run_eval_isolates_errors_and_keeps_order() -> None:
    examples = [example(id="cricket-001"), example(id="cricket-002"), example(id="cricket-003")]

    def evaluate(ex: GoldenExample) -> Any:
        if ex.id == "cricket-002":
            raise RuntimeError("API down")
        return evaluate_retrieval(ex, FakeRetriever())

    results = run_eval(examples, evaluate, concurrency=3)
    assert [r.id for r in results] == ["cricket-001", "cricket-002", "cricket-003"]
    assert results[1].error == "RuntimeError: API down"
    assert summarize(results).errors == 1
    assert summarize(results).recall_at_k == 1.0  # errored row excluded


def test_summary_and_report_by_category() -> None:
    results = [
        evaluate_full(example(), FakePipeline(True), FakeJudge(correct=False)),
        evaluate_full(example(False, id="none-001"), FakePipeline(True), FakeJudge()),
        evaluate_full(example(False, id="none-002"), FakePipeline(False), FakeJudge()),
    ]
    report = build_report(results, {"mode": "full"})
    s = report.summary
    assert s.examples == 3
    assert s.correctness == pytest.approx(1 / 3)
    assert s.abstention_accuracy == pytest.approx(2 / 3)
    assert s.faithfulness == 1.0  # only the judged answer counts
    assert s.hallucination_rate == 0.5  # 1 of 2 answered examples was invented
    assert s.recall_at_k == 1.0  # unanswerable rows have no recall
    assert set(report.by_category) == {"factual", "unanswerable"}
    assert report.by_category["unanswerable"].correctness == 0.5
