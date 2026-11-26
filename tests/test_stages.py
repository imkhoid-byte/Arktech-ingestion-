"""Unit tests for the individual pipeline stages."""

from pathlib import Path

import pytest

from arktech_ingest.chunking import chunk_text
from arktech_ingest.extract import HeuristicExtractor
from arktech_ingest.loaders import LoadError, UnsupportedFormat, load
from arktech_ingest.models import RawDocument
from arktech_ingest.normalize import clean_text, strip_quoted_reply, strip_repeated_lines
from arktech_ingest.store import to_fts_query

# ------------------------------------------------------------------ normalize


def test_clean_text_rejoins_hyphenation_and_collapses_whitespace():
    assert clean_text("tempera-\nture   control\r\n\n\n\nnext") == "temperature control\n\nnext"


def test_clean_text_normalizes_unicode_ligatures():
    assert clean_text("ﬁle") == "file"


def test_strip_repeated_lines_removes_headers_and_numbered_footers():
    pages = [f"ACME CONFIDENTIAL\nbody text {i}\nPage {i} of 4" for i in range(1, 5)]
    cleaned = strip_repeated_lines(pages)
    assert cleaned == [f"body text {i}" for i in range(1, 5)]


def test_strip_repeated_lines_keeps_numbered_body_lines():
    pages = [f"HEADER\nintro\nItem {i}: pallets\nmore body\nend body\nPage {i}" for i in range(4)]
    cleaned = strip_repeated_lines(pages)
    assert all(f"Item {i}: pallets" in page for i, page in enumerate(cleaned))
    assert not any("HEADER" in page or "Page" in page for page in cleaned)


def test_strip_quoted_reply_drops_history():
    body = "New message.\n\nOn Mon, 1 Jan 2026, Bob wrote:\n> old message\n> more"
    assert strip_quoted_reply(body).strip() == "New message."


# -------------------------------------------------------------------- loaders


def test_csv_loader_handles_cp1252_and_semicolons(drop: Path):
    doc = load(drop / "finance" / "invoices_q3.csv")
    assert "Kältetechnik Nord GmbH" in doc.text
    assert "compressor service – Fresno DC" in doc.text
    assert doc.metadata["rows"] == "4"
    assert "invoice_id: INV-30254" in doc.text


def test_pdf_loader_extracts_text_and_strips_boilerplate(drop: Path):
    doc = load(drop / "contracts" / "polar_route_msa.pdf")
    assert "temperature excursion" in doc.text
    assert "CONFIDENTIAL" not in doc.text
    assert "Page 2 of 3" not in doc.text
    assert doc.metadata["pages"] == "3"


def test_html_email_is_converted_to_text(drop: Path):
    doc = load(drop / "emails" / "2026-10-02_invoice_dispute.eml")
    assert "<p>" not in doc.text
    assert "INV-30254" in doc.text
    assert doc.metadata["subject"] == "Dispute: invoice INV-30254"


def test_plain_email_drops_quoted_reply(drop: Path):
    doc = load(drop / "emails" / "2026-09-15_reefer_excursion.eml")
    assert "Driver swapped to backup power" not in doc.text
    assert "root cause report" in doc.text


@pytest.mark.parametrize(
    ("relative", "error"),
    [
        ("scans/bill_of_lading_0918.pdf", LoadError),
        ("misc/carrier_scorecard.pdf", LoadError),
        ("misc/dock_photo.jpg", UnsupportedFormat),
    ],
)
def test_bad_inputs_raise_typed_errors(drop: Path, relative: str, error: type):
    with pytest.raises(error):
        load(drop / relative)


# ------------------------------------------------------------------- chunking


def test_chunks_respect_size_and_overlap():
    text = "\n\n".join(f"Paragraph {i}. " + "word " * 40 for i in range(20))
    chunks = chunk_text(text, max_chars=600, overlap_chars=250)
    assert len(chunks) > 3
    assert all(len(c.text) <= 600 for c in chunks)
    # The last paragraph of chunk N is repeated at the start of chunk N+1.
    for a, b in zip(chunks, chunks[1:], strict=False):
        assert b.text.startswith(a.text.split("\n\n")[-1])


def test_oversized_paragraph_is_split_on_words():
    chunks = chunk_text("word " * 1000, max_chars=500, overlap_chars=0 + 1)
    assert all(len(c.text) <= 500 for c in chunks)
    assert " ".join(c.text for c in chunks).split() == ["word"] * 1000


def test_empty_text_gives_no_chunks():
    assert chunk_text("   \n\n  ") == []


# ------------------------------------------------------------------ heuristic


def test_heuristic_extracts_dates_amounts_and_parties():
    doc = RawDocument(
        "x.txt",
        "Agreement between Acme Widgets Inc. and Beta Parts LLC dated March 3, 2026. "
        "Fee: $1,250.50 due 2026-04-01. Deposit EUR 900.00. Supplier must ship by Friday.",
        "text/plain",
    )
    ex = HeuristicExtractor().extract(doc)
    assert {d.date for d in ex.dates} == {"2026-03-03", "2026-04-01"}
    assert {(a.amount, a.currency) for a in ex.amounts} == {(1250.5, "USD"), (900.0, "EUR")}
    assert "Acme Widgets Inc." in ex.parties and "Beta Parts LLC" in ex.parties
    assert ex.action_items


# ------------------------------------------------------------------------ fts


def test_fts_query_neutralizes_syntax():
    assert to_fts_query('termination AND "notice" NOT (x') == '"termination" OR "notice"'
    assert to_fts_query("who pays for the excursion?") == '"pays" OR "excursion"'
    assert to_fts_query("?!") == ""
