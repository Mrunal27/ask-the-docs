"""Unit tests for the LLM judge: real SDK, fake HTTP transport, no API calls."""

import json
from typing import Any

import anthropic
import httpx2
import pytest

from ask_the_docs.evals.judge import VERDICT_SCHEMA, ClaudeJudge, build_judge_prompt
from ask_the_docs.ingest.chunker import Chunk
from ask_the_docs.ingest.store import ScoredChunk
from ask_the_docs.rag.generator import GenerationError
from tests.unit.test_generator import claude_reply

SOURCE = ScoredChunk(
    chunk=Chunk(
        chunk_id="cricket/no-ball#0",
        doc_id="cricket/no-ball",
        title="No-ball",
        sport="cricket",
        section="No-ball > Dismissal",
        source_url="https://example.org/no-ball",
        text="A batter may not be given out leg before wicket off a no-ball.",
    ),
    score=0.7,
)
VERDICT = {"reason": "Supported by source 1.", "faithful": True, "correct": True}


def make_judge(body: dict[str, Any], seen: list[dict[str, Any]]) -> ClaudeJudge:
    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(json.loads(request.content))
        return httpx2.Response(200, json=body)

    http_client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))
    client = anthropic.Anthropic(api_key="test-key", http_client=http_client, max_retries=0)
    return ClaudeJudge(client, model="claude-sonnet-5-5", max_tokens=1024, effort="medium")


def test_grade_parses_verdict_and_sends_schema() -> None:
    seen: list[dict[str, Any]] = []
    judge = make_judge(claude_reply(json.dumps(VERDICT)), seen)
    verdict = judge.grade("LBW off a no-ball?", [SOURCE], "No.", "No, never.")
    assert verdict.faithful is True
    assert verdict.correct is True
    [request] = seen
    assert request["model"] == "claude-sonnet-5-5"
    assert request["output_config"] == {
        "effort": "medium",
        "format": {"type": "json_schema", "schema": VERDICT_SCHEMA},
    }


def test_prompt_contains_every_part_in_tagged_sections() -> None:
    prompt = build_judge_prompt("Q?", [SOURCE], "My answer", "Reference")
    for tag, text in [
        ("question", "Q?"),
        ("answer", "My answer"),
        ("reference_answer", "Reference"),
    ]:
        assert f"<{tag}>\n{text}\n</{tag}>" in prompt
    assert '<source id="1" sport="cricket" title="No-ball">' in prompt


def test_truncated_verdict_raises() -> None:
    judge = make_judge(claude_reply('{"reason": "Sup', "max_tokens"), [])
    with pytest.raises(GenerationError, match="cut off"):
        judge.grade("Q?", [SOURCE], "A", "R")
