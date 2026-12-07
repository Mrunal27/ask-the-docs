"""Unit tests for ask_the_docs.ingest.corpus."""

from pathlib import Path

import pytest
from pydantic import ValidationError

from ask_the_docs.ingest.corpus import (
    ManifestEntry,
    load_corpus,
    load_manifest,
    parse_document,
    render_document,
    save_manifest,
    slugify,
    snapshot_path,
)

PINNED = ManifestEntry(sport="cricket", title="Leg before wicket", revid=123)
URL = "https://en.wikipedia.org/w/index.php?title=Leg_before_wicket&oldid=123"


@pytest.mark.parametrize(
    ("title", "slug"),
    [
        ("Leg before wicket", "leg-before-wicket"),
        ("Offside (association football)", "offside-association-football"),
        ("Duckworth–Lewis–Stern method", "duckworth-lewis-stern-method"),
        ("No-ball", "no-ball"),
    ],
)
def test_slugify(title: str, slug: str) -> None:
    assert slugify(title) == slug


def test_snapshot_path_groups_by_sport(tmp_path: Path) -> None:
    assert snapshot_path(tmp_path, PINNED) == tmp_path / "cricket" / "leg-before-wicket.md"


def test_manifest_round_trip_keeps_header(tmp_path: Path) -> None:
    path = tmp_path / "manifest.yaml"
    entries = [PINNED, ManifestEntry(sport="soccer", title="Throw-in")]
    save_manifest(path, entries)
    assert path.read_text(encoding="utf-8").startswith("# Corpus manifest")
    assert load_manifest(path) == entries


def test_manifest_rejects_unknown_sport() -> None:
    with pytest.raises(ValidationError):
        ManifestEntry.model_validate({"sport": "tennis", "title": "Let"})


def test_manifest_rejects_duplicates(tmp_path: Path) -> None:
    path = tmp_path / "manifest.yaml"
    save_manifest(path, [PINNED, PINNED])
    with pytest.raises(ValueError, match="Duplicate"):
        load_manifest(path)


def test_render_then_parse_round_trip() -> None:
    raw = render_document(PINNED, URL, "Intro text.\n\n## Definition\n\nThe rule.")
    doc = parse_document("cricket/leg-before-wicket", raw)
    assert doc.title == "Leg before wicket"
    assert doc.sport == "cricket"
    assert doc.revid == 123
    assert doc.source_url == URL
    assert doc.license == "CC BY-SA 4.0"
    assert doc.text.startswith("# Leg before wicket")
    assert "## Definition" in doc.text


def test_render_refuses_unpinned_entry() -> None:
    with pytest.raises(ValueError, match="unpinned"):
        render_document(ManifestEntry(sport="soccer", title="Throw-in"), URL, "body")


def test_parse_rejects_missing_front_matter() -> None:
    with pytest.raises(ValueError, match="front matter"):
        parse_document("cricket/x", "# No header here")


def test_load_corpus_reads_all_sports_sorted(tmp_path: Path) -> None:
    other = ManifestEntry(sport="basketball", title="Shot clock", revid=7)
    for entry in (PINNED, other):
        path = snapshot_path(tmp_path, entry)
        path.parent.mkdir(parents=True)
        path.write_text(render_document(entry, URL, "Body."), encoding="utf-8")
    docs = load_corpus(tmp_path)
    assert [d.doc_id for d in docs] == ["basketball/shot-clock", "cricket/leg-before-wicket"]


def test_load_corpus_fails_clearly_when_empty(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="make corpus"):
        load_corpus(tmp_path)
