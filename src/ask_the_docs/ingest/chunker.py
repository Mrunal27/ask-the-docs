"""Split documents into overlapping, heading-aware chunks for embedding."""

import re

from pydantic import BaseModel, ConfigDict, Field

from ask_the_docs.ingest.corpus import Document, Sport

_HEADING = re.compile(r"^(#{1,6}) (.+)$")


class Chunk(BaseModel):
    """A retrievable piece of one document, carrying everything a citation needs."""

    model_config = ConfigDict(frozen=True)

    chunk_id: str  # "<doc_id>#<n>": stable for a given corpus and chunk settings
    doc_id: str
    title: str
    sport: Sport
    section: str  # heading path, e.g. "Leg before wicket > Definition"
    source_url: str
    text: str = Field(min_length=1)


def split_sections(text: str) -> list[tuple[str, str]]:
    """Split Markdown into (heading_path, body) pairs, skipping empty sections."""
    path: list[str] = []
    body: list[str] = []
    sections: list[tuple[str, str]] = []

    def flush() -> None:
        content = "\n".join(body).strip()
        if content:
            sections.append((" > ".join(path), content))
        body.clear()

    for line in text.splitlines():
        match = _HEADING.match(line)
        if match:
            flush()
            level = len(match.group(1))
            del path[level - 1 :]
            path.append(match.group(2).strip())
        else:
            body.append(line)
    flush()
    return sections


def window(text: str, size: int, overlap: int) -> list[str]:
    """Cut text into pieces of at most `size` chars that overlap by about `overlap`."""
    pieces: list[str] = []
    start = 0
    while True:
        end = min(start + size, len(text))
        if end < len(text):
            cut = max(
                text.rfind(" ", start + overlap + 1, end),
                text.rfind("\n", start + overlap + 1, end),
            )
            end = cut if cut != -1 else end
        if piece := text[start:end].strip():
            pieces.append(piece)
        if end >= len(text):
            return pieces
        start = end - overlap


def chunk_document(doc: Document, chunk_size: int, chunk_overlap: int) -> list[Chunk]:
    """Chunk one document; each chunk's text starts with a [sport] section header."""
    chunks: list[Chunk] = []
    for section, body in split_sections(doc.text):
        header = f"[{doc.sport}] {section}\n\n"
        budget = max(chunk_size - len(header), chunk_overlap + 1)
        for piece in window(body, budget, chunk_overlap):
            chunks.append(
                Chunk(
                    chunk_id=f"{doc.doc_id}#{len(chunks)}",
                    doc_id=doc.doc_id,
                    title=doc.title,
                    sport=doc.sport,
                    section=section,
                    source_url=doc.source_url,
                    text=header + piece,
                )
            )
    return chunks


def chunk_corpus(docs: list[Document], chunk_size: int, chunk_overlap: int) -> list[Chunk]:
    """Chunk every document, preserving corpus order."""
    return [chunk for doc in docs for chunk in chunk_document(doc, chunk_size, chunk_overlap)]
