"""Paragraph-aware chunking with overlap.

Chunks are sized in characters rather than model tokens so the pipeline has no
tokenizer dependency; ~1,200 chars is roughly 300 tokens of English, a good size
for keyword and embedding retrieval alike.
"""

from __future__ import annotations

from .models import Chunk


def chunk_text(text: str, max_chars: int = 1200, overlap_chars: int = 200) -> list[Chunk]:
    if max_chars <= overlap_chars:
        raise ValueError("max_chars must be larger than overlap_chars")
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    pieces: list[str] = []
    for para in paragraphs:
        pieces.extend(_split_long(para, max_chars))

    chunks: list[str] = []
    current: list[str] = []
    size = 0
    for piece in pieces:
        if current and size + len(piece) + 2 > max_chars:
            chunks.append("\n\n".join(current))
            current, size = _tail_overlap(current, overlap_chars)
        current.append(piece)
        size += len(piece) + 2
    if current:
        chunks.append("\n\n".join(current))
    return [Chunk(i, c) for i, c in enumerate(chunks)]


def _split_long(paragraph: str, max_chars: int) -> list[str]:
    """Break an oversized paragraph on word boundaries."""
    if len(paragraph) <= max_chars:
        return [paragraph]
    out, buf = [], ""
    for word in paragraph.split():
        if buf and len(buf) + len(word) + 1 > max_chars:
            out.append(buf)
            buf = word
        else:
            buf = f"{buf} {word}" if buf else word
    if buf:
        out.append(buf)
    return out


def _tail_overlap(pieces: list[str], overlap_chars: int) -> tuple[list[str], int]:
    """Carry trailing paragraphs into the next chunk so context isn't cut mid-thought."""
    carried: list[str] = []
    size = 0
    for piece in reversed(pieces):
        if size + len(piece) > overlap_chars:
            break
        carried.insert(0, piece)
        size += len(piece) + 2
    return carried, size
