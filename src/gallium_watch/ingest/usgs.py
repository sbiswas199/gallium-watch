"""Ingest the USGS Mineral Commodity Summaries (MCS) data release.

USGS publishes one CSV per annual edition covering every commodity, with one row
per published table cell. This module keeps the rows for one mineral.
"""

import csv
import hashlib
import io
import logging
import re
from collections.abc import Iterator, Mapping
from dataclasses import astuple, dataclass
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import httpx

from gallium_watch import db
from gallium_watch.config import MineralConfig, UsgsRelease
from gallium_watch.ingest import sciencebase

log = logging.getLogger(__name__)

# Codes defined in the data release's own metadata.
_VALUE_CODES = {
    "—": "zero",
    "–": "zero",
    "-": "zero",
    "--": "zero",
    "NA": "not_available",
    "W": "withheld",
    "s": "small",
    "E": "net_exporter",
    "XX": "not_calculable",
    "": "missing",
}
_NUMBER = re.compile(r"^-?(\d{1,3}(,\d{3})+|\d+)?(\.\d+)?$")
_BOUND = re.compile(r"^(?:[<>≤≥]|less than |more than |greater than )\s*(?=[\d.])", re.IGNORECASE)
_PERIOD = re.compile(r"^(\d{4})(?:\s*[-–—]\s*(\d{4}|\d{2}))?\s*e?$")
_COLUMNS = {
    "mcs_chapter",
    "section",
    "commodity",
    "country",
    "statistics",
    "statistics_detail",
    "unit",
    "year",
    "value",
    "notes",
    "other_notes",
}


@dataclass(frozen=True)
class Observation:
    """Field order matches the usgs_observation table."""

    source_id: str
    source_row: int
    mineral_id: str
    edition: int
    chapter: str
    section: str | None
    commodity: str | None
    area_raw: str | None
    area_type: str
    iso3: str | None
    statistic: str
    statistic_detail: str | None
    unit: str | None
    period_raw: str
    year_start: int | None
    year_end: int | None
    value_raw: str | None
    value: float | None
    value_status: str
    is_estimated: bool
    notes: str | None
    other_notes: str | None


@dataclass(frozen=True)
class IngestResult:
    source_id: str
    rows: int
    unparsed_values: int
    unknown_areas: list[str]


def parse_value(raw: str) -> tuple[float | None, str]:
    """Turn a printed cell into (value, status). Codes are never turned into numbers,
    except the dash, which USGS defines as zero."""
    text = raw.strip()
    status = _VALUE_CODES.get(text)
    if status is not None:
        return (0.0 if status == "zero" else None), status
    number, bounds = _BOUND.subn("", text)
    if any(c.isdigit() for c in number) and _NUMBER.match(number):
        return float(number.replace(",", "")), "bound" if bounds else "reported"
    return None, "unparsed"


def parse_period(raw: str) -> tuple[int | None, int | None]:
    """Parse '2025', '2025e' or a span such as '2021–24'."""
    match = _PERIOD.match(raw.strip())
    if match is None:
        return None, None
    start, end = match.groups()
    if end is None:
        return int(start), int(start)
    return int(start), int(end if len(end) == 4 else start[:2] + end)


def classify_area(raw: str, aliases: Mapping[str, str]) -> tuple[str, str | None]:
    """Return (area_type, iso3). Unrecognised names are kept and flagged, not dropped."""
    name = " ".join(raw.lower().split())
    if name in aliases:
        return "country", aliases[name]
    if name.startswith("world"):
        return "world", None
    if name.startswith("other"):
        return "other", None
    return "unknown", None


def decode(content: bytes) -> str:
    """The 2026 release is Windows-1252, although its codes include an em dash."""
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1252")


def parse_csv(
    content: bytes,
    *,
    mineral: MineralConfig,
    edition: int,
    source_id: str,
    aliases: Mapping[str, str],
) -> Iterator[Observation]:
    reader = csv.reader(io.StringIO(decode(content), newline=""))
    header = [re.sub(r"\W+", "_", name.strip().lower()) for name in next(reader, [])]
    if missing := _COLUMNS - set(header):
        raise ValueError(f"USGS file is missing expected columns: {sorted(missing)}")

    wanted = {name.casefold() for name in mineral.usgs.commodities}
    for row_number, cells in enumerate(reader, start=2):
        row = {key: cell.strip() for key, cell in zip(header, cells, strict=False)}
        if not wanted & {row.get(k, "").casefold() for k in ("mcs_chapter", "commodity")}:
            continue
        if len(cells) != len(header):
            raise ValueError(f"row {row_number}: expected {len(header)} cells, got {len(cells)}")
        value, status = parse_value(row["value"])
        year_start, year_end = parse_period(row["year"])
        area_type, iso3 = classify_area(row["country"], aliases)
        yield Observation(
            source_id=source_id,
            source_row=row_number,
            mineral_id=mineral.id,
            edition=edition,
            chapter=row["mcs_chapter"],
            section=row["section"] or None,
            commodity=row["commodity"] or None,
            area_raw=row["country"] or None,
            area_type=area_type,
            iso3=iso3,
            statistic=row["statistics"],
            statistic_detail=row["statistics_detail"] or None,
            unit=row["unit"] or None,
            period_raw=row["year"],
            year_start=year_start,
            year_end=year_end,
            value_raw=row["value"] or None,
            value=value,
            value_status=status,
            is_estimated=row["notes"].startswith("Estimated"),
            notes=row["notes"] or None,
            other_notes=row["other_notes"] or None,
        )


def fetch(client: httpx.Client, release: UsgsRelease) -> tuple[str, bytes]:
    """Download the edition's data CSV and return (file name, bytes)."""
    csvs = [
        f
        for f in sciencebase.list_files(client, release.sciencebase_item)
        if f.name.lower().endswith(".csv")
    ]
    if len(csvs) != 1:
        raise ValueError(f"expected one CSV in the release, found {[f.name for f in csvs]}")
    return csvs[0].name, sciencebase.download(client, csvs[0])


def ingest(
    con: duckdb.DuckDBPyConnection,
    *,
    mineral: MineralConfig,
    release: UsgsRelease,
    file_name: str,
    content: bytes,
    data_dir: Path,
) -> IngestResult:
    """Store the raw file and replace this source's rows for the mineral."""
    sha256 = hashlib.sha256(content).hexdigest()
    source_id = f"usgs-mcs-{release.edition}-{sha256[:12]}"
    rows = list(
        parse_csv(
            content,
            mineral=mineral,
            edition=release.edition,
            source_id=source_id,
            aliases=db.country_aliases(con),
        )
    )
    if not rows:
        raise ValueError(f"no rows for {mineral.usgs.commodities} in {file_name}")

    raw_path = Path("raw", "usgs", str(release.edition), f"{sha256[:12]}-{Path(file_name).name}")
    (data_dir / raw_path).parent.mkdir(parents=True, exist_ok=True)
    (data_dir / raw_path).write_bytes(content)

    source = db.SourceDocument(
        source_id=source_id,
        source_type="usgs_mcs",
        publisher="U.S. Geological Survey",
        title=f"Mineral Commodity Summaries {release.edition} Data Release",
        url=f"https://doi.org/{release.doi}",
        published_on=release.published,
        retrieved_at=datetime.now(UTC),
        sha256=sha256,
        raw_path=raw_path.as_posix(),
    )
    placeholders = ", ".join("?" * len(Observation.__dataclass_fields__))
    with db.transaction(con):
        db.record_source(con, source)
        con.execute(
            "DELETE FROM usgs_observation WHERE source_id = ? AND mineral_id = ?",
            [source_id, mineral.id],
        )
        con.executemany(
            f"INSERT INTO usgs_observation VALUES ({placeholders})", [astuple(r) for r in rows]
        )

    result = IngestResult(
        source_id=source_id,
        rows=len(rows),
        unparsed_values=sum(r.value_status == "unparsed" for r in rows),
        unknown_areas=sorted({r.area_raw or "(blank)" for r in rows if r.area_type == "unknown"}),
    )
    if result.unparsed_values:
        log.warning("%d values could not be parsed; see value_raw", result.unparsed_values)
    if result.unknown_areas:
        log.warning("unrecognised areas: %s", ", ".join(result.unknown_areas))
    return result
