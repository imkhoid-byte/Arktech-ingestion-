"""SQLite storage with an FTS5 full-text index (BM25 ranking).

SQLite keeps the project zero-infrastructure: one file, no server, ships in the
Python standard library. The `Store` interface is small enough to swap for
Postgres + pgvector when a deployment outgrows it.
"""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .models import Chunk, Extraction, RawDocument

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id           INTEGER PRIMARY KEY,
    source_path  TEXT NOT NULL UNIQUE,
    sha256       TEXT NOT NULL,
    media_type   TEXT NOT NULL,
    doc_type     TEXT NOT NULL,
    title        TEXT NOT NULL,
    extraction   TEXT NOT NULL,
    metadata     TEXT NOT NULL,
    extractor    TEXT NOT NULL,
    ingested_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS documents_sha ON documents(sha256);

CREATE TABLE IF NOT EXISTS chunks (
    id       INTEGER PRIMARY KEY,
    doc_id   INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    ordinal  INTEGER NOT NULL,
    text     TEXT NOT NULL
);

CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(
    text, content='chunks', content_rowid='id', tokenize='porter unicode61'
);
CREATE TRIGGER IF NOT EXISTS chunks_ai AFTER INSERT ON chunks BEGIN
    INSERT INTO chunks_fts(rowid, text) VALUES (new.id, new.text);
END;
CREATE TRIGGER IF NOT EXISTS chunks_ad AFTER DELETE ON chunks BEGIN
    INSERT INTO chunks_fts(chunks_fts, rowid, text) VALUES ('delete', old.id, old.text);
END;
"""


@dataclass
class SearchHit:
    doc_id: int
    source_path: str
    title: str
    doc_type: str
    snippet: str
    score: float


class Store:
    def __init__(self, path: str | Path = ":memory:") -> None:
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.conn.executescript(SCHEMA)

    # ---------------------------------------------------------------- lookups
    def find_by_path(self, source_path: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT id, sha256 FROM documents WHERE source_path = ?", (source_path,)
        ).fetchone()

    def find_by_hash(self, sha256: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT id, source_path FROM documents WHERE sha256 = ?", (sha256,)
        ).fetchone()

    # ----------------------------------------------------------------- writes
    def upsert(
        self,
        doc: RawDocument,
        sha256: str,
        extraction: Extraction,
        chunks: list[Chunk],
        extractor: str,
    ) -> int:
        """Replace any previous version of this file atomically (doc + chunks + index)."""
        with self.conn:
            self.conn.execute("DELETE FROM documents WHERE source_path = ?", (doc.source_path,))
            cur = self.conn.execute(
                """INSERT INTO documents (source_path, sha256, media_type, doc_type, title,
                       extraction, metadata, extractor, ingested_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    doc.source_path,
                    sha256,
                    doc.media_type,
                    extraction.doc_type,
                    extraction.title,
                    extraction.model_dump_json(),
                    json.dumps(doc.metadata),
                    extractor,
                    datetime.now(UTC).isoformat(timespec="seconds"),
                ),
            )
            doc_id = cur.lastrowid
            self.conn.executemany(
                "INSERT INTO chunks (doc_id, ordinal, text) VALUES (?, ?, ?)",
                [(doc_id, c.ordinal, c.text) for c in chunks],
            )
        return doc_id

    # ------------------------------------------------------------------ reads
    def search(self, query: str, limit: int = 10, doc_type: str | None = None) -> list[SearchHit]:
        match = to_fts_query(query)
        if not match:
            return []
        sql = """
            SELECT d.id, d.source_path, d.title, d.doc_type,
                   snippet(chunks_fts, 0, '[', ']', ' … ', 24) AS snippet,
                   bm25(chunks_fts) AS score
            FROM chunks_fts
            JOIN chunks c ON c.id = chunks_fts.rowid
            JOIN documents d ON d.id = c.doc_id
            WHERE chunks_fts MATCH ?
        """
        params: list = [match]
        if doc_type:
            sql += " AND d.doc_type = ?"
            params.append(doc_type)
        sql += " ORDER BY score LIMIT ?"
        params.append(limit * 4)  # over-fetch, then keep the best chunk per document

        hits: dict[int, SearchHit] = {}
        for row in self.conn.execute(sql, params):
            if row["id"] not in hits:
                hits[row["id"]] = SearchHit(
                    row["id"],
                    row["source_path"],
                    row["title"],
                    row["doc_type"],
                    row["snippet"],
                    round(-row["score"], 4),
                )
        return list(hits.values())[:limit]

    def get_document(self, doc_id: int) -> dict | None:
        row = self.conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        if row is None:
            return None
        doc = dict(row)
        doc["extraction"] = json.loads(doc["extraction"])
        doc["metadata"] = json.loads(doc["metadata"])
        doc["chunks"] = self.conn.execute(
            "SELECT COUNT(*) FROM chunks WHERE doc_id = ?", (doc_id,)
        ).fetchone()[0]
        return doc

    def list_documents(self, doc_type: str | None = None) -> list[dict]:
        sql = "SELECT id, source_path, doc_type, title, extractor, ingested_at FROM documents"
        params: tuple = ()
        if doc_type:
            sql += " WHERE doc_type = ?"
            params = (doc_type,)
        return [dict(r) for r in self.conn.execute(sql + " ORDER BY id", params)]

    def stats(self) -> dict:
        by_type = dict(
            self.conn.execute("SELECT doc_type, COUNT(*) FROM documents GROUP BY doc_type")
        )
        chunks = self.conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        return {"documents": sum(by_type.values()), "chunks": chunks, "by_type": by_type}


_WORD = re.compile(r"\w+", re.UNICODE)
_STOPWORDS = frozenset(
    [
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "for",
        "from",
        "has",
        "have",
        "how",
        "in",
        "is",
        "it",
        "its",
        "not",
        "of",
        "on",
        "or",
        "that",
        "the",
        "this",
        "to",
        "was",
        "were",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
    ]
)


def to_fts_query(text: str) -> str:
    """Turn free text into a safe FTS5 expression.

    Raw user input breaks FTS5 syntax (quotes, colons, AND/NOT keywords), so each
    word is quoted, stopwords are dropped, and the terms are OR'ed; BM25 then
    ranks documents matching more (and rarer) terms higher.
    """
    terms = [t for t in _WORD.findall(text) if len(t) > 1 and t.lower() not in _STOPWORDS]
    return " OR ".join(f'"{t}"' for t in terms)
