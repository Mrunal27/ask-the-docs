"""Generate a cited answer with Claude, returned as validated structured output.

Structured output (a JSON schema enforced by the API) makes the answer
machine-checkable: which sources were cited and whether the question was
answerable are fields, not phrases to be parsed out of free text.
"""

from typing import Literal, Protocol

import anthropic
from anthropic.types import OutputConfigParam
from pydantic import BaseModel, ConfigDict

Effort = Literal["low", "medium", "high"]

ANSWER_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "answerable": {
            "type": "boolean",
            "description": "False when the sources do not contain the answer.",
        },
        "answer": {
            "type": "string",
            "description": "The answer, or a brief statement that the sources do not cover it.",
        },
        "cited_sources": {
            "type": "array",
            "items": {"type": "integer"},
            "description": "Numbers of the sources the answer relies on; empty if unanswerable.",
        },
    },
    "required": ["answerable", "answer", "cited_sources"],
    "additionalProperties": False,
}


class GeneratedAnswer(BaseModel):
    """The generator's structured reply, validated against ANSWER_SCHEMA's shape."""

    model_config = ConfigDict(frozen=True)

    answerable: bool
    answer: str
    cited_sources: list[int]  # 1-based source numbers as shown in the prompt


class GenerationError(RuntimeError):
    """Claude returned no usable answer (refusal, truncation or malformed output)."""


class Generator(Protocol):
    """Anything that turns a system + user prompt into a GeneratedAnswer."""

    def generate(self, system: str, user: str) -> GeneratedAnswer:
        """Return the structured answer for one prompt."""
        ...


class ClaudeGenerator:
    """Generator backed by the Claude Messages API."""

    def __init__(
        self, client: anthropic.Anthropic, model: str, max_tokens: int, effort: Effort
    ) -> None:
        """Store the client and request settings; the client is injected for testability."""
        self._client = client
        self._model = model
        self._max_tokens = max_tokens
        self._effort = effort

    def generate(self, system: str, user: str) -> GeneratedAnswer:
        """Call Claude once and validate its JSON reply."""
        text = request_json(
            self._client,
            model=self._model,
            max_tokens=self._max_tokens,
            effort=self._effort,
            system=system,
            user=user,
            schema=ANSWER_SCHEMA,
        )
        return GeneratedAnswer.model_validate_json(text)


def request_json(
    client: anthropic.Anthropic,
    *,
    model: str,
    max_tokens: int,
    effort: Effort,
    system: str,
    user: str,
    schema: dict[str, object],
) -> str:
    """Make one structured-output call and return the JSON text Claude produced.

    Shared by the generator and the eval judge so both handle refusals and
    truncation the same way.
    """
    output_config: OutputConfigParam = {
        "effort": effort,
        "format": {"type": "json_schema", "schema": schema},
    }
    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": user}],
        output_config=output_config,
    )
    if response.stop_reason == "refusal":
        raise GenerationError("Claude declined to answer this request")
    if response.stop_reason == "max_tokens":
        raise GenerationError("Reply was cut off; raise the max_tokens setting")
    text = next((block.text for block in response.content if block.type == "text"), None)
    if text is None:
        raise GenerationError(f"No text in response (stop_reason={response.stop_reason})")
    return text
