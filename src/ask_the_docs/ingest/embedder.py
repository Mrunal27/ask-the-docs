"""Turn text into vectors with a local sentence-transformers model."""

from typing import Protocol


class Embedder(Protocol):
    """Anything that maps texts to fixed-length float vectors.

    The vector store depends on this protocol, not on a concrete model, so unit
    tests can pass in a fast fake and experiments can swap models via config.
    """

    @property
    def dimension(self) -> int:
        """Length of every vector this embedder returns."""
        ...

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Return one vector per input text, in the same order."""
        ...


class SentenceTransformerEmbedder:
    """Embedder backed by a local sentence-transformers model.

    The model downloads (about 90 MB) on first use and is cached afterwards.
    """

    def __init__(self, model_name: str, batch_size: int) -> None:
        """Load the model; this is slow, so create one instance and reuse it."""
        from sentence_transformers import SentenceTransformer  # heavy: imports torch

        self._model = SentenceTransformer(model_name)
        self._batch_size = batch_size
        dim = self._model.get_embedding_dimension()
        if dim is None:
            raise ValueError(f"{model_name} does not report an embedding dimension")
        self.dimension: int = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed texts in batches; vectors are normalized to length 1."""
        vectors = self._model.encode(
            texts,
            batch_size=self._batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=len(texts) > 100,
        )
        result: list[list[float]] = vectors.tolist()
        return result
