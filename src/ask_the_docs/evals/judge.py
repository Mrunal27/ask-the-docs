"""LLM-as-judge: grade one answer for faithfulness and correctness.

The judge is a stronger model than the generator and sees exactly what the
generator saw (the retrieved sources), plus the golden expected answer.
"""

from typing import Protocol

import anthropic
from pydantic import BaseModel, ConfigDict

from ask_the_docs.ingest.store import ScoredChunk
from ask_the_docs.rag.generator import Effort, request_json
from ask_the_docs.rag.prompt_builder import format_source

JUDGE_SYSTEM_PROMPT = """\
You grade answers from a sports rules assistant. You get the question, the sources \
the assistant was given, the assistant's answer and a reference answer written by a human.

Judge two things independently:
- faithful: every factual claim in the answer is supported by the sources. Claims \
from outside knowledge count as unsupported even if they are true. Ignore wording \
and style.
- correct: the answer agrees with the reference answer on the facts the question \
asks for. Extra correct detail is fine; a missing or contradicting key fact is not. \
Judge correctness against the reference, not the sources.

Give a one- or two-sentence reason that names any unsupported or wrong claim."""

VERDICT_SCHEMA: dict[str, object] = {
    "type": "object",
    "properties": {
        "reason": {"type": "string", "description": "Why, naming any problem claim."},
        "faithful": {"type": "boolean"},
        "correct": {"type": "boolean"},
    },
    "required": ["reason", "faithful", "correct"],
    "additionalProperties": False,
}


class Verdict(BaseModel):
    """The judge's grades for one answer."""

    model_config = ConfigDict(frozen=True)

    reason: str  # first in the schema so the model reasons before it decides
    faithful: bool
    correct: bool


class Judge(Protocol):
    """Anything that can grade an answer (a fake in tests, Claude in real runs)."""

    def grade(
        self, question: str, sources: list[ScoredChunk], answer: str, reference: str
    ) -> Verdict:
        """Return faithfulness and correctness for one answer."""
        ...


def build_judge_prompt(
    question: str, sources: list[ScoredChunk], answer: str, reference: str
) -> str:
    """Lay out everything the judge needs, in tagged sections."""
    rendered = "\n\n".join(format_source(n, s) for n, s in enumerate(sources, start=1))
    return (
        f"<question>\n{question}\n</question>\n\n"
        f"<sources>\n{rendered}\n</sources>\n\n"
        f"<answer>\n{answer}\n</answer>\n\n"
        f"<reference_answer>\n{reference}\n</reference_answer>"
    )


class ClaudeJudge:
    """Judge backed by the Claude Messages API with structured output."""

    def __init__(
        self, client: anthropic.Anthropic, model: str, max_tokens: int, effort: Effort
    ) -> None:
        """Store the injected client and request settings."""
        self._client = client
        self._model = model
        self._max_tokens = max_tokens
        self._effort = effort

    def grade(
        self, question: str, sources: list[ScoredChunk], answer: str, reference: str
    ) -> Verdict:
        """Ask Claude for a verdict and validate it."""
        text = request_json(
            self._client,
            model=self._model,
            max_tokens=self._max_tokens,
            effort=self._effort,
            system=JUDGE_SYSTEM_PROMPT,
            user=build_judge_prompt(question, sources, answer, reference),
            schema=VERDICT_SCHEMA,
        )
        return Verdict.model_validate_json(text)
