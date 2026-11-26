"""Generate the binary / oddly-encoded sample files in samples/customer_drop.

The fictional customer is "Halcyon Cold Chain", a refrigerated-freight operator.
Text files (emails, notes) are committed as-is; this script produces the files
that are awkward to hand-write: PDFs and a Windows-1252 CSV.

    python scripts/make_samples.py
"""

from __future__ import annotations

import shutil
from pathlib import Path

from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas

DROP = Path(__file__).resolve().parent.parent / "samples" / "customer_drop"

MSA_PAGES = [
    [
        "MASTER SERVICES AGREEMENT",
        'This Master Services Agreement (the "Agreement") is entered into on March 3, 2026',
        'between Halcyon Cold Chain LLC ("Customer") and Polar Route Carriers Inc.',
        '(hereinafter "Carrier"). The Agreement is effective as of 2026-04-01.',
        "",
        "1. SERVICES. Carrier shall provide temperature-controlled linehaul transport",
        "between the Reno, NV and Fresno, CA distribution centers, maintaining cargo",
        "between 1 and 4 degrees Celsius at all times.",
        "",
        "2. FEES. Customer shall pay a fixed monthly fee of $48,500.00 plus a fuel",
        "surcharge indexed to the DOE diesel average. Invoices are due net 30.",
    ],
    [
        "3. SERVICE LEVELS. On-time delivery must meet or exceed 97% per calendar month.",
        "For each temperature excursion longer than 30 minutes, Carrier shall credit",
        "Customer $2,500.00 and provide a root cause report within 5 business days.",
        "",
        "4. TERM AND TERMINATION. The initial term ends on 2027-03-31. Either party may",
        "terminate for convenience with 90 days written notice. Customer may terminate",
        "immediately if three or more temperature excursions occur in any quarter.",
    ],
    [
        "5. INSURANCE. Carrier shall maintain cargo insurance of not less than",
        "USD 2,000,000 per occurrence.",
        "",
        "6. GOVERNING LAW. This Agreement is governed by the laws of the State of Nevada.",
        "",
        "Signed: Dana Whitfield, COO, Halcyon Cold Chain LLC",
        "Signed: Marcus Oyelaran, VP Operations, Polar Route Carriers Inc.",
    ],
]


def make_msa(path: Path) -> None:
    c = canvas.Canvas(str(path), pagesize=LETTER)
    c.setTitle("Master Services Agreement - Polar Route Carriers")
    total = len(MSA_PAGES)
    for n, lines in enumerate(MSA_PAGES, 1):
        # Running header/footer: the pipeline should strip these as boilerplate.
        c.setFont("Helvetica-Bold", 9)
        c.drawString(72, 750, "HALCYON COLD CHAIN LLC - CONFIDENTIAL")
        c.setFont("Helvetica", 10)
        y = 710
        for line in lines:
            c.drawString(72, y, line)
            y -= 16
        c.setFont("Helvetica", 8)
        c.drawString(72, 40, "Contract ref HCC-MSA-2026-007")
        c.drawString(500, 40, f"Page {n} of {total}")
        c.showPage()
    c.save()


def make_scanned_pdf(path: Path) -> None:
    """A page with only drawn shapes and no text layer, like an un-OCR'd scan."""
    c = canvas.Canvas(str(path), pagesize=LETTER)
    for i in range(40):
        c.rect(72 + (i % 8) * 55, 600 - (i // 8) * 40, 45, 25, fill=i % 2)
    c.showPage()
    c.save()


INVOICE_ROWS = [
    ("invoice_id", "vendor", "issue_date", "due_date", "amount", "currency", "status", "notes"),
    (
        "INV-30117",
        "Polar Route Carriers Inc.",
        "2026-07-01",
        "2026-07-31",
        "48500.00",
        "USD",
        "paid",
        "",
    ),
    (
        "INV-30188",
        "Polar Route Carriers Inc.",
        "2026-08-01",
        "2026-08-31",
        "51210.40",
        "USD",
        "paid",
        "fuel surcharge spike",
    ),
    (
        "INV-30254",
        "Polar Route Carriers Inc.",
        "2026-09-01",
        "2026-10-01",
        "53980.15",
        "USD",
        "disputed",
        "excursion credit of $2,500 not applied",
    ),
    (
        "EU-7781",
        "Kältetechnik Nord GmbH",
        "2026-09-12",
        "2026-10-12",
        "8940.00",
        "EUR",
        "open",
        "compressor service – Fresno DC",
    ),
]


def make_invoices(path: Path) -> None:
    # Semicolon-delimited and cp1252-encoded: what a European Excel export looks like.
    lines = [";".join(row) for row in INVOICE_ROWS]
    path.write_bytes(("\r\n".join(lines) + "\r\n").encode("cp1252"))


def main() -> None:
    (DROP / "contracts").mkdir(parents=True, exist_ok=True)
    (DROP / "finance").mkdir(exist_ok=True)
    (DROP / "scans").mkdir(exist_ok=True)
    (DROP / "misc").mkdir(exist_ok=True)

    make_msa(DROP / "contracts" / "polar_route_msa.pdf")
    make_scanned_pdf(DROP / "scans" / "bill_of_lading_0918.pdf")
    make_invoices(DROP / "finance" / "invoices_q3.csv")
    # Someone re-exported the same file under another name.
    shutil.copy(DROP / "finance" / "invoices_q3.csv", DROP / "finance" / "invoices_q3_FINAL.csv")
    # A truncated download.
    (DROP / "misc" / "carrier_scorecard.pdf").write_bytes(b"%PDF-1.7\n1 0 obj\n<< /Type")
    print(f"samples written to {DROP}")


if __name__ == "__main__":
    main()
