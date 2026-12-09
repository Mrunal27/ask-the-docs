"""Wire retriever, prompt builder and generator into one question-answering call."""

import anthropic
from pydantic import BaseModel, ConfigDict

from ask_the_docs.config import Settings
from ask_the_docs.ingest.corpus import Sport
from ask_the_docs.ingest.embedder import SentenceTransformerEmbedder
from ask_the_docs.ingest.store import ChunkStore, ScoredChunk
from ask_the_docs.rag.generator import ClaudeGenerator, Generator
from ask_the_docs.rag.prompt_builder import build_prompt
from ask_the_docs.rag.retriever import Retriever


class Citation(BaseModel):
    """A source the answer relies on, resolved from its prompt number to a real chunk."""

    model_config = ConfigDict(frozen=True)

    number: int  # the source number shown in the prompt
    chunk_id: str
    doc_id: str
    title: str
    section: str
    sport: Sport
    source_url: str
    score: float


class Answer(BaseModel):
    """Everything about one answered question: the reply, its evidence and diagnostics."""

    model_config = ConfigDict(frozen=True)

    question: str
    answer: str
    answerable: bool
    citations: list[Citation]
    retrieved: list[ScoredChunk]  # all sources shown to the model, for evals
    invalid_citations: list[int]  # cited numbers that matched no source (a model error)


class RagPipeline:
    """Retrieve, prompt and generate; returns a fully resolved Answer."""

    def __init__(self, retriever: Retriever, generator: Generator) -> None:
        """Compose the pipeline from its parts (each replaceable in tests)."""
        self._retriever = retriever
        self._generator = generator

    def ask(self, question: str, sport: Sport | None = None, top_k: int | None = None) -> Answer:
        """Answer one question from the indexed rules."""
        sources = self._retriever.retrieve(question, sport=sport, top_k=top_k)
        prompt = build_prompt(question, sources)
        generated = self._generator.generate(prompt.system, prompt.user)

        cited = list(dict.fromkeys(generated.cited_sources))  # de-duplicate, keep order
        valid = [n for n in cited if 1 <= n <= len(sources)]
        return Answer(
            question=question,
            answer=generated.answer,
            answerable=generated.answerable,
            citations=[_citation(n, sources[n - 1]) for n in valid],
            retrieved=sources,
            invalid_citations=[n for n in cited if n not in valid],
        )

    def index_size(self) -> int:
        """Return how many chunks the retriever can search (for health checks)."""
        return self._retriever.index_size()


def _citation(number: int, scored: ScoredChunk) -> Citation:
    chunk = scored.chunk
    return Citation(
        number=number,
        chunk_id=chunk.chunk_id,
        doc_id=chunk.doc_id,
        title=chunk.title,
        section=chunk.section,
        sport=chunk.sport,
        source_url=chunk.source_url,
        score=scored.score,
    )


def build_retriever(settings: Settings) -> Retriever:
    """Assemble the production retriever from settings (loads the embedding model)."""
    embedder = SentenceTransformerEmbedder(settings.embedding_model, settings.embedding_batch_size)
    store = ChunkStore(settings.chroma_dir, settings.chroma_collection, embedder)
    return Retriever(embedder, store, settings.top_k)


def anthropic_client(settings: Settings) -> anthropic.Anthropic:
    """Create the Claude client; with no key in settings the SDK reads ANTHROPIC_API_KEY."""
    key = settings.anthropic_api_key
    return anthropic.Anthropic(api_key=key.get_secret_value() if key else None)


def build_pipeline(settings: Settings) -> RagPipeline:
    """Assemble the production pipeline from settings (loads the embedding model)."""
    generator = ClaudeGenerator(
        anthropic_client(settings),
        model=settings.generation_model,
        max_tokens=settings.generation_max_tokens,
        effort=settings.generation_effort,
    )
    return RagPipeline(build_retriever(settings), generator)
