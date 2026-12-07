"""Corpus model: the manifest of pinned articles and the snapshot files on disk.

A snapshot file is Markdown with a YAML front-matter header::

    ---
    title: Leg before wicket
    sport: cricket
    revid: 1389321804
    source_url: https://en.wikipedia.org/w/index.php?title=Leg_before_wicket&oldid=1389321804
    license: CC BY-SA 4.0
    ---

    # Leg before wicket
    ...
"""

import re
from collections import Counter
from pathlib import Path
from typing import Literal, get_args

import yaml
from pydantic import BaseModel, ConfigDict, Field

Sport = Literal["soccer", "cricket", "basketball"]
SPORTS: tuple[Sport, ...] = get_args(Sport)
LICENSE = "CC BY-SA 4.0"

MANIFEST_HEADER = """\
# Corpus manifest: the single list of source articles (English Wikipedia).
# `revid` pins an exact revision so the corpus, and the golden dataset built on it,
# never change underneath us. `make corpus` pins any entry with `revid: null` to the
# current revision and writes it back here. Titles must be canonical (no redirects).
"""

_FRONT_MATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)


class ManifestEntry(BaseModel):
    """One source article to include in the corpus."""

    model_config = ConfigDict(frozen=True)

    sport: Sport
    title: str = Field(min_length=1)
    revid: int | None = Field(default=None, gt=0)


class Document(BaseModel):
    """One article from the corpus snapshot, ready to be chunked."""

    model_config = ConfigDict(frozen=True)

    doc_id: str = Field(min_length=1)  # "<sport>/<slug>", stable across runs
    title: str
    sport: Sport
    revid: int = Field(gt=0)
    source_url: str
    license: str = LICENSE
    text: str = Field(min_length=1)


def slugify(title: str) -> str:
    """Turn an article title into a filesystem- and ID-safe slug."""
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")


def snapshot_path(corpus_dir: Path, entry: ManifestEntry) -> Path:
    """Return where the snapshot file for a manifest entry lives."""
    return corpus_dir / entry.sport / f"{slugify(entry.title)}.md"


def load_manifest(path: Path) -> list[ManifestEntry]:
    """Read and validate the manifest, rejecting duplicate articles."""
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    entries = [ManifestEntry.model_validate(item) for item in raw["articles"]]
    dupes = [title for title, n in Counter(e.title for e in entries).items() if n > 1]
    if dupes:
        raise ValueError(f"Duplicate titles in manifest: {sorted(dupes)}")
    return entries


def save_manifest(path: Path, entries: list[ManifestEntry]) -> None:
    """Write the manifest back, keeping the explanatory header."""
    body = yaml.safe_dump(
        {"articles": [e.model_dump() for e in entries]}, sort_keys=False, allow_unicode=True
    )
    path.write_text(MANIFEST_HEADER + body, encoding="utf-8", newline="\n")


def render_document(entry: ManifestEntry, source_url: str, body: str) -> str:
    """Render a snapshot file (front matter + Markdown body) for a pinned entry."""
    if entry.revid is None:
        raise ValueError(f"Cannot render unpinned article: {entry.title}")
    meta = {
        "title": entry.title,
        "sport": entry.sport,
        "revid": entry.revid,
        "source_url": source_url,
        "license": LICENSE,
    }
    header = yaml.safe_dump(meta, sort_keys=False, allow_unicode=True)
    return f"---\n{header}---\n\n# {entry.title}\n\n{body.strip()}\n"


def parse_document(doc_id: str, raw: str) -> Document:
    """Parse a snapshot file's text into a Document."""
    match = _FRONT_MATTER.match(raw)
    if match is None:
        raise ValueError(f"{doc_id}: missing YAML front matter")
    meta = yaml.safe_load(match.group(1))
    return Document.model_validate({**meta, "doc_id": doc_id, "text": raw[match.end() :].strip()})


def load_corpus(corpus_dir: Path) -> list[Document]:
    """Load every snapshot file under ``corpus_dir/<sport>/``, sorted by doc_id."""
    paths = sorted(corpus_dir.glob("*/*.md"))
    if not paths:
        raise FileNotFoundError(f"No corpus files under {corpus_dir}. Run `make corpus` first.")
    return [
        parse_document(f"{p.parent.name}/{p.stem}", p.read_text(encoding="utf-8")) for p in paths
    ]
