"""Unit tests for the Claude generator: real SDK, fake HTTP transport, no API calls."""

import json
from typing import Any

import anthropic
import httpx2
import pytest

from ask_the_docs.rag.generator import ANSWER_SCHEMA, ClaudeGenerator, GenerationError

ANSWER = {"answerable": True, "answer": "Not out: no-ball.", "cited_sources": [2]}


def claude_reply(text: str | None, stop_reason: str = "end_turn") -> dict[str, Any]:
    """A minimal Messages API response body."""
    content = [] if text is None else [{"type": "text", "text": text}]
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-haiku-5-5",
        "content": content,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }


def make_generator(
    body: dict[str, Any], seen: list[dict[str, Any]] | None = None
) -> ClaudeGenerator:
    """Build a generator whose HTTP layer returns ``body`` and records request JSON."""

    def handler(request: httpx2.Request) -> httpx2.Response:
        if seen is not None:
            seen.append(json.loads(request.content))
        return httpx2.Response(200, json=body)

    http_client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))
    client = anthropic.Anthropic(api_key="test-key", http_client=http_client, max_retries=0)
    return ClaudeGenerator(client, model="claude-haiku-5-5", max_tokens=1024, effort="low")


def test_parses_structured_answer() -> None:
    answer = make_generator(claude_reply(json.dumps(ANSWER))).generate("sys", "question")
    assert answer.answerable is True
    assert answer.cited_sources == [2]


def test_sends_schema_effort_system_and_question() -> None:
    seen: list[dict[str, Any]] = []
    make_generator(claude_reply(json.dumps(ANSWER)), seen).generate("be grounded", "Is it out?")
    [request] = seen
    assert request["model"] == "claude-haiku-5-5"
    assert request["system"] == "be grounded"
    assert request["messages"] == [{"role": "user", "content": "Is it out?"}]
    assert request["output_config"]["effort"] == "low"
    assert request["output_config"]["format"]["schema"] == ANSWER_SCHEMA


Case = tuple[dict[str, Any], str]
FAILURES: list[Case] = [
    (claude_reply(None, "refusal"), "declined"),
    (claude_reply('{"answerable": tr', "max_tokens"), "cut off"),
    (claude_reply(None), "No text"),
]


@pytest.mark.parametrize(("body", "message"), FAILURES)
def test_unusable_replies_raise_generation_error(body: dict[str, Any], message: str) -> None:
    with pytest.raises(GenerationError, match=message):
        make_generator(body).generate("sys", "q")


def test_malformed_json_is_rejected() -> None:
    with pytest.raises(ValueError):
        make_generator(claude_reply('{"answer": "missing fields"}')).generate("sys", "q")
