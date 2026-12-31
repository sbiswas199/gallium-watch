import csv
import hashlib
import io
from pathlib import Path

import duckdb
import httpx
import pytest

from gallium_watch.config import MineralConfig
from gallium_watch.ingest import sciencebase, usgs

FIXTURE = Path(__file__).parent / "fixtures" / "usgs_mcs2026_excerpt.csv"
HEADER = [
    "MCS chapter", "Section", "Commodity", "Country", "Statistics", "Statistics_detail",
    "Unit", "Year", "Value", "Notes", "Other notes",
]  # fmt: skip


def make_csv(*rows: tuple[str, str, str, str]) -> bytes:
    """Build a release-shaped file from (commodity, country, year, value) tuples."""
    out = io.StringIO(newline="")
    writer = csv.writer(out)
    writer.writerow(HEADER)
    for commodity, country, year, value in rows:
        writer.writerow(
            [commodity.upper(), "World", commodity, country, "Production", "Primary",
             "kilograms", year, value, "", ""]
        )  # fmt: skip
    return out.getvalue().encode()


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("839,000", (839000.0, "reported")),
        ("0.5", (0.5, "reported")),
        (".5", (0.5, "reported")),
        ("-12", (-12.0, "reported")),
        (">50", (50.0, "bound")),
        ("Less than 1", (1.0, "bound")),
        ("—", (0.0, "zero")),
        ("NA", (None, "not_available")),
        ("W", (None, "withheld")),
        ("XX", (None, "not_calculable")),
        ("", (None, "missing")),
        ("Less than ½ unit", (None, "unparsed")),
        ("1,00", (None, "unparsed")),
    ],
)
def test_parse_value(raw: str, expected: tuple[float | None, str]) -> None:
    assert usgs.parse_value(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("2024", (2024, 2024)),
        ("2025e", (2025, 2025)),
        ("2021–24", (2021, 2024)),
        ("2021-2024", (2021, 2024)),
        ("n/a", (None, None)),
    ],
)
def test_parse_period(raw: str, expected: tuple[int | None, int | None]) -> None:
    assert usgs.parse_period(raw) == expected


def run(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, data_dir: Path, content: bytes
) -> usgs.IngestResult:
    return usgs.ingest(
        con,
        mineral=mineral,
        release=mineral.usgs.release(),
        file_name="release.csv",
        content=content,
        data_dir=data_dir,
    )


def test_ingest_keeps_only_the_mineral_and_cites_the_raw_row(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path
) -> None:
    content = make_csv(
        ("Copper", "Chile", "2024", "5,300"),
        ("Gallium", "China", "2024", "839,000"),
        ("Gallium", "World total (rounded)", "2024", "848,000"),
    )
    result = run(con, mineral, tmp_path, content)

    rows = con.execute(
        "SELECT source_row, area_type, iso3, value, raw_path FROM usgs_observation "
        "JOIN source_document USING (source_id) ORDER BY source_row"
    ).fetchall()
    assert [row[:4] for row in rows] == [
        (3, "country", "CHN", 839000.0),
        (4, "world", None, 848000.0),
    ]
    assert (tmp_path / rows[0][4]).read_bytes() == content
    assert result.unknown_areas == []


def test_ingesting_the_same_file_twice_changes_nothing(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path
) -> None:
    content = make_csv(("Gallium", "Japan", "2024", "3,000"))
    run(con, mineral, tmp_path, content)
    run(con, mineral, tmp_path, content)
    counts = con.execute(
        "SELECT (SELECT count(*) FROM source_document), (SELECT count(*) FROM usgs_observation)"
    ).fetchone()
    assert counts == (1, 1)


def test_unknown_area_is_kept_and_reported(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path
) -> None:
    result = run(con, mineral, tmp_path, make_csv(("Gallium", "Atlantis", "2024", "1")))
    assert (result.rows, result.unknown_areas) == (1, ["Atlantis"])


def test_real_2026_release_excerpt(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path
) -> None:
    """The fixture is a byte-for-byte excerpt, checked against the published PDF table."""
    result = run(con, mineral, tmp_path, FIXTURE.read_bytes())
    assert (result.rows, result.unparsed_values, result.unknown_areas) == (63, 0, [])

    production = con.execute(
        "SELECT area_raw, year_start, value, is_estimated FROM usgs_observation "
        "WHERE section LIKE 'World%' AND statistic = 'Production' AND value > 0 "
        "ORDER BY year_start, value DESC, area_raw"
    ).fetchall()
    assert production == [
        ("World total", 2024, 848000.0, False),
        ("China", 2024, 839000.0, False),
        ("Russia", 2024, 6000.0, True),
        ("Japan", 2024, 3000.0, True),
        ("China", 2025, 900000.0, True),
        ("World total", 2025, 900000.0, True),
        ("Russia", 2025, 6000.0, True),
        ("Japan", 2025, 3000.0, True),
    ]


def test_changed_columns_fail_loudly(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path
) -> None:
    with pytest.raises(ValueError, match="missing expected columns"):
        run(con, mineral, tmp_path, b"Commodity,Year\nGallium,2024\n")


@pytest.mark.parametrize("corrupt", [False, True])
def test_fetch_checks_the_published_checksum(mineral: MineralConfig, corrupt: bool) -> None:
    content = make_csv(("Gallium", "China", "2024", "1"))
    md5 = hashlib.md5(content).hexdigest()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.startswith("/catalog/item/"):
            entry = {
                "name": "data.csv",
                "url": "https://www.sciencebase.gov/catalog/file/get/x",
                "checksum": {"type": "MD5", "value": md5},
            }
            return httpx.Response(200, json={"files": [entry]})
        return httpx.Response(200, content=content + b"x" if corrupt else content)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        if corrupt:
            with pytest.raises(ValueError, match="checksum"):
                usgs.fetch(client, mineral.usgs.release())
        else:
            assert usgs.fetch(client, mineral.usgs.release()) == ("data.csv", content)


def test_a_failing_server_is_tried_again(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sciencebase, "_RETRY_WAITS", (0.0, 0.0))
    replies = [httpx.Response(502), httpx.Response(200, json={"files": []})]
    transport = httpx.MockTransport(lambda _: replies.pop(0))
    with httpx.Client(transport=transport) as client:
        assert sciencebase.list_files(client, "item") == []
    down = httpx.MockTransport(lambda _: httpx.Response(502))
    with httpx.Client(transport=down) as client, pytest.raises(httpx.HTTPStatusError):
        sciencebase.list_files(client, "item")
