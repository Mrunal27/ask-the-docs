"""Unit tests for ask_the_docs.ingest.store (fake embedder, temp directory)."""

from pathlib import Path

import pytest

from ask_the_docs.ingest.chunker import Chunk
from ask_the_docs.ingest.store import ChunkStore
from tests.conftest import FakeEmbedder

COLLECTION = "test_chunks"


def make_chunks(n: int) -> list[Chunk]:
    return [
        Chunk(
            chunk_id=f"cricket/lbw#{i}",
            doc_id="cricket/lbw",
            title="LBW",
            sport="cricket",
            section="LBW > Definition",
            source_url="https://example.org/lbw",
            text=f"chunk {i}",
        )
        for i in range(n)
    ]


@pytest.fixture
def store(tmp_path: Path, fake_embedder: FakeEmbedder) -> ChunkStore:
    return ChunkStore(tmp_path, COLLECTION, fake_embedder)


def test_rebuild_stores_every_chunk(store: ChunkStore) -> None:
    assert store.rebuild(make_chunks(5)) == 5


def test_rebuild_replaces_and_leaves_no_orphans(store: ChunkStore) -> None:
    store.rebuild(make_chunks(5))
    assert store.rebuild(make_chunks(3)) == 3
    with pytest.raises(KeyError):
        store.get("cricket/lbw#4")


def test_get_round_trips_the_chunk(store: ChunkStore) -> None:
    chunks = make_chunks(3)
    store.rebuild(chunks)
    assert store.get("cricket/lbw#1") == chunks[1]


def test_data_persists_across_store_instances(tmp_path: Path, fake_embedder: FakeEmbedder) -> None:
    ChunkStore(tmp_path, COLLECTION, fake_embedder).rebuild(make_chunks(4))
    assert ChunkStore(tmp_path, COLLECTION, fake_embedder).count() == 4


def test_search_finds_exact_match_first(store: ChunkStore, fake_embedder: FakeEmbedder) -> None:
    chunks = make_chunks(5)
    store.rebuild(chunks)
    [query] = fake_embedder.embed([chunks[2].text])
    results = store.search(query, top_k=3)
    assert len(results) == 3
    assert results[0].chunk == chunks[2]
    assert results[0].score > 0.999
    assert [r.score for r in results] == sorted((r.score for r in results), reverse=True)


def test_search_filters_by_sport(store: ChunkStore, fake_embedder: FakeEmbedder) -> None:
    soccer = make_chunks(1)[0].model_copy(
        update={"chunk_id": "soccer/x#0", "sport": "soccer", "text": "soccer chunk"}
    )
    store.rebuild([*make_chunks(3), soccer])
    [query] = fake_embedder.embed(["anything"])
    results = store.search(query, top_k=10, sport="soccer")
    assert [r.chunk.chunk_id for r in results] == ["soccer/x#0"]


def test_embeds_all_chunks_in_one_call(store: ChunkStore, fake_embedder: FakeEmbedder) -> None:
    store.rebuild(make_chunks(10))
    assert fake_embedder.calls == 1
