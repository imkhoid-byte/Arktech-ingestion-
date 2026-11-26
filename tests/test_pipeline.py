"""End-to-end behaviour of the pipeline against the sample customer drop."""

from pathlib import Path

from arktech_ingest.models import Extraction, RawDocument
from arktech_ingest.pipeline import Pipeline, discover
from arktech_ingest.store import Store


def statuses(report) -> dict[str, str]:
    return {Path(r.source_path).name: r.status for r in report.results}


def test_full_drop_ingests_dedupes_and_isolates_failures(pipeline: Pipeline, drop: Path):
    report = pipeline.run(discover(drop))
    s = statuses(report)

    assert s["polar_route_msa.pdf"] == "ingested"
    assert s["invoices_q3.csv"] == "ingested"
    assert s["invoices_q3_FINAL.csv"] == "duplicate"
    assert s["bill_of_lading_0918.pdf"] == "failed"
    assert s["carrier_scorecard.pdf"] == "failed"
    assert s["dock_photo.jpg"] == "failed"
    assert report.count("ingested") == 6

    types = {d["title"]: d["doc_type"] for d in pipeline.store.list_documents()}
    assert sorted(types.values()) == ["contract", "email", "email", "invoice", "note", "report"]


def test_rerun_is_idempotent(pipeline: Pipeline, drop: Path):
    pipeline.run(discover(drop))
    before = pipeline.store.stats()
    second = pipeline.run(discover(drop))
    assert second.count("ingested") == 0
    assert second.count("unchanged") == 6
    assert pipeline.store.stats() == before


def test_changed_file_is_reindexed_without_stale_chunks(pipeline: Pipeline, drop: Path):
    notes = drop / "ops" / "fresno_site_notes.txt"
    pipeline.run(discover(drop))
    assert pipeline.store.search("heated gloves")

    notes.write_text("Dock doors replaced. Nothing else to report.")
    report = pipeline.run([notes])
    assert report.results[0].status == "updated"
    assert pipeline.store.search("heated gloves") == []
    assert pipeline.store.search("dock doors replaced")[0].source_path == str(notes)


def test_extractor_exception_does_not_abort_batch(store: Store, drop: Path):
    class Flaky:
        name = "flaky"

        def extract(self, doc: RawDocument) -> Extraction:
            if doc.media_type == "application/pdf":
                raise TimeoutError("upstream timed out")
            return Extraction(
                doc_type="other",
                title="t",
                summary="s",
                parties=[],
                dates=[],
                amounts=[],
                action_items=[],
            )

    report = Pipeline(store, Flaky()).run(discover(drop))
    msa = next(r for r in report.results if r.source_path.endswith("polar_route_msa.pdf"))
    assert msa.status == "failed" and "TimeoutError" in msa.detail
    assert report.count("ingested") == 5


def test_search_ranks_relevant_documents(pipeline: Pipeline, drop: Path):
    pipeline.run(discover(drop))
    hits = pipeline.store.search("alternator connector root cause")
    assert hits[0].doc_type == "report"
    invoices = pipeline.store.search("Kältetechnik", doc_type="invoice")
    assert [Path(h.source_path).name for h in invoices] == ["invoices_q3.csv"]
    assert "[Kältetechnik]" in invoices[0].snippet


def test_hidden_files_are_skipped(drop: Path):
    (drop / ".DS_Store").write_bytes(b"\0\0")
    assert all(".DS_Store" not in str(p) for p in discover(drop))
