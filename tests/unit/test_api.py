"""Unit tests for the HTTP API: TestClient + fake pipeline, no model, no network."""

from collections.abc import Iterator

import anthropic
import httpx2
import pytest
from chromadb.errors import NotFoundError
from fastapi.testclient import TestClient

from ask_the_docs.api.main import create_app
from ask_the_docs.config import Settings
from ask_the_docs.ingest.corpus import Sport
from ask_the_docs.rag.generator import GenerationError
from ask_the_docs.rag.pipeline import Answer, Citation

CITATION = Citation(
    number=1,
    chunk_id="cricket/no-ball#3",
    doc_id="cricket/no-ball",
    title="No-ball",
    section="No-ball > Effects > Dismissal",
    sport="cricket",
    source_url="https://en.wikipedia.org/w/index.php?title=No-ball&oldid=1",
    score=0.65,
)


class FakePipeline:
    """Stands in for RagPipeline; can be told to raise, and records its calls."""

    def __init__(self) -> None:
        self.error: Exception | None = None
        self.chunks = 1468
        self.calls: list[tuple[str, Sport | None, int | None]] = []

    def ask(self, question: str, sport: Sport | None = None, top_k: int | None = None) -> Answer:
        self.calls.append((question, sport, top_k))
        if self.error is not None:
            raise self.error
        return Answer(
            question=question,
            answer="No; only run out, hit the ball twice or obstructing the field.",
            answerable=True,
            citations=[CITATION],
            retrieved=[],
            invalid_citations=[],
        )

    def index_size(self) -> int:
        if self.error is not None:
            raise self.error
        return self.chunks


@pytest.fixture
def fake() -> FakePipeline:
    return FakePipeline()


@pytest.fixture
def client(fake: FakePipeline) -> Iterator[TestClient]:
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    app = create_app(lambda _: fake, settings)
    with TestClient(app) as test_client:  # `with` runs the startup (lifespan) hook
        yield test_client


def upstream_error(cls: type[anthropic.APIStatusError], code: int) -> anthropic.APIStatusError:
    request = httpx2.Request("POST", "https://api.anthropic.com/v1/messages")
    return cls("upstream", response=httpx2.Response(code, request=request), body=None)


def test_health_reports_index_and_models(client: TestClient) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["chunks"] == 1468
    assert body["generation_model"] == "claude-haiku-5-5"


@pytest.mark.parametrize("problem", ["missing", "empty"])
def test_health_is_503_when_index_not_ready(
    client: TestClient, fake: FakePipeline, problem: str
) -> None:
    if problem == "missing":
        fake.error = NotFoundError("no collection")
    else:
        fake.chunks = 0
    response = client.get("/health")
    assert response.status_code == 503
    assert "make ingest" in response.json()["detail"]


def test_ask_returns_answer_citations_and_latency(client: TestClient, fake: FakePipeline) -> None:
    payload = {"question": "  Out LBW off a no-ball?  ", "sport": "cricket", "top_k": 4}
    response = client.post("/ask", json=payload)
    assert response.status_code == 200
    body = response.json()
    assert body["answerable"] is True
    assert body["citations"][0]["source_url"].endswith("oldid=1")
    assert isinstance(body["latency_ms"], int)
    assert "retrieved" not in body  # internal detail stays internal
    assert fake.calls == [("Out LBW off a no-ball?", "cricket", 4)]  # trimmed, passed on


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"question": ""},
        {"question": "   "},
        {"question": "x" * 501},
        {"question": "ok?", "sport": "tennis"},
        {"question": "ok?", "top_k": 0},
        {"question": "ok?", "top_k": 21},
        {"question": "ok?", "topk": 3},
    ],
    ids=["missing", "empty", "blank", "too-long", "bad-sport", "k0", "k21", "unknown-field"],
)
def test_ask_rejects_invalid_input_with_422(
    client: TestClient, fake: FakePipeline, payload: dict[str, object]
) -> None:
    assert client.post("/ask", json=payload).status_code == 422
    assert fake.calls == []  # bad input never reaches the pipeline


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (GenerationError("Claude declined to answer this request"), 502),
        (upstream_error(anthropic.RateLimitError, 429), 503),
        (upstream_error(anthropic.InternalServerError, 500), 503),
        (upstream_error(anthropic.AuthenticationError, 401), 502),
        (NotFoundError("no collection"), 503),
    ],
    ids=["refusal", "rate-limit", "upstream-500", "bad-key", "no-index"],
)
def test_ask_maps_failures_to_http_errors(
    client: TestClient, fake: FakePipeline, error: Exception, code: int
) -> None:
    fake.error = error
    response = client.post("/ask", json={"question": "Is it out?"})
    assert response.status_code == code
    assert "Traceback" not in response.text


def test_rate_limit_tells_client_when_to_retry(client: TestClient, fake: FakePipeline) -> None:
    fake.error = upstream_error(anthropic.RateLimitError, 429)
    response = client.post("/ask", json={"question": "Is it out?"})
    assert response.headers["retry-after"] == "10"
