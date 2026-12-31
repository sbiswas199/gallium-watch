"""Most rows here are made up in the shape Census returns, and are not real trade figures.

The fixture is a real response, saved unchanged.
"""

import json
from pathlib import Path

import duckdb
import httpx
import pytest

from gallium_watch import cli
from gallium_watch.config import MineralConfig
from gallium_watch.ingest import census

HEADER = [
    "CTY_CODE", "CTY_NAME", "SUMMARY_LVL", "UNIT_QY1", "CON_QY1_MO", "CON_QY1_MO_FLAG",
    "CON_VAL_MO", "I_COMMODITY", "COMM_LVL", "time",
]  # fmt: skip
FIXTURE = Path(__file__).parent / "fixtures" / "census_gallium_metal_2024.json"
CODE = "8112921000"
TOTAL = "TOTAL FOR ALL COUNTRIES"


def record(
    cty: str,
    name: str,
    value: int,
    *,
    quantity: int = 10,
    level: str = "DET",
    unit: str = "KG",
    flag: str = "-",
    month: str = "2024-01",
) -> list[str | None]:
    return [cty, name, level, unit, str(quantity), flag, str(value), CODE, "HS10", month]


def response(*records: list[str | None]) -> bytes:
    return json.dumps([HEADER, *records]).encode()


def run(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, data_dir: Path, content: bytes
) -> census.IngestResult:
    return census.ingest(
        con,
        mineral=mineral,
        code=mineral.us_import_codes[0],
        year=2024,
        content=content,
        data_dir=data_dir,
    )


def test_ingest_keeps_countries_and_cites_the_raw_row(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path
) -> None:
    content = response(
        record("-", TOTAL, 500),
        record("4XXX", "EUROPE", 200, level="CGP"),
        record("0003", "EUROPEAN UNION", 200, level="CGP"),
        record("4280", "GERMANY", 200, quantity=2),
        record("5800", "KOREA, SOUTH", 300, quantity=3),
    )
    result = run(con, mineral, tmp_path, content)
    rows = con.execute(
        "SELECT source_row, partner_iso3, quantity_kg, value_usd, raw_path, url "
        "FROM trade_flow JOIN source_document USING (source_id) ORDER BY source_row"
    ).fetchall()
    assert [row[:4] for row in rows] == [(4, "DEU", 2.0, 200.0), (6, "KOR", 3.0, 300.0)]
    saved = json.loads((tmp_path / rows[0][4]).read_bytes())
    assert [saved[row[0] - 1][1] for row in rows] == ["GERMANY", "KOREA, SOUTH"]
    assert "key=" not in rows[0][5]
    assert result.unknown_partners == []


def test_missing_and_non_kilogram_quantities_are_not_reported_as_kilograms(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path
) -> None:
    content = response(
        record("-", TOTAL, 6),
        record("5700", "CHINA", 1, quantity=0),
        record("5880", "JAPAN", 2, quantity=0, flag="M"),
        record("4280", "GERMANY", 3, quantity=7, unit="NO"),
    )
    run(con, mineral, tmp_path, content)
    rows = con.execute(
        "SELECT partner_iso3, quantity, quantity_unit, quantity_kg FROM trade_flow "
        "ORDER BY source_row"
    ).fetchall()
    assert rows == [("DEU", 7.0, "NO", None), ("CHN", 0.0, "KG", 0.0), ("JPN", None, "KG", None)]


def test_unknown_partner_is_kept_and_reported(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path
) -> None:
    content = response(record("-", TOTAL, 1), record("9999", "ATLANTIS", 1))
    result = run(con, mineral, tmp_path, content)
    assert (result.rows, result.unknown_partners) == (1, ["ATLANTIS"])


@pytest.mark.parametrize("records", [[record("-", TOTAL, 9)], []], ids=["mismatch", "no total"])
def test_countries_must_add_up_to_the_published_total(
    con: duckdb.DuckDBPyConnection,
    mineral: MineralConfig,
    tmp_path: Path,
    records: list[list[str | None]],
) -> None:
    with pytest.raises(ValueError, match="published total"):
        run(con, mineral, tmp_path, response(*records, record("5700", "CHINA", 5)))


def test_the_same_records_in_another_order_are_not_a_revision(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path
) -> None:
    records = [record("-", TOTAL, 3), record("5700", "CHINA", 1), record("4280", "GERMANY", 2)]
    first = run(con, mineral, tmp_path, response(*records))
    second = run(con, mineral, tmp_path, response(*reversed(records)))
    assert first == second
    assert con.execute("SELECT count(*) FROM trade_flow").fetchone() == (2,)


def test_current_view_uses_only_the_newest_revision(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path
) -> None:
    for value in (100, 120):
        content = response(record("-", TOTAL, value), record("5700", "CHINA", value))
        run(con, mineral, tmp_path, content)
        run(con, mineral, tmp_path, content)
    counts = con.execute(
        "SELECT (SELECT count(*) FROM trade_flow), (SELECT sum(value_usd) FROM trade_flow_current)"
    ).fetchone()
    assert counts == (2, 120.0)


def test_real_2024_response_matches_usgs(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path
) -> None:
    """USGS publishes 11,000 kg at $439 per kilogram for 2024."""
    result = run(con, mineral, tmp_path, FIXTURE.read_bytes())
    totals = con.execute(
        "SELECT sum(quantity_kg), round(sum(value_usd) / sum(quantity_kg)) FROM trade_flow_current"
    ).fetchone()
    assert (result.rows, result.unknown_partners) == (81, [])
    assert totals == (10994.0, 439.0)


def fetch_with(reply: httpx.Response) -> bytes | None:
    with httpx.Client(transport=httpx.MockTransport(lambda _: reply)) as client:
        return census.fetch(client, code=CODE, year=2024, api_key="secret")


def test_fetch_retries_a_busy_server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(census, "_RETRY_WAITS", (0.0, 0.0))
    replies = [httpx.Response(503, text="busy"), httpx.Response(204)]
    with httpx.Client(transport=httpx.MockTransport(lambda _: replies.pop(0))) as client:
        assert census.fetch(client, code=CODE, year=2024, api_key="secret") is None
    with pytest.raises(RuntimeError, match="HTTP 503"):
        fetch_with(httpx.Response(503, text="busy"))


def test_fetch_treats_no_content_as_no_records() -> None:
    assert fetch_with(httpx.Response(204)) is None


@pytest.mark.parametrize(
    "reply",
    [
        httpx.Response(400, text="error: bad request for key=secret"),
        httpx.Response(302, headers={"location": "https://api.census.gov/data/invalid_key.html"}),
        httpx.Response(200, html="<title>Invalid Key</title>"),
    ],
)
def test_fetch_errors_do_not_leak_the_key(reply: httpx.Response) -> None:
    with pytest.raises(RuntimeError) as caught:
        fetch_with(reply)
    assert "secret" not in str(caught.value)


def test_cli_explains_a_missing_key(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CENSUS_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="key_signup"):
        cli.main(["--data-dir", str(tmp_path), "ingest-trade"])
