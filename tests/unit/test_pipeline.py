"""Unit tests for the RAG pipeline (fake embedder, temp store, fake generator)."""

from pathlib import Path

import pytest

from ask_the_docs.ingest.chunker import Chunk
from ask_the_docs.ingest.store import ChunkStore
from ask_the_docs.rag.generator import GeneratedAnswer
from ask_the_docs.rag.pipeline import RagPipeline
from ask_the_docs.rag.retriever import Retriever
from tests.conftest import FakeEmbedder


class FakeGenerator:
    """Returns a canned answer and records the prompt it was given."""

    def __init__(self, answer: GeneratedAnswer) -> None:
        self.answer = answer
        self.prompts: list[tuple[str, str]] = []

    def generate(self, system: str, user: str) -> GeneratedAnswer:
        self.prompts.append((system, user))
        return self.answer


def make_pipeline(tmp_path: Path, embedder: FakeEmbedder, answer: GeneratedAnswer) -> RagPipeline:
    chunks = [
        Chunk(
            chunk_id=f"cricket/lbw#{i}",
            doc_id="cricket/lbw",
            title="Leg before wicket",
            sport="cricket",
            section=f"Leg before wicket > Part {i}",
            source_url="https://example.org/lbw",
            text=f"lbw rule {i}",
        )
        for i in range(4)
    ]
    store = ChunkStore(tmp_path, "test_pipeline", embedder)
    store.rebuild(chunks)
    return RagPipeline(Retriever(embedder, store, top_k=3), FakeGenerator(answer))


def test_citations_resolve_to_retrieved_chunks(tmp_path: Path, fake_embedder: FakeEmbedder) -> None:
    reply = GeneratedAnswer(answerable=True, answer="Out.", cited_sources=[1])
    answer = make_pipeline(tmp_path, fake_embedder, reply).ask("lbw rule 2")
    assert answer.answer == "Out."
    assert len(answer.retrieved) == 3
    [citation] = answer.citations
    assert citation.number == 1
    assert citation.chunk_id == "cricket/lbw#2"  # exact match is retrieved first
    assert citation.source_url == "https://example.org/lbw"


def test_out_of_range_and_duplicate_citations_are_separated(
    tmp_path: Path, fake_embedder: FakeEmbedder
) -> None:
    reply = GeneratedAnswer(answerable=True, answer="Out.", cited_sources=[2, 2, 7, 0])
    answer = make_pipeline(tmp_path, fake_embedder, reply).ask("lbw rule 1")
    assert [c.number for c in answer.citations] == [2]
    assert answer.invalid_citations == [7, 0]


def test_abstention_passes_through(tmp_path: Path, fake_embedder: FakeEmbedder) -> None:
    reply = GeneratedAnswer(answerable=False, answer="Not covered.", cited_sources=[])
    answer = make_pipeline(tmp_path, fake_embedder, reply).ask("What is icing?")
    assert answer.answerable is False
    assert answer.citations == []


def test_prompt_contains_question_and_sources(tmp_path: Path, fake_embedder: FakeEmbedder) -> None:
    reply = GeneratedAnswer(answerable=True, answer="Out.", cited_sources=[1])
    pipeline = make_pipeline(tmp_path, fake_embedder, reply)
    pipeline.ask("lbw rule 0")
    generator = pipeline._generator
    assert isinstance(generator, FakeGenerator)
    [(_, user)] = generator.prompts
    assert "lbw rule 0" in user
    assert user.count("<source id=") == 3


def test_blank_question_is_rejected_before_any_generation(
    tmp_path: Path, fake_embedder: FakeEmbedder
) -> None:
    reply = GeneratedAnswer(answerable=True, answer="x", cited_sources=[])
    with pytest.raises(ValueError):
        make_pipeline(tmp_path, fake_embedder, reply).ask("  ")
