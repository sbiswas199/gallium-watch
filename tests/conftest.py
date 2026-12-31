import json
from collections.abc import Iterator
from pathlib import Path

import duckdb
import pytest

from gallium_watch import db
from gallium_watch.config import MineralConfig, load_mineral
from gallium_watch.graph import build, metrics
from gallium_watch.ingest import census, companies, usgs

ROOT = Path(__file__).parent.parent
FIXTURES = ROOT / "tests" / "fixtures"


@pytest.fixture
def mineral() -> MineralConfig:
    return load_mineral(ROOT / "config" / "minerals" / "gallium.yaml")


@pytest.fixture
def con() -> Iterator[duckdb.DuckDBPyConnection]:
    with db.connect(":memory:") as connection:
        yield connection


def wafers() -> bytes:
    """Made-up wafer imports: Taiwan 60, Japan 30 and Germany 10, in dollars, by the end of 2024."""
    header = json.loads((FIXTURES / "census_gallium_metal_2024.json").read_bytes())[0]
    rows = [
        ("-", "TOTAL FOR ALL COUNTRIES", 100),
        ("5830", "TAIWAN", 60),
        ("5880", "JAPAN", 30),
        ("4280", "GERMANY", 10),
    ]
    values = [
        {
            "CTY_CODE": code, "CTY_NAME": name, "SUMMARY_LVL": "DET", "UNIT_QY1": "KG",
            "CON_QY1_MO": "1", "CON_QY1_MO_FLAG": "-", "CON_VAL_MO": str(value),
            "I_COMMODITY": "3818000010", "COMM_LVL": "HS10", "time": "2024-12",
        }
        for code, name, value in rows
    ]  # fmt: skip
    return json.dumps([header, *([row[name] for name in header] for row in values)]).encode()


@pytest.fixture
def stored(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path
) -> duckdb.DuckDBPyConnection:
    usgs.ingest(
        con,
        mineral=mineral,
        release=mineral.usgs.release(None),
        file_name="excerpt.csv",
        content=(FIXTURES / "usgs_mcs2026_excerpt.csv").read_bytes(),
        data_dir=tmp_path,
    )
    metal = (FIXTURES / "census_gallium_metal_2024.json").read_bytes()
    for code, content in zip(mineral.us_import_codes, (metal, wafers()), strict=False):
        census.ingest(
            con, mineral=mineral, code=code, year=2024, content=content, data_dir=tmp_path
        )
    company_list = companies.load(ROOT / "config" / "companies" / "gallium.yaml")
    companies.ingest(con, company_list=company_list, data_dir=tmp_path)
    return con


@pytest.fixture
def graph(stored: duckdb.DuckDBPyConnection, mineral: MineralConfig) -> metrics.Graph:
    for _ in range(2):  # Building again replaces the graph instead of adding to it.
        build.build(stored, mineral)
    return build.load(stored, mineral.id)
