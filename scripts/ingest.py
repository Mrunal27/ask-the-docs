"""Build the Chroma index from the committed corpus. Run with `make ingest`.

corpus/ -> documents -> chunks -> embeddings -> data/chroma

Never fetches documents. The embedding model downloads once and is cached, but
huggingface_hub still checks the Hub for updates on each run; set HF_HUB_OFFLINE=1
to forbid that once the model is cached. Safe to re-run: the collection is rebuilt
from scratch every time, so it always matches the current corpus and chunk settings.
"""

import logging
import os
import sys
import time
from collections import Counter

from ask_the_docs.config import get_settings
from ask_the_docs.ingest.chunker import chunk_corpus
from ask_the_docs.ingest.corpus import SPORTS, load_corpus
from ask_the_docs.ingest.embedder import SentenceTransformerEmbedder
from ask_the_docs.ingest.store import ChunkStore

log = logging.getLogger("ingest")


def main() -> int:
    """Load, chunk, embed and index the corpus. Returns a process exit code."""
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(levelname)s %(message)s")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")  # harmless on Windows
    logging.getLogger("httpx").setLevel(logging.WARNING)  # Hub update checks are noise
    started = time.perf_counter()

    docs = load_corpus(settings.corpus_dir)
    chunks = chunk_corpus(docs, settings.chunk_size, settings.chunk_overlap)
    log.info(
        "Loaded %d documents -> %d chunks (chunk_size=%d, overlap=%d)",
        len(docs),
        len(chunks),
        settings.chunk_size,
        settings.chunk_overlap,
    )

    log.info("Loading embedding model %s", settings.embedding_model)
    embedder = SentenceTransformerEmbedder(settings.embedding_model, settings.embedding_batch_size)
    store = ChunkStore(settings.chroma_dir, settings.chroma_collection, embedder)
    stored = store.rebuild(chunks)
    if stored != len(chunks):
        log.error("Stored %d chunks but expected %d", stored, len(chunks))
        return 1

    docs_per_sport = Counter(d.sport for d in docs)
    chunks_per_sport = Counter(c.sport for c in chunks)
    for sport in SPORTS:
        log.info(
            "  %-10s %3d docs  %4d chunks", sport, docs_per_sport[sport], chunks_per_sport[sport]
        )
    log.info(
        "Indexed %d chunks into %s (collection %r) in %.1fs",
        stored,
        settings.chroma_dir,
        settings.chroma_collection,
        time.perf_counter() - started,
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
