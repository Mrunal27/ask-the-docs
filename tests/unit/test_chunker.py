"""Unit tests for ask_the_docs.ingest.chunker."""

from itertools import pairwise

import pytest

from ask_the_docs.ingest.chunker import chunk_corpus, chunk_document, split_sections, window
from ask_the_docs.ingest.corpus import Document

ARTICLE = (
    "# LBW\n\nIntro.\n\n## Definition\n\nThe rule.\n\n"
    "### Edge cases\n\nBat first.\n\n## History\n\nOld law.\n"
)
WORDS = " ".join(f"word{i}" for i in range(200))


def make_doc(text: str, doc_id: str = "cricket/lbw") -> Document:
    return Document(
        doc_id=doc_id,
        title="LBW",
        sport="cricket",
        revid=1,
        source_url="https://example.org/lbw",
        text=text,
    )


def test_split_sections_builds_heading_paths() -> None:
    assert split_sections(ARTICLE) == [
        ("LBW", "Intro."),
        ("LBW > Definition", "The rule."),
        ("LBW > Definition > Edge cases", "Bat first."),
        ("LBW > History", "Old law."),
    ]


def test_split_sections_skips_empty_sections() -> None:
    assert split_sections("# A\n\n## B\n\ntext") == [("A > B", "text")]


@pytest.mark.parametrize(("size", "overlap"), [(50, 10), (80, 20), (30, 0)])
def test_windows_respect_size_cover_text_and_overlap(size: int, overlap: int) -> None:
    pieces = window(WORDS, size, overlap)
    assert all(len(p) <= size for p in pieces)
    assert set(WORDS.split()) <= {w for p in pieces for w in p.split()}
    if overlap:
        assert all(nxt[: overlap // 2] in prev for prev, nxt in pairwise(pieces))


def test_window_without_spaces_terminates() -> None:
    pieces = window("x" * 1000, size=100, overlap=20)
    assert all(len(p) <= 100 for p in pieces)
    assert len(pieces) > 1


def test_chunks_carry_citation_metadata_and_header() -> None:
    chunks = chunk_document(make_doc(ARTICLE), chunk_size=200, chunk_overlap=20)
    assert [c.chunk_id for c in chunks] == [f"cricket/lbw#{i}" for i in range(4)]
    definition = chunks[1]
    assert definition.section == "LBW > Definition"
    assert definition.text == "[cricket] LBW > Definition\n\nThe rule."
    assert definition.source_url == "https://example.org/lbw"


def test_every_section_is_chunked() -> None:
    sections = {c.section for c in chunk_document(make_doc(ARTICLE), 200, 20)}
    assert sections == {"LBW", "LBW > Definition", "LBW > Definition > Edge cases", "LBW > History"}


def test_every_chunk_fits_the_size_budget_including_header() -> None:
    chunks = chunk_document(make_doc("# LBW\n\n" + WORDS), chunk_size=300, chunk_overlap=50)
    assert len(chunks) > 1
    assert all(len(c.text) <= 300 for c in chunks)


def test_chunking_is_deterministic() -> None:
    doc = make_doc(ARTICLE)
    assert chunk_document(doc, 200, 20) == chunk_document(doc, 200, 20)


def test_chunk_corpus_keeps_document_order() -> None:
    docs = [make_doc(ARTICLE, "cricket/b"), make_doc(ARTICLE, "cricket/a")]
    assert [c.doc_id for c in chunk_corpus(docs, 200, 20)][::4] == ["cricket/b", "cricket/a"]
