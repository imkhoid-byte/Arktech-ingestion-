"""Data contracts shared by every pipeline stage.

The `Extraction` schema is the single source of truth for structured fields: it is
handed to Claude as the structured-output schema *and* produced by the offline
heuristic extractor, so downstream code never cares which extractor ran.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

DocType = Literal["invoice", "contract", "email", "report", "spreadsheet", "note", "other"]


class DateMention(BaseModel):
    label: str = Field(description="What the date refers to, e.g. 'effective date', 'due date'.")
    date: str = Field(description="ISO 8601 date (YYYY-MM-DD).")


class AmountMention(BaseModel):
    label: str = Field(description="What the amount refers to, e.g. 'total due', 'monthly fee'.")
    amount: float
    currency: str = Field(description="ISO 4217 code, e.g. USD, EUR.")


class Extraction(BaseModel):
    """Structured fields pulled out of one document."""

    doc_type: DocType
    title: str = Field(description="Short human-readable title for the document.")
    summary: str = Field(description="Two or three sentence factual summary.")
    parties: list[str] = Field(description="Organizations or people the document is between/about.")
    dates: list[DateMention]
    amounts: list[AmountMention]
    action_items: list[str] = Field(description="Explicit follow-ups, obligations or deadlines.")


@dataclass
class RawDocument:
    """Output of a loader: plain text plus whatever metadata the format exposed."""

    source_path: str
    text: str
    media_type: str
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass
class Chunk:
    ordinal: int
    text: str


@dataclass
class FileResult:
    source_path: str
    status: Literal["ingested", "updated", "unchanged", "duplicate", "failed"]
    detail: str = ""
    doc_id: int | None = None


@dataclass
class RunReport:
    extractor: str
    results: list[FileResult] = field(default_factory=list)
    seconds: float = 0.0

    def count(self, status: str) -> int:
        return sum(1 for r in self.results if r.status == status)

    def to_dict(self) -> dict:
        statuses = ["ingested", "updated", "unchanged", "duplicate", "failed"]
        return {
            "extractor": self.extractor,
            "seconds": round(self.seconds, 3),
            "totals": {s: self.count(s) for s in statuses},
            "files": [r.__dict__ for r in self.results],
        }
