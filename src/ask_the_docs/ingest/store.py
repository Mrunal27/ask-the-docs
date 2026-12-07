"""Persist chunks and their embeddings in a local ChromaDB collection."""

from contextlib import suppress
from pathlib import Path

import chromadb
import numpy as np
from chromadb.config import Settings as ChromaSettings
from chromadb.errors import NotFoundError
from pydantic import BaseModel, ConfigDict

from ask_the_docs.ingest.chunker import Chunk
from ask_the_docs.ingest.corpus import Sport
from ask_the_docs.ingest.embedder import Embedder


class ScoredChunk(BaseModel):
    """A chunk returned by a search, with its cosine similarity to the query."""

    model_config = ConfigDict(frozen=True)

    chunk: Chunk
    score: float  # cosine similarity: 1.0 = same direction, 0.0 = unrelated


class ChunkStore:
    """A Chroma collection of chunks; ``rebuild`` replaces its contents entirely.

    Rebuilding (delete + recreate) instead of upserting by chunk ID avoids orphans:
    re-chunking with a larger chunk size yields fewer IDs per document, and an
    upsert would leave the old higher-numbered chunks behind.
    """

    def __init__(self, persist_dir: Path, collection_name: str, embedder: Embedder) -> None:
        """Open (or create) the on-disk database; collections are made by ``rebuild``."""
        self._client = chromadb.PersistentClient(
            path=str(persist_dir), settings=ChromaSettings(anonymized_telemetry=False)
        )
        self._name = collection_name
        self._embedder = embedder

    def rebuild(self, chunks: list[Chunk]) -> int:
        """Replace the collection with exactly these chunks; return the stored count."""
        with suppress(NotFoundError):
            self._client.delete_collection(self._name)
        collection = self._client.create_collection(
            self._name, metadata={"hnsw:space": "cosine"}, embedding_function=None
        )
        vectors = np.asarray(self._embedder.embed([c.text for c in chunks]), dtype=np.float32)
        step = self._client.get_max_batch_size()
        for start in range(0, len(chunks), step):
            batch = chunks[start : start + step]
            collection.add(
                ids=[c.chunk_id for c in batch],
                documents=[c.text for c in batch],
                embeddings=vectors[start : start + step],
                metadatas=[_metadata(c) for c in batch],
            )
        return collection.count()

    def search(
        self, vector: list[float], top_k: int, sport: Sport | None = None
    ) -> list[ScoredChunk]:
        """Return the ``top_k`` chunks nearest to ``vector``, best first.

        ``sport`` restricts the search to one sport's chunks via metadata filtering.
        """
        result = self._client.get_collection(self._name).query(
            query_embeddings=np.asarray([vector], dtype=np.float32),
            n_results=top_k,
            where={"sport": sport} if sport else None,
            include=["documents", "metadatas", "distances"],
        )
        docs, metas, dists = result["documents"], result["metadatas"], result["distances"]
        assert docs is not None and metas is not None and dists is not None
        return [
            ScoredChunk(
                chunk=Chunk.model_validate({**meta, "chunk_id": chunk_id, "text": text}),
                score=1.0 - distance,  # Chroma's cosine distance = 1 - similarity
            )
            for chunk_id, text, meta, distance in zip(
                result["ids"][0], docs[0], metas[0], dists[0], strict=True
            )
        ]

    def count(self) -> int:
        """Return how many chunks the collection holds."""
        return self._client.get_collection(self._name).count()

    def get(self, chunk_id: str) -> Chunk:
        """Load one stored chunk by ID; raises KeyError if it is absent."""
        result = self._client.get_collection(self._name).get(
            ids=[chunk_id], include=["documents", "metadatas"]
        )
        if not result["ids"]:
            raise KeyError(chunk_id)
        assert result["documents"] is not None and result["metadatas"] is not None
        return Chunk.model_validate(
            {**result["metadatas"][0], "chunk_id": chunk_id, "text": result["documents"][0]}
        )


def _metadata(chunk: Chunk) -> dict[str, str]:
    """Fields stored alongside each vector, used for citations and sport filters."""
    return {
        "doc_id": chunk.doc_id,
        "title": chunk.title,
        "sport": chunk.sport,
        "section": chunk.section,
        "source_url": chunk.source_url,
    }
