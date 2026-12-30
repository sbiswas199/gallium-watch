"""The fixture holds four real records, saved unchanged. Other records here are made up."""

import json
from pathlib import Path
from typing import Any

import duckdb
import httpx
import pytest

from gallium_watch.config import MineralConfig
from gallium_watch.ingest import federal_register

FIXTURE = Path(__file__).parent / "fixtures" / "federal_register_excerpt.json"


def real_records() -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = json.loads(FIXTURE.read_bytes())
    return records


def test_real_records_are_loaded_with_their_source(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path
) -> None:
    result = federal_register.ingest(
        con, mineral=mineral, records=real_records(), data_dir=tmp_path
    )
    rows = con.execute(
        "SELECT document_number, document_type, year(effective_date), is_incidental, "
        "url = html_url, raw_path FROM regulatory_document JOIN source_document USING (source_id) "
        "ORDER BY document_number"
    ).fetchall()
    assert result == federal_register.IngestResult(documents=4, incidental=2, added=4)
    assert [row[:5] for row in rows] == [
        ("2018-20342", "Notice", None, True, True),  # Solar panels
        ("2023-23937", "Rule", 2023, True, True),  # Island bedstraw, a plant
        ("2024-19633", "Rule", 2024, False, True),  # Export controls
        ("2026-01045", "Presidential Document", None, False, True),  # Critical mineral imports
    ]
    assert all((tmp_path / row[5]).exists() for row in rows)


def test_excerpt_has_no_markup(mineral: MineralConfig) -> None:
    record = real_records()[0] | {
        "excerpts": 'price &lt; $5 of\n <span class="match">Gallium</span> &amp; indium'
    }
    document = federal_register.parse_document(record, mineral=mineral, source_id="x")
    assert document.excerpt == "price < $5 of Gallium & indium"


@pytest.mark.parametrize(
    ("excerpt", "expected"),
    [
        ("copper indium gallium (di)selenide (CIGS)", True),
        ("Germanium-68/Gallium-68 generators", True),
        ("gallium (Ga)-68, and gallium metal", False),
        ("silver gallium selenide", False),
        ("gallium 6800 kg", False),
        ("no match shown", False),
        (None, False),
    ],
)
def test_incidental_needs_every_mention_to_be_a_listed_phrase(
    mineral: MineralConfig, excerpt: str | None, expected: bool
) -> None:
    assert federal_register.is_incidental(excerpt, mineral.federal_register) is expected


def test_repeat_run_adds_nothing_and_a_changed_document_becomes_current(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path
) -> None:
    records = real_records()
    for _ in range(2):
        result = federal_register.ingest(con, mineral=mineral, records=records, data_dir=tmp_path)
    assert result.added == 0

    records[0] = records[0] | {"title": "Corrected title"}
    result = federal_register.ingest(con, mineral=mineral, records=records, data_dir=tmp_path)
    assert result.added == 1
    assert con.execute("SELECT count(*) FROM regulatory_document").fetchone() == (5,)
    titles = con.execute("SELECT title FROM regulatory_document_current").fetchall()
    assert len(titles) == 4
    assert ("Corrected title",) in titles


def fetch_pages(mineral: MineralConfig, *replies: httpx.Response) -> list[dict[str, Any]]:
    def reply(request: httpx.Request) -> httpx.Response:
        return replies[int(request.url.params["page"]) - 1]

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        return federal_register.fetch(client, mineral.federal_register)


def page(count: int, *numbers: str) -> httpx.Response:
    results = [{"document_number": number} for number in numbers]
    return httpx.Response(200, json={"count": count, "total_pages": 2, "results": results})


def test_fetch_reads_every_page(mineral: MineralConfig) -> None:
    documents = fetch_pages(mineral, page(3, "a", "b"), page(3, "c"))
    assert [d["document_number"] for d in documents] == ["a", "b", "c"]


def test_fetch_stops_on_an_incomplete_result(mineral: MineralConfig) -> None:
    with pytest.raises(RuntimeError, match="reports 3 documents but returned 2"):
        fetch_pages(mineral, page(3, "a", "b"), page(3, "b"))


def test_fetch_reports_the_bot_check(mineral: MineralConfig) -> None:
    blocked = httpx.Response(302, headers={"location": "https://unblock.federalregister.gov/"})
    with pytest.raises(RuntimeError, match="HTTP 302"):
        fetch_pages(mineral, blocked)
