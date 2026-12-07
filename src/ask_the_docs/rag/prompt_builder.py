"""Build the grounded, citation-demanding prompt sent to the generator."""

from pydantic import BaseModel, ConfigDict

from ask_the_docs.ingest.store import ScoredChunk

SYSTEM_PROMPT = """\
You answer questions about the rules of soccer, cricket and basketball.

Use only the numbered sources in the user's message; do not rely on outside \
knowledge, because the evaluation checks every claim against these sources.

- Cite the number of every source your answer relies on in cited_sources.
- If the sources do not answer the question, set answerable to false, say in one \
sentence that the provided rules don't cover it, and leave cited_sources empty.
- Sources can come from different sports. Use only sources about the sport the \
question asks about; if it names no sport, say which sport each rule belongs to.
- Answer in one to four plain sentences.
"""


class Prompt(BaseModel):
    """A system prompt plus the user message for one question."""

    model_config = ConfigDict(frozen=True)

    system: str
    user: str


def format_source(number: int, scored: ScoredChunk) -> str:
    """Render one retrieved chunk as a numbered, tagged source block."""
    chunk = scored.chunk
    return (
        f'<source id="{number}" sport="{chunk.sport}" title="{chunk.title}">\n'
        f"{chunk.text}\n"
        "</source>"
    )


def build_prompt(question: str, sources: list[ScoredChunk]) -> Prompt:
    """Combine the fixed instructions, numbered sources and the question."""
    blocks = "\n\n".join(format_source(n, s) for n, s in enumerate(sources, start=1))
    user = f"<sources>\n{blocks}\n</sources>\n\n<question>\n{question}\n</question>"
    return Prompt(system=SYSTEM_PROMPT, user=user)
