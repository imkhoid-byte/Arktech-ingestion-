from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from arktech_ingest.api import create_app
from arktech_ingest.extract import HeuristicExtractor
from arktech_ingest.pipeline import Pipeline, discover


@pytest.fixture
def client(store, drop: Path) -> TestClient:
    Pipeline(store, HeuristicExtractor()).run(discover(drop))
    return TestClient(create_app(store, HeuristicExtractor()))


def test_health_reports_corpus(client: TestClient):
    body = client.get("/health").json()
    assert body["status"] == "ok"
    assert body["documents"] == 6


def test_search_and_fetch_document(client: TestClient):
    hits = client.get("/search", params={"q": "termination notice"}).json()["results"]
    assert hits[0]["doc_type"] == "contract"
    doc = client.get(f"/documents/{hits[0]['doc_id']}").json()
    assert "Polar Route Carriers Inc." in doc["extraction"]["parties"]
    assert doc["chunks"] >= 1


def test_search_requires_query(client: TestClient):
    assert client.get("/search").status_code == 422


def test_missing_document_404(client: TestClient):
    assert client.get("/documents/9999").status_code == 404


def test_upload_ingests_new_file(client: TestClient):
    files = {"file": ("handover.md", b"# Handover\nReefer 5520 needs a new door gasket.")}
    response = client.post("/ingest", files=files)
    assert response.status_code == 201
    assert response.json()["status"] == "ingested"
    assert client.get("/search", params={"q": "gasket"}).json()["results"]


def test_upload_rejects_unsupported_and_corrupt(client: TestClient):
    assert client.post("/ingest", files={"file": ("a.exe", b"MZ")}).status_code == 415
    bad_pdf = {"file": ("x.pdf", b"%PDF-1.7 garbage")}
    assert client.post("/ingest", files=bad_pdf).status_code == 422
