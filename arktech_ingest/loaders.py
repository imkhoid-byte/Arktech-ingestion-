"""Format-specific loaders. Each turns one file into a `RawDocument` of plain text.

Adding a format means writing one function and registering its extensions in
`LOADERS`; nothing downstream changes.
"""

from __future__ import annotations

import csv
import email
import io
import json
from collections.abc import Callable
from email import policy
from html.parser import HTMLParser
from pathlib import Path

from pypdf import PdfReader

from .models import RawDocument
from .normalize import clean_text, strip_quoted_reply, strip_repeated_lines


class UnsupportedFormat(Exception):
    pass


class LoadError(Exception):
    pass


def _decode(data: bytes) -> str:
    """Customer exports are rarely clean UTF-8; fall back to Windows-1252 (Excel's default)."""
    for encoding in ("utf-8-sig", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def load_text(path: Path) -> RawDocument:
    return RawDocument(str(path), clean_text(_decode(path.read_bytes())), "text/plain")


def load_pdf(path: Path) -> RawDocument:
    try:
        reader = PdfReader(str(path))
        pages = [page.extract_text() or "" for page in reader.pages]
    except Exception as exc:  # pypdf raises a zoo of exception types on corrupt files
        raise LoadError(f"unreadable PDF: {exc}") from exc
    text = clean_text("\n\n".join(strip_repeated_lines(pages)))
    if not text:
        raise LoadError("PDF has no extractable text (scanned image? needs OCR)")
    meta = {"pages": str(len(pages))}
    if reader.metadata and reader.metadata.title:
        meta["title"] = str(reader.metadata.title)
    return RawDocument(str(path), text, "application/pdf", meta)


def load_csv(path: Path) -> RawDocument:
    raw = _decode(path.read_bytes())
    try:
        dialect = csv.Sniffer().sniff(raw[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.DictReader(io.StringIO(raw), dialect=dialect))
    if not rows:
        raise LoadError("CSV has a header but no rows")
    # One "record" paragraph per row keeps each row together through chunking.
    records = [
        "\n".join(f"{(k or '').strip()}: {(v or '').strip()}" for k, v in row.items() if v)
        for row in rows
    ]
    meta = {"rows": str(len(rows)), "columns": ", ".join(rows[0].keys())}
    return RawDocument(str(path), clean_text("\n\n".join(records)), "text/csv", meta)


def load_json(path: Path) -> RawDocument:
    try:
        data = json.loads(_decode(path.read_bytes()))
    except json.JSONDecodeError as exc:
        raise LoadError(f"invalid JSON: {exc}") from exc
    return RawDocument(str(path), json.dumps(data, indent=2), "application/json")


class _HTMLText(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)

    def handle_starttag(self, tag: str, attrs) -> None:
        if tag in {"br", "p", "div", "li", "tr"}:
            self.parts.append("\n")


def load_email(path: Path) -> RawDocument:
    msg = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        raise LoadError("email has no text body")
    body = part.get_content()
    if part.get_content_type() == "text/html":
        parser = _HTMLText()
        parser.feed(body)
        body = "".join(parser.parts)
    attachments = [a.get_filename() for a in msg.iter_attachments() if a.get_filename()]
    meta = {k: str(msg[k]) for k in ("subject", "from", "to", "date") if msg[k] is not None}
    if attachments:
        meta["attachments"] = ", ".join(attachments)
    header = "\n".join(f"{k.title()}: {v}" for k, v in meta.items())
    text = clean_text(f"{header}\n\n{strip_quoted_reply(body)}")
    return RawDocument(str(path), text, "message/rfc822", meta)


LOADERS: dict[str, Callable[[Path], RawDocument]] = {
    ".txt": load_text,
    ".md": load_text,
    ".pdf": load_pdf,
    ".csv": load_csv,
    ".tsv": load_csv,
    ".json": load_json,
    ".eml": load_email,
}


def load(path: Path) -> RawDocument:
    loader = LOADERS.get(path.suffix.lower())
    if loader is None:
        raise UnsupportedFormat(f"no loader for '{path.suffix}' files")
    return loader(path)
