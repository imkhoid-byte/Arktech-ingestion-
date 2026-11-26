"""HTTP API so a customer's apps (or an LLM agent) can query the ingested corpus."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, UploadFile

from . import __version__
from .extract import Extractor, default_extractor
from .loaders import LOADERS
from .pipeline import Pipeline
from .store import Store


def create_app(store: Store | None = None, extractor: Extractor | None = None) -> FastAPI:
    store = store or Store(os.environ.get("ARKTECH_DB", "data/arktech.db"))
    pipeline = Pipeline(store, extractor or default_extractor())
    app = FastAPI(
        title="Arktech Ingestion API",
        version=__version__,
        description="Search and inspect documents ingested from a customer data drop.",
    )

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok", "extractor": pipeline.extractor.name, **store.stats()}

    @app.get("/search")
    def search(
        q: str = Query(..., min_length=1, description="Free-text query"),
        doc_type: str | None = None,
        limit: int = Query(10, ge=1, le=50),
    ) -> dict:
        hits = store.search(q, limit=limit, doc_type=doc_type)
        return {"query": q, "results": [h.__dict__ for h in hits]}

    @app.get("/documents")
    def documents(doc_type: str | None = None) -> list[dict]:
        return store.list_documents(doc_type)

    @app.get("/documents/{doc_id}")
    def document(doc_id: int) -> dict:
        doc = store.get_document(doc_id)
        if doc is None:
            raise HTTPException(404, "document not found")
        return doc

    @app.post("/ingest", status_code=201)
    async def ingest(file: UploadFile) -> dict:
        name = Path(file.filename or "upload").name
        suffix = Path(name).suffix.lower()
        if suffix not in LOADERS:
            raise HTTPException(415, f"unsupported file type '{suffix}'")
        safe = re.sub(r"[^\w.\-]", "_", name)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / safe
            path.write_bytes(await file.read())
            result = pipeline.ingest_file(path, source_name=f"upload/{safe}")
        if result.status == "failed":
            raise HTTPException(422, result.detail)
        return result.__dict__

    return app


def app_factory() -> FastAPI:  # for `uvicorn --factory arktech_ingest.api:app_factory`
    return create_app()
