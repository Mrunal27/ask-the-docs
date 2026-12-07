"""Snapshot pinned Wikipedia revisions into corpus/. Run with `make corpus`.

This is the only step in the project that uses the network. It:
1. pins every manifest entry that has ``revid: null`` to the article's current
   revision and writes the revision IDs back to the manifest;
2. fetches each pinned revision whose snapshot file is missing or stale;
3. deletes snapshot files whose article is no longer in the manifest.

Re-running it with an unchanged manifest makes no requests at all.
"""

import logging
import sys

import httpx

from ask_the_docs.config import get_settings
from ask_the_docs.ingest.corpus import (
    load_manifest,
    parse_document,
    render_document,
    save_manifest,
    snapshot_path,
)
from ask_the_docs.ingest.wikipedia import (
    fetch_revision_html,
    html_to_markdown,
    latest_revids,
    revision_url,
)

log = logging.getLogger("build_corpus")


def main() -> int:
    """Pin, fetch and prune the corpus snapshot. Returns a process exit code."""
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # one line per request is noise
    manifest_path = settings.corpus_dir / "manifest.yaml"
    entries = load_manifest(manifest_path)
    headers = {"User-Agent": settings.http_user_agent}

    with httpx.Client(headers=headers, timeout=settings.http_timeout_s) as client:
        unpinned = [e.title for e in entries if e.revid is None]
        if unpinned:
            log.info("Pinning %d article(s) to their current revision", len(unpinned))
            pins = latest_revids(client, settings.wikipedia_api_url, unpinned)
            entries = [
                e if e.revid is not None else e.model_copy(update={"revid": pins[e.title]})
                for e in entries
            ]
            save_manifest(manifest_path, entries)

        fetched = 0
        for entry in entries:
            assert entry.revid is not None  # every entry is pinned by now
            path = snapshot_path(settings.corpus_dir, entry)
            if path.exists():
                existing = parse_document(path.stem, path.read_text(encoding="utf-8"))
                if existing.revid == entry.revid:
                    continue
            log.info("Fetching %s (rev %d)", entry.title, entry.revid)
            html = fetch_revision_html(client, settings.wikipedia_api_url, entry.revid)
            url = revision_url(settings.wikipedia_api_url, entry.title, entry.revid)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(
                render_document(entry, url, html_to_markdown(html)),
                encoding="utf-8",
                newline="\n",
            )
            fetched += 1

    wanted = {snapshot_path(settings.corpus_dir, e) for e in entries}
    stale = [p for p in settings.corpus_dir.glob("*/*.md") if p not in wanted]
    for path in stale:
        log.info("Removing %s (no longer in manifest)", path)
        path.unlink()

    log.info("Corpus ready: %d articles, %d fetched, %d removed", len(entries), fetched, len(stale))
    return 0


if __name__ == "__main__":
    sys.exit(main())
