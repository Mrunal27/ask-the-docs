"""Request and response models for the HTTP API."""

from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator

from ask_the_docs.ingest.corpus import Sport
from ask_the_docs.rag.pipeline import Answer, Citation

MAX_QUESTION_CHARS = 500  # longer inputs are almost always pasted junk or abuse
MAX_TOP_K = 20  # more sources than this mostly adds cost and noise to the prompt


class AskRequest(BaseModel):
    """Body of ``POST /ask``."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(
        min_length=1,
        max_length=MAX_QUESTION_CHARS,
        examples=["Can a batter be out LBW off a no-ball?"],
    )
    sport: Sport | None = None
    top_k: int | None = Field(default=None, ge=1, le=MAX_TOP_K)

    @field_validator("question")
    @classmethod
    def _strip_and_reject_blank(cls, value: str) -> str:
        """Trim whitespace; a question of only spaces is as bad as an empty one."""
        stripped = value.strip()
        if not stripped:
            raise ValueError("question must not be blank")
        return stripped


class AskResponse(BaseModel):
    """Body returned by ``POST /ask``."""

    answer: str
    answerable: bool
    citations: list[Citation]
    latency_ms: int

    @classmethod
    def from_answer(cls, answer: Answer, latency_ms: int) -> Self:
        """Build the public response from the pipeline's internal Answer."""
        return cls(
            answer=answer.answer,
            answerable=answer.answerable,
            citations=answer.citations,
            latency_ms=latency_ms,
        )


class HealthResponse(BaseModel):
    """Body returned by ``GET /health`` when the service can answer questions."""

    status: Literal["ok"]
    chunks: int
    embedding_model: str
    generation_model: str


class ErrorResponse(BaseModel):
    """Body of every error response (FastAPI's standard ``detail`` shape)."""

    detail: str
