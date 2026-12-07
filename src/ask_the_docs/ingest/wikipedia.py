"""Fetch pinned Wikipedia revisions and convert their HTML to clean Markdown.

Only `make corpus` uses the network functions here. They take an ``httpx.Client``
as a parameter so tests can inject a fake transport instead of calling Wikipedia.
"""

import re
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup, Tag

MAX_TITLES_PER_QUERY = 50  # MediaWiki's limit for regular (non-bot) clients

# Trailing sections that hold citations and links, not rules. Parsing stops at
# the first level-2 heading with one of these names.
STOP_SECTIONS = frozenset(
    {
        "See also",
        "Notes",
        "References",
        "Citations",
        "Footnotes",
        "Sources",
        "Bibliography",
        "Further reading",
        "External links",
    }
)

# Page furniture removed before extracting text: infoboxes and tables, images,
# citation markers, navigation boxes, maintenance banners and the like.
NOISE_SELECTORS = (
    "table",
    "figure",
    "style",
    "script",
    "link",
    "sup.reference",
    ".mw-editsection",
    ".navbox",
    ".hatnote",
    ".thumb",
    ".metadata",
    ".ambox",
    ".toc",
    ".sidebar",
    ".shortdescription",
    ".noprint",
    ".mw-empty-elt",
    ".mw-references-wrap",
    "ol.references",
)

_HEADING_TAGS = ("h2", "h3", "h4", "h5", "h6")


def revision_url(api_url: str, title: str, revid: int) -> str:
    """Return the permanent URL of one exact revision (used for citations)."""
    base = api_url.removesuffix("api.php") + "index.php"
    return f"{base}?title={quote(title.replace(' ', '_'))}&oldid={revid}"


def latest_revids(client: httpx.Client, api_url: str, titles: list[str]) -> dict[str, int]:
    """Map each canonical article title to its current revision ID.

    Raises ValueError for a missing article or a non-canonical title (a redirect
    or alternate spelling), so the manifest always names the real article.
    """
    result: dict[str, int] = {}
    for start in range(0, len(titles), MAX_TITLES_PER_QUERY):
        batch = titles[start : start + MAX_TITLES_PER_QUERY]
        params: dict[str, str | int] = {
            "action": "query",
            "prop": "revisions|info",  # info adds the "redirect" flag
            "rvprop": "ids",
            "titles": "|".join(batch),
            "format": "json",
            "formatversion": 2,
        }
        response = client.get(api_url, params=params)
        response.raise_for_status()
        pages = response.json()["query"]["pages"]
        for page in pages:
            if page.get("missing") or page.get("invalid"):
                raise ValueError(f"Wikipedia article not found: {page['title']!r}")
            if page["title"] not in batch or "redirect" in page:
                raise ValueError(f"Use the canonical title instead of {page['title']!r}")
            result[page["title"]] = int(page["revisions"][0]["revid"])
    return result


def fetch_revision_html(client: httpx.Client, api_url: str, revid: int) -> str:
    """Return the rendered HTML body of one exact revision."""
    params: dict[str, str | int] = {
        "action": "parse",
        "oldid": revid,
        "prop": "text",
        "disableeditsection": 1,
        "format": "json",
        "formatversion": 2,
    }
    response = client.get(api_url, params=params)
    response.raise_for_status()
    payload = response.json()
    if "error" in payload:
        raise ValueError(f"Revision {revid}: {payload['error'].get('info', payload['error'])}")
    return str(payload["parse"]["text"])


def html_to_markdown(html: str) -> str:
    """Convert a Wikipedia article body to Markdown: headings, paragraphs, lists.

    Tables, images, citation markers and navigation are dropped, and everything
    from the first reference-style section (See also, References, ...) onward is
    ignored. Headings are kept because the chunker uses them as section labels.
    """
    soup = BeautifulSoup(html, "html.parser")
    found = soup.find("div", class_="mw-parser-output")
    root: Tag = found if isinstance(found, Tag) else soup
    for selector in NOISE_SELECTORS:
        for node in root.select(selector):
            node.decompose()

    blocks: list[str] = []
    for node in root.find_all(recursive=False):
        heading = _heading(node)
        if heading is not None:
            level, title = heading
            if level == 2 and title in STOP_SECTIONS:
                break
            blocks.append(f"{'#' * level} {title}")
        elif node.name == "p":
            blocks.append(_text(node))
        elif node.name in ("ul", "ol"):
            items = [f"- {_text(li)}" for li in node.find_all("li", recursive=False)]
            blocks.append("\n".join(item for item in items if item != "- "))
        elif node.name in ("dl", "blockquote"):
            blocks.append(_text(node))
    return "\n\n".join(block for block in blocks if block.strip()) + "\n"


def _heading(node: Tag) -> tuple[int, str] | None:
    """Return (level, text) if the node is a section heading, else None.

    Current MediaWiki wraps headings as ``<div class="mw-heading"><h2>...</h2></div>``;
    older output uses a bare ``<h2>``. Both are handled.
    """
    if node.name == "div" and "mw-heading" in (node.get("class") or []):
        inner = node.find(_HEADING_TAGS)
        node = inner if isinstance(inner, Tag) else node
    if node.name in _HEADING_TAGS:
        return int(node.name[1]), _text(node)
    return None


def _text(node: Tag) -> str:
    """Return the node's visible text with whitespace collapsed."""
    return re.sub(r"\s+", " ", node.get_text()).strip()
