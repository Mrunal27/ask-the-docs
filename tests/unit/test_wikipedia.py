"""Unit tests for ask_the_docs.ingest.wikipedia (no network: fake HTTP transport)."""

from collections.abc import Callable
from typing import Any

import httpx
import pytest

from ask_the_docs.ingest.wikipedia import (
    fetch_revision_html,
    html_to_markdown,
    latest_revids,
    revision_url,
)

API = "https://en.wikipedia.org/w/api.php"

ARTICLE_HTML = """
<div class="mw-parser-output">
  <div class="shortdescription">Law of cricket</div>
  <table class="infobox"><tr><td>Infobox noise</td></tr></table>
  <p>A batter can be out <b>leg before wicket</b>.<sup class="reference">[1]</sup></p>
  <div class="mw-heading mw-heading2"><h2 id="Definition">Definition</h2></div>
  <p>The ball must pitch in line.</p>
  <ul><li>Condition one</li><li>Condition two</li></ul>
  <h3>Edge cases</h3>
  <p>Bat and pad   together count as bat.</p>
  <div class="navbox">Cricket navigation</div>
  <div class="mw-heading mw-heading2"><h2>References</h2></div>
  <p>Should never appear.</p>
</div>
"""


def make_client(handler: Callable[[httpx.Request], dict[str, Any]]) -> httpx.Client:
    """Build an httpx client whose responses come from ``handler``, not the network."""
    transport = httpx.MockTransport(lambda r: httpx.Response(200, json=handler(r)))
    return httpx.Client(transport=transport)


def test_html_to_markdown_keeps_structure_and_drops_noise() -> None:
    md = html_to_markdown(ARTICLE_HTML)
    assert md == (
        "A batter can be out leg before wicket.\n\n"
        "## Definition\n\n"
        "The ball must pitch in line.\n\n"
        "- Condition one\n- Condition two\n\n"
        "### Edge cases\n\n"
        "Bat and pad together count as bat.\n"
    )


@pytest.mark.parametrize("noise", ["Infobox noise", "[1]", "Cricket navigation", "Law of cricket"])
def test_html_to_markdown_removes_page_furniture(noise: str) -> None:
    assert noise not in html_to_markdown(ARTICLE_HTML)


def test_html_to_markdown_stops_at_reference_sections() -> None:
    assert "Should never appear" not in html_to_markdown(ARTICLE_HTML)


def test_revision_url_is_permanent_link() -> None:
    url = revision_url(API, "Leg before wicket", 42)
    assert url == "https://en.wikipedia.org/w/index.php?title=Leg_before_wicket&oldid=42"


def test_latest_revids_maps_titles() -> None:
    def handler(request: httpx.Request) -> dict[str, Any]:
        titles = request.url.params["titles"].split("|")
        pages = [{"title": t, "revisions": [{"revid": i + 100}]} for i, t in enumerate(titles)]
        return {"query": {"pages": pages}}

    with make_client(handler) as client:
        assert latest_revids(client, API, ["Bowled", "Caught"]) == {"Bowled": 100, "Caught": 101}


def test_latest_revids_batches_requests() -> None:
    seen: list[int] = []

    def handler(request: httpx.Request) -> dict[str, Any]:
        titles = request.url.params["titles"].split("|")
        seen.append(len(titles))
        return {"query": {"pages": [{"title": t, "revisions": [{"revid": 1}]} for t in titles]}}

    with make_client(handler) as client:
        latest_revids(client, API, [f"Article {i}" for i in range(120)])
    assert seen == [50, 50, 20]


@pytest.mark.parametrize(
    ("page", "message"),
    [
        ({"title": "Nope", "missing": True}, "not found"),
        ({"title": "Mankad", "redirect": True, "revisions": [{"revid": 1}]}, "canonical"),
    ],
)
def test_latest_revids_rejects_bad_titles(page: dict[str, Any], message: str) -> None:
    client = make_client(lambda _: {"query": {"pages": [page]}})
    with client, pytest.raises(ValueError, match=message):
        latest_revids(client, API, [page["title"]])


def test_fetch_revision_html_requests_exact_revision() -> None:
    def handler(request: httpx.Request) -> dict[str, Any]:
        assert request.url.params["oldid"] == "42"
        return {"parse": {"text": "<p>hi</p>"}}

    with make_client(handler) as client:
        assert fetch_revision_html(client, API, 42) == "<p>hi</p>"


def test_fetch_revision_html_raises_api_errors() -> None:
    client = make_client(lambda _: {"error": {"info": "no such revision"}})
    with client, pytest.raises(ValueError, match="no such revision"):
        fetch_revision_html(client, API, 42)
