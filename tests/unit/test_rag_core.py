"""Unit tests for the retriever and prompt builder."""

from pathlib import Path

import pytest

from ask_the_docs.ingest.chunker import Chunk
from ask_the_docs.ingest.corpus import Sport
from ask_the_docs.ingest.store import ChunkStore, ScoredChunk
from ask_the_docs.rag.prompt_builder import SYSTEM_PROMPT, build_prompt
from ask_the_docs.rag.retriever import Retriever
from tests.conftest import FakeEmbedder


def chunk(n: int, sport: Sport = "cricket") -> Chunk:
    return Chunk(
        chunk_id=f"{sport}/doc#{n}",
        doc_id=f"{sport}/doc",
        title="Doc",
        sport=sport,
        section="Doc > Rules",
        source_url="https://example.org",
        text=f"rule text {n}",
    )


@pytest.fixture
def retriever(tmp_path: Path, fake_embedder: FakeEmbedder) -> Retriever:
    store = ChunkStore(tmp_path, "test_rag", fake_embedder)
    store.rebuild([chunk(i) for i in range(6)] + [chunk(9, "soccer")])
    return Retriever(fake_embedder, store, top_k=3)


def test_retrieve_returns_exact_match_first(retriever: Retriever) -> None:
    results = retriever.retrieve("rule text 4")
    assert len(results) == 3
    assert results[0].chunk.chunk_id == "cricket/doc#4"


def test_retrieve_top_k_override_and_sport_filter(retriever: Retriever) -> None:
    assert len(retriever.retrieve("anything", top_k=5)) == 5
    assert [r.chunk.sport for r in retriever.retrieve("anything", sport="soccer")] == ["soccer"]


def test_index_size_counts_stored_chunks(retriever: Retriever) -> None:
    assert retriever.index_size() == 7


def test_retrieve_rejects_blank_question(retriever: Retriever) -> None:
    with pytest.raises(ValueError, match="empty"):
        retriever.retrieve("   ")


def test_prompt_numbers_sources_from_one_and_includes_question() -> None:
    sources = [ScoredChunk(chunk=chunk(i), score=0.9) for i in range(2)]
    prompt = build_prompt("Is it out?", sources)
    assert prompt.system == SYSTEM_PROMPT
    assert '<source id="1" sport="cricket"' in prompt.user
    assert '<source id="2"' in prompt.user
    assert '<source id="3"' not in prompt.user
    assert "rule text 1" in prompt.user
    assert prompt.user.endswith("<question>\nIs it out?\n</question>")


def test_prompt_with_no_sources_is_still_valid() -> None:
    prompt = build_prompt("What is icing?", [])
    assert "<sources>\n\n</sources>" in prompt.user
