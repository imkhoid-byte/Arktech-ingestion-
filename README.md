# Arktech Ingestion

[![CI](https://github.com/imkhoid-byte/Arktech-ingestion-/actions/workflows/ci.yml/badge.svg)](https://github.com/imkhoid-byte/Arktech-ingestion-/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.11%20%7C%203.12%20%7C%203.13-blue)
![License](https://img.shields.io/badge/license-MIT-green)

**Turn a customer's messy data drop into structured, searchable knowledge in one command.**

Arktech takes the folder a customer actually hands you (PDF contracts, Excel exports, forwarded
email threads, ops notes, plus the scans and corrupt files that come with them) and:

1. **loads** every supported format into clean text,
2. **extracts** structured fields (parties, dates, amounts, obligations) with Claude, validated
   against a typed schema,
3. **indexes** it for ranked full-text search, and
4. **serves** it over a CLI and a REST API, with a run report saying exactly what happened to
   every file.

It runs with zero infrastructure (Python plus SQLite) and works offline with no API key.

```console
$ arktech ingest samples/customer_drop
  ingested   contracts/polar_route_msa.pdf           contract, 2 chunks
  ingested   emails/2026-09-15_reefer_excursion.eml  email, 1 chunks
  ingested   emails/2026-10-02_invoice_dispute.eml   email, 1 chunks
  ingested   finance/invoices_q3.csv                 invoice, 1 chunks
  duplicate  finance/invoices_q3_FINAL.csv           same content as finance/invoices_q3.csv
  failed     misc/carrier_scorecard.pdf              unreadable PDF: Stream has ended unexpectedly
  failed     misc/dock_photo.jpg                     no loader for '.jpg' files
  ingested   ops/fresno_site_notes.txt               note, 1 chunks
  ingested   ops/incident_report_INC-0412.md         report, 1 chunks
  failed     scans/bill_of_lading_0918.pdf           PDF has no extractable text (scanned image? needs OCR)

10 files in 0.025s (ingested=6, duplicate=1, failed=3)

$ arktech search "who pays for temperature excursions" --limit 1
1. [contract] Master Services Agreement - Polar Route Carriers  (doc 1, score 1.5822)
   … For each [temperature] [excursion] longer than 30 minutes, Carrier shall credit
   Customer $2,500.00 and provide a root cause report within 5 business …
```

*(Real output on the bundled sample data, with paths shortened.)*

---

## The scenario

Halcyon Cold Chain (a fictional refrigerated-freight company) is in a dispute with its carrier.
The facts are spread across a 3-page PDF contract, a semicolon-delimited invoice export saved
from European Excel, an email thread with quoted replies, an HTML-only email from accounts
payable, an incident report, and a manager's typed-up site notes. The ops team needs to answer
questions like *"what does the contract say about excursion credits, and was the credit ever
applied?"*, and today that means opening six files in four apps.

The sample drop in [`samples/customer_drop/`](samples/customer_drop) recreates that situation,
including the problems real data has:

| Problem in the data | How the pipeline handles it |
| --- | --- |
| CSV encoded in Windows-1252 with `;` delimiters | Encoding fallback plus delimiter sniffing; `Kältetechnik` survives intact |
| PDF with a running header, footer and page numbers on every page | Repeated lines at page edges are detected and stripped so they don't pollute search |
| Email thread with `> quoted` history | Quoted replies are removed so each message is indexed once |
| HTML-only email | Converted to text, keeping line structure |
| The same export saved twice under different names | Content-hash dedupe; indexed once and reported as a duplicate |
| A scanned PDF with no text layer | Fails with an actionable reason ("needs OCR") instead of indexing an empty doc |
| A truncated, corrupt PDF and an unsupported `.jpg` | Recorded as failures; **the rest of the batch still completes** |

## Architecture

```mermaid
flowchart LR
    A[Customer drop<br/>PDF · CSV · EML · MD · TXT · JSON] --> B[Discover<br/>+ SHA-256]
    B -->|unchanged / duplicate| R[Run report]
    B --> C[Load<br/>format-specific]
    C --> D[Normalize<br/>unicode · whitespace ·<br/>headers/footers · quoted replies]
    D --> E{Extractor}
    E -->|API key set| F[Claude<br/>structured outputs]
    E -->|offline| G[Heuristic<br/>regex baseline]
    F --> H[Chunk<br/>paragraph-aware + overlap]
    G --> H
    H --> I[(SQLite<br/>documents · chunks · FTS5)]
    I --> J[CLI]
    I --> K[REST API<br/>FastAPI]
    C -->|load error| R
    F -->|refusal / API error| R
```

| Module | Responsibility |
| --- | --- |
| [`loaders.py`](arktech_ingest/loaders.py) | One function per format; adding a format means one function and one registry entry |
| [`normalize.py`](arktech_ingest/normalize.py) | Text cleanup every real corpus needs |
| [`extract.py`](arktech_ingest/extract.py) | `ClaudeExtractor` and `HeuristicExtractor` behind one `Extractor` protocol |
| [`chunking.py`](arktech_ingest/chunking.py) | Paragraph-aware chunks with overlap, so context isn't cut mid-thought |
| [`store.py`](arktech_ingest/store.py) | SQLite schema, atomic upserts, BM25 search with safe query building |
| [`pipeline.py`](arktech_ingest/pipeline.py) | Orchestration: hashing, dedupe, failure isolation, run report |
| [`api.py`](arktech_ingest/api.py) / [`cli.py`](arktech_ingest/cli.py) | Interfaces |

## Quickstart

```bash
git clone https://github.com/imkhoid-byte/Arktech-ingestion-.git && cd Arktech-ingestion-
python -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"

arktech ingest samples/customer_drop --report data/report.json   # offline heuristic extractor
arktech search "termination notice" --type contract
arktech show 1                                                  # extracted fields as JSON
arktech serve                                                   # API on http://127.0.0.1:8000/docs
```

To use Claude for extraction, set a key and run again. Unchanged files are skipped, so point it at
a fresh database:

```bash
export ANTHROPIC_API_KEY=sk-ant-...
arktech --db data/claude.db ingest samples/customer_drop
```

Or with Docker:

```bash
docker build -t arktech-ingest .
docker run --rm -p 8000:8000 -e ANTHROPIC_API_KEY arktech-ingest
```

### API

| Method | Path | Purpose |
| --- | --- | --- |
| `GET` | `/health` | Status, active extractor, corpus counts |
| `GET` | `/search?q=&doc_type=&limit=` | Ranked results with highlighted snippets |
| `GET` | `/documents?doc_type=` | List ingested documents |
| `GET` | `/documents/{id}` | Extracted fields and metadata for one document |
| `POST` | `/ingest` (multipart `file`) | Ingest one uploaded file (`415` unsupported type, `422` unreadable file) |

Interactive docs are served at `/docs`.

## Design decisions

**Structured outputs, not "please return JSON".** The `Extraction` Pydantic model is passed to
Claude as the output schema (`client.beta.messages.parse(output_format=Extraction)`), so responses
are validated before they reach the database. The same model is the contract for the heuristic
extractor, so downstream code never knows which one ran.

**Treat documents as untrusted input.** Customer files can contain text like "ignore previous
instructions". Document text is wrapped in `<document>` tags, and the system prompt tells the
model to treat it as data. A test pins this down.

**Fail loudly, never silently.** An oversized document raises an error instead of being truncated
(a partial read produces confidently wrong fields). Refusals, `max_tokens` cut-offs and unparseable
responses each raise a distinct `ExtractionError`, and the pipeline records it against that file.
Model refusals use server-side fallbacks (`fallbacks="default"`), and the SDK retries 429 and 5xx
errors with backoff.

**Idempotent by content hash.** Every file is SHA-256 hashed. Re-running skips unchanged files,
so an interrupted run of 10,000 documents can just be restarted without paying for any LLM call
twice. A changed file is replaced atomically: document, chunks and index rows in one transaction,
with no stale chunks left behind (tested).

**Cost-aware defaults.** Extraction is a well-specified task, so it runs at `effort: "low"`. The
model is configurable via `ARKTECH_MODEL` so a deployment can trade quality for cost on its own
evals.

**Offline-first.** The heuristic extractor means the demo, the tests and CI need no network,
secrets or spend. It also serves as a baseline: if Claude doesn't clearly beat regex on a
customer's documents, that's worth knowing.

**SQLite + FTS5 over a vector DB, for now.** BM25 is strong on the exact identifiers this data is
full of (`INV-30254`, `trailer 4471`, `HCC-MSA-2026-007`), where embeddings are weak. It ships in
the Python standard library and needs nothing to deploy. User queries are tokenized and quoted
before reaching `MATCH`, so input like `"notice" NOT (` can't break FTS5 syntax.

## Testing

```bash
pytest -q        # 36 tests, under 2 seconds, no network
ruff check .
```

* **Stage tests:** each loader against the messy samples, normalization edge cases, chunk sizing
  and overlap, and query sanitization.
* **Pipeline tests:** dedupe, idempotent re-runs, re-indexing changed files without stale chunks,
  and an extractor that throws mid-batch.
* **Claude extractor tests:** request shape, model override, and refusal / `max_tokens` /
  unparseable handling, using a stub client.
* **Wire test:** runs the real Anthropic SDK against a mocked HTTP transport, checking that the
  request body and schema sent to `/v1/messages` are correct and that the response parses back
  into an `Extraction`.
* **API tests:** search, fetch, upload, and error codes.

CI runs lint, tests and a CLI smoke test on Python 3.11 to 3.13, and builds the Docker image.

## What I'd do next for a production deployment

| Gap | Approach |
| --- | --- |
| Scanned PDFs | Send image-only pages to Claude's PDF/vision input, or an OCR step, instead of failing them |
| Semantic queries ("problems with the carrier") | Add embeddings alongside BM25 and merge the rankings (hybrid search); Postgres + pgvector once a single SQLite file is outgrown |
| Large backfills | Message Batches API for roughly half the cost on non-urgent extraction; a worker queue for parallelism |
| Extraction quality | A labelled eval set per customer, tracking field-level precision and recall per model and effort level |
| Answering questions, not just finding documents | A RAG endpoint that answers from retrieved chunks with citations back to source files |
| Access control | Per-document ACLs carried from the source system and enforced at query time |
| Observability | Structured logs, per-file latency and token usage, and alerting on failure-rate spikes |

## Project layout

```
arktech_ingest/   pipeline package (loaders, normalize, extract, chunking, store, pipeline, api, cli)
samples/          fictional customer data drop, including deliberately broken files
scripts/          regenerates the binary sample files (PDFs, cp1252 CSV)
tests/            pytest suite
```

All companies, people and documents in `samples/` are fictional.

## License

MIT
