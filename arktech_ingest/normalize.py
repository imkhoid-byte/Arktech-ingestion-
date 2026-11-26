"""Text cleanup that every real customer corpus needs before it is useful."""

from __future__ import annotations

import re
import unicodedata
from collections import Counter

_HYPHEN_BREAK = re.compile(r"(\w)-\n(\w)")
_SPACES = re.compile(r"[ \t ]+")
_BLANK_LINES = re.compile(r"\n{3,}")
_DIGITS = re.compile(r"\d+")
_PAGE_NUMBER = re.compile(r"^\s*(page\s*)?\d+(\s*(of|/)\s*\d+)?\s*$", re.IGNORECASE)


def clean_text(text: str) -> str:
    """Normalize unicode, re-join words hyphenated across lines, and tidy whitespace."""
    text = unicodedata.normalize("NFKC", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _HYPHEN_BREAK.sub(r"\1\2", text)
    text = "\n".join(_SPACES.sub(" ", line).strip() for line in text.split("\n"))
    return _BLANK_LINES.sub("\n\n", text).strip()


def strip_repeated_lines(pages: list[str], threshold: float = 0.6, edge: int = 2) -> list[str]:
    """Drop running headers/footers and page numbers from multi-page documents.

    Only the first and last `edge` lines of each page are candidates, since that is
    where letterheads and footers live. A candidate recurring on at least
    `threshold` of the pages is boilerplate. Footers that carry a page number
    ("Ref 007 Page 2 of 9") change on every page, so lines mentioning "page" are
    compared with their digits masked.
    """
    split = [[ln for ln in page.splitlines() if ln.strip()] for page in pages]
    if len(pages) >= 3:
        counts: Counter[str] = Counter()
        for lines in split:
            counts.update({_shape(ln) for ln in _edges(lines, edge)})
        min_hits = max(2, int(len(pages) * threshold))
        boilerplate = {shape for shape, n in counts.items() if n >= min_hits}
        split = [
            [
                ln
                for i, ln in enumerate(lines)
                if not ((i < edge or i >= len(lines) - edge) and _shape(ln) in boilerplate)
            ]
            for lines in split
        ]
    return [_drop_page_numbers("\n".join(lines)) for lines in split]


def _edges(lines: list[str], edge: int) -> list[str]:
    return lines[:edge] + lines[-edge:]


def _shape(line: str) -> str:
    line = line.strip()
    return _DIGITS.sub("#", line) if "page" in line.lower() else line


def _drop_page_numbers(page: str) -> str:
    return "\n".join(line for line in page.splitlines() if not _PAGE_NUMBER.match(line))


def strip_quoted_reply(body: str) -> str:
    """Remove quoted history from an email body so each message is indexed once."""
    kept = []
    for line in body.splitlines():
        if re.match(r"^On .+ wrote:\s*$", line.strip()) or line.startswith("-----Original Message"):
            break
        if line.lstrip().startswith(">"):
            continue
        kept.append(line)
    return "\n".join(kept)
