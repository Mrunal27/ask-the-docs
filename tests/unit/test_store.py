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


def test_embeds_all_chunks_in_one_call(store: ChunkStore, fake_embedder: FakeEmbedder) -> None:
    store.rebuild(make_chunks(10))
    assert fake_embedder.calls == 1
