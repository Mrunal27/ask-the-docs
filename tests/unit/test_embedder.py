"""Integration tests for the real embedding model (run with `make test-integration`)."""

import math

import pytest

from ask_the_docs.config import Settings
from ask_the_docs.ingest.embedder import SentenceTransformerEmbedder

pytestmark = pytest.mark.integration


@pytest.fixture(scope="module")
def embedder() -> SentenceTransformerEmbedder:
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    return SentenceTransformerEmbedder(settings.embedding_model, settings.embedding_batch_size)


def test_vectors_have_model_dimension_and_unit_length(
    embedder: SentenceTransformerEmbedder,
) -> None:
    vectors = embedder.embed(["The batter is out leg before wicket.", "Shot clock violation."])
    assert len(vectors) == 2
    assert all(len(v) == embedder.dimension == 384 for v in vectors)
    assert all(math.isclose(math.hypot(*v), 1.0, abs_tol=1e-4) for v in vectors)


def test_similar_meaning_scores_higher(embedder: SentenceTransformerEmbedder) -> None:
    question, soccer, basketball = embedder.embed(
        [
            "When is a player in an offside position?",
            "A player is offside if nearer to the goal line than the second-last opponent.",
            "A team must attempt a shot before the shot clock expires.",
        ]
    )

    def cosine(a: list[float], b: list[float]) -> float:
        return sum(x * y for x, y in zip(a, b, strict=True))

    assert cosine(question, soccer) > cosine(question, basketball)
