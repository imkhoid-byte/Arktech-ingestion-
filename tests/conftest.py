import shutil
from pathlib import Path

import pytest

from arktech_ingest.extract import HeuristicExtractor
from arktech_ingest.pipeline import Pipeline
from arktech_ingest.store import Store

SAMPLES = Path(__file__).resolve().parent.parent / "samples" / "customer_drop"


@pytest.fixture
def drop(tmp_path: Path) -> Path:
    """A private copy of the sample data drop that tests may modify."""
    dest = tmp_path / "drop"
    shutil.copytree(SAMPLES, dest)
    return dest


@pytest.fixture
def store() -> Store:
    return Store(":memory:")


@pytest.fixture
def pipeline(store: Store) -> Pipeline:
    return Pipeline(store, HeuristicExtractor())
