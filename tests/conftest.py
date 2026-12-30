from collections.abc import Iterator
from pathlib import Path

import duckdb
import pytest

from gallium_watch import db
from gallium_watch.config import MineralConfig, load_mineral

ROOT = Path(__file__).parent.parent


@pytest.fixture
def mineral() -> MineralConfig:
    return load_mineral(ROOT / "config" / "minerals" / "gallium.yaml")


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    with db.connect(":memory:") as connection:
        yield connection
