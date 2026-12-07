"""Shared test fixtures: fakes that keep unit tests fast, offline and deterministic."""

import hashlib

import pytest

FAKE_DIM = 8


class FakeEmbedder:
    """Deterministic stand-in for a real embedding model.

    Each text maps to a fixed vector derived from its hash, so the same text always
    gets the same vector and different texts (almost always) get different ones.
    It satisfies the ``Embedder`` protocol without loading PyTorch.
    """

    dimension = FAKE_DIM

    def __init__(self) -> None:
        self.calls = 0

    def embed(self, texts: list[str]) -> list[list[float]]:
        self.calls += 1
        return [_hash_vector(text) for text in texts]


def _hash_vector(text: str) -> list[float]:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    return [byte / 255 for byte in digest[:FAKE_DIM]]


@pytest.fixture
def fake_embedder() -> FakeEmbedder:
    """A fresh FakeEmbedder for each test."""
    return FakeEmbedder()
