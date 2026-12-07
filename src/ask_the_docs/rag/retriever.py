"""Find the chunks most relevant to a question."""

from ask_the_docs.ingest.corpus import Sport
from ask_the_docs.ingest.embedder import Embedder
from ask_the_docs.ingest.store import ChunkStore, ScoredChunk


class Retriever:
    """Embed a question and return its nearest chunks from the store."""

    def __init__(self, embedder: Embedder, store: ChunkStore, top_k: int) -> None:
        """Keep references; the embedder must be the one used at ingest time."""
        self._embedder = embedder
        self._store = store
        self._top_k = top_k

    def retrieve(
        self, question: str, sport: Sport | None = None, top_k: int | None = None
    ) -> list[ScoredChunk]:
        """Return up to ``top_k`` chunks for the question, best first."""
        if not question.strip():
            raise ValueError("question must not be empty")
        [vector] = self._embedder.embed([question])
        k = top_k if top_k is not None else self._top_k
        return self._store.search(vector, k, sport)

    def index_size(self) -> int:
        """Return how many chunks are searchable (raises if the index is missing)."""
        return self._store.count()
