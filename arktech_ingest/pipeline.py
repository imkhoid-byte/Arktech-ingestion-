"""Pipeline orchestration: discover -> load -> clean -> extract -> chunk -> index.

Properties that matter when this runs against a real customer's data:

* Idempotent: files are content-hashed; re-running only touches what changed, so
  an interrupted run can simply be restarted and no LLM call is paid for twice.
* Isolated failures: one corrupt file is recorded in the run report and skipped;
  it never aborts the batch.
* Duplicate-aware: byte-identical files under different names are indexed once.
* Auditable: every run returns a report of exactly what happened to every file.
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections.abc import Iterable
from pathlib import Path

from .chunking import chunk_text
from .extract import Extractor
from .loaders import LOADERS, LoadError, UnsupportedFormat, load
from .models import FileResult, RunReport
from .store import Store

log = logging.getLogger(__name__)


def discover(root: Path) -> list[Path]:
    if root.is_file():
        return [root]
    return sorted(
        p
        for p in root.rglob("*")
        if p.is_file() and not any(part.startswith(".") for part in p.relative_to(root).parts)
    )


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 16), b""):
            h.update(block)
    return h.hexdigest()


class Pipeline:
    def __init__(self, store: Store, extractor: Extractor, chunk_chars: int = 1200) -> None:
        self.store = store
        self.extractor = extractor
        self.chunk_chars = chunk_chars

    def run(self, paths: Iterable[Path]) -> RunReport:
        report = RunReport(extractor=self.extractor.name)
        start = time.perf_counter()
        for path in paths:
            result = self.ingest_file(path)
            log.info("%-9s %s %s", result.status, path, result.detail)
            report.results.append(result)
        report.seconds = time.perf_counter() - start
        return report

    def ingest_file(self, path: Path, source_name: str | None = None) -> FileResult:
        source = source_name or str(path)
        try:
            digest = sha256_file(path)
            existing = self.store.find_by_path(source)
            if existing and existing["sha256"] == digest:
                return FileResult(source, "unchanged", doc_id=existing["id"])
            twin = self.store.find_by_hash(digest)
            if twin and twin["source_path"] != source:
                return FileResult(
                    source, "duplicate", f"same content as {twin['source_path']}", twin["id"]
                )

            doc = load(path)
            doc.source_path = source
            extraction = self.extractor.extract(doc)
            chunks = chunk_text(doc.text, max_chars=self.chunk_chars)
            doc_id = self.store.upsert(doc, digest, extraction, chunks, self.extractor.name)
            status = "updated" if existing else "ingested"
            return FileResult(
                source, status, f"{extraction.doc_type}, {len(chunks)} chunks", doc_id
            )
        except (UnsupportedFormat, LoadError) as exc:
            return FileResult(source, "failed", str(exc))
        except Exception as exc:  # extractor/API errors: record and keep the batch going
            log.exception("unexpected failure on %s", source)
            return FileResult(source, "failed", f"{type(exc).__name__}: {exc}")


def supported_extensions() -> list[str]:
    return sorted(LOADERS)
