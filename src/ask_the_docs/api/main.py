"""FastAPI app exposing ``POST /ask`` and ``GET /health``.

Run with ``make serve`` (uvicorn factory mode, so importing this module has no
side effects). The pipeline is built once at startup and injected into endpoints,
so tests can supply a fake pipeline without loading any model.
"""

import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Annotated, Protocol

import anthropic
from chromadb.errors import NotFoundError
from fastapi import Depends, FastAPI, HTTPException, Request, status

from ask_the_docs import __version__
from ask_the_docs.api.schemas import AskRequest, AskResponse, ErrorResponse, HealthResponse
from ask_the_docs.config import Settings, get_settings
from ask_the_docs.ingest.corpus import Sport
from ask_the_docs.rag.generator import GenerationError
from ask_the_docs.rag.pipeline import Answer, build_pipeline

log = logging.getLogger("ask_the_docs.api")

RETRY_AFTER_SECONDS = "10"  # hint for clients on 503: transient upstream trouble
NOT_READY = "Index not found; run `make ingest` first"
UPSTREAM_BUSY = "The answer model is temporarily unavailable; retry shortly"


class AnswerService(Protocol):
    """What the endpoints need from the RAG pipeline (RagPipeline satisfies it)."""

    def ask(self, question: str, sport: Sport | None = None, top_k: int | None = None) -> Answer:
        """Answer one question."""
        ...

    def index_size(self) -> int:
        """Return the number of searchable chunks."""
        ...


PipelineFactory = Callable[[Settings], AnswerService]


def create_app(
    pipeline_factory: PipelineFactory = build_pipeline, settings: Settings | None = None
) -> FastAPI:
    """Build the app. Tests pass a factory returning a fake pipeline."""
    cfg = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.pipeline = pipeline_factory(cfg)  # slow (loads the model): once only
        yield

    app = FastAPI(
        title="Ask-the-Docs: Sports Rulebook Assistant",
        version=__version__,
        description="Cited answers to soccer, cricket and basketball rules questions.",
        lifespan=lifespan,
    )

    def get_pipeline(request: Request) -> AnswerService:
        pipeline: AnswerService = request.app.state.pipeline
        return pipeline

    Pipeline = Annotated[AnswerService, Depends(get_pipeline)]

    @app.get(
        "/health",
        response_model=HealthResponse,
        responses={503: {"model": ErrorResponse, "description": "Index not ready"}},
    )
    def health(pipeline: Pipeline) -> HealthResponse:
        """Report whether the service can answer questions."""
        try:
            chunks = pipeline.index_size()
        except NotFoundError:
            chunks = 0
        if chunks == 0:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NOT_READY)
        return HealthResponse(
            status="ok",
            chunks=chunks,
            embedding_model=cfg.embedding_model,
            generation_model=cfg.generation_model,
        )

    @app.post(
        "/ask",
        response_model=AskResponse,
        responses={
            502: {"model": ErrorResponse, "description": "The answer model failed"},
            503: {"model": ErrorResponse, "description": "Not ready or upstream busy"},
        },
    )
    def ask(body: AskRequest, pipeline: Pipeline) -> AskResponse:
        """Answer a rules question with citations.

        A plain ``def`` (not ``async def``) on purpose: the pipeline blocks on CPU
        embedding and a synchronous HTTP call, so FastAPI runs it in a thread pool
        instead of stalling the event loop for every other request.
        """
        started = time.perf_counter()
        try:
            answer = pipeline.ask(body.question, sport=body.sport, top_k=body.top_k)
        except NotFoundError as exc:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, NOT_READY) from exc
        except GenerationError as exc:
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc
        except (
            anthropic.RateLimitError,
            anthropic.APIConnectionError,
            anthropic.InternalServerError,
        ) as exc:
            log.warning("Upstream unavailable: %s", exc)
            raise HTTPException(
                status.HTTP_503_SERVICE_UNAVAILABLE,
                UPSTREAM_BUSY,
                headers={"Retry-After": RETRY_AFTER_SECONDS},
            ) from exc
        except anthropic.APIStatusError as exc:
            log.error("Upstream error %s: %s", exc.status_code, exc)
            raise HTTPException(status.HTTP_502_BAD_GATEWAY, "The answer model failed") from exc

        latency_ms = round((time.perf_counter() - started) * 1000)
        log.info(
            "ask answerable=%s citations=%d latency_ms=%d",
            answer.answerable,
            len(answer.citations),
            latency_ms,
        )
        return AskResponse.from_answer(answer, latency_ms)

    return app
