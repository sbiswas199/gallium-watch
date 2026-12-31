"""Ingest US imports by country and month from the Census Bureau's trade API.

Census is the publisher of US customs statistics. Each request covers one 10-digit
tariff code and one calendar year, and each response is stored as its own source.
"""

import hashlib
import json
import logging
import re
import time
from collections import defaultdict
from collections.abc import Mapping
from dataclasses import astuple, dataclass
from datetime import UTC, date, datetime
from pathlib import Path

import duckdb
import httpx

from gallium_watch import db
from gallium_watch.config import MineralConfig, TradeCode

log = logging.getLogger(__name__)

API_URL = "https://api.census.gov/data/timeseries/intltrade/imports/hs"

_GET = (
    "CTY_CODE",
    "CTY_NAME",
    "SUMMARY_LVL",
    "UNIT_QY1",
    "CON_QY1_MO",
    "CON_QY1_MO_FLAG",
    "CON_VAL_MO",
)
_COLUMNS = {*_GET, "I_COMMODITY", "time"}
_ALL_COUNTRIES = "-"
_RETRY_WAITS = (2.0, 5.0, 15.0)
"""Seconds between tries. Census often answers 503 for a few seconds, then recovers."""
# Schedule C country codes. Groupings such as the EU use 0003 or 4XXX.
_COUNTRY_CODE = re.compile(r"^[1-9]\d{3}$")


@dataclass(frozen=True)
class TradeFlow:
    """Field order matches the trade_flow table."""

    source_id: str
    source_row: int
    mineral_id: str
    reporter_iso3: str
    partner_iso3: str | None
    partner_raw: str
    flow: str
    basis: str
    code_system: str
    commodity_code: str
    is_exact: bool
    period_start: date
    period_months: int
    quantity: float | None
    quantity_unit: str | None
    quantity_kg: float | None
    value_usd: float


@dataclass(frozen=True)
class IngestResult:
    source_id: str
    rows: int
    unknown_partners: list[str]


def _params(code: str, year: int) -> dict[str, str]:
    return {
        "get": ",".join(_GET),
        "I_COMMODITY": code,
        "COMM_LVL": "HS10",
        "time": f"from {year}-01 to {year}-12",
    }


def query_url(code: str, year: int) -> str:
    """The request without the API key, safe to store and publish."""
    return str(httpx.URL(API_URL, params=_params(code, year)))


def fetch(client: httpx.Client, *, code: str, year: int, api_key: str) -> bytes | None:
    """Return the raw response, or None when Census has no records for that year."""
    params = {**_params(code, year), "key": api_key}
    for wait in (*_RETRY_WAITS, None):
        # Errors are raised by hand because httpx puts the full URL, with the key, in its own.
        try:
            response = client.get(API_URL, params=params)
        except httpx.HTTPError as error:
            if wait is None or not isinstance(error, httpx.TransportError):
                raise RuntimeError(f"Census request failed: {type(error).__name__}") from None
        else:
            if wait is None or response.status_code != 503:
                break
        time.sleep(wait)
    if response.status_code == 204:
        return None
    if response.is_redirect:  # Census redirects to an error page when it rejects the key.
        raise RuntimeError("Census rejected the request. Check that CENSUS_API_KEY is valid.")
    if response.status_code != 200:
        detail = response.text[:200].replace(api_key, "***")
        raise RuntimeError(f"Census returned HTTP {response.status_code}: {detail}")
    if "json" not in response.headers.get("content-type", ""):
        raise RuntimeError("Census did not return JSON. Check that CENSUS_API_KEY is valid.")
    return response.content


def sort_records(content: bytes) -> bytes:
    """Census returns the same records in varying order. Sorting them keeps the hash stable, so
    a repeat download is not mistaken for a revision."""
    header, *records = json.loads(content)
    lines = [json.dumps(row) for row in (header, *sorted(records, key=json.dumps))]
    return ("[" + ",\n".join(lines) + "]\n").encode()


def parse_response(
    content: bytes,
    *,
    mineral: MineralConfig,
    code: TradeCode,
    year: int,
    source_id: str,
    aliases: Mapping[str, str],
) -> list[TradeFlow]:
    """Keep the country rows and check that they add up to Census's own total."""
    header, *records = json.loads(content)
    if missing := _COLUMNS - set(header):
        raise ValueError(f"Census response is missing expected columns: {sorted(missing)}")

    flows: list[TradeFlow] = []
    published: dict[date, float] = {}
    for row_number, cells in enumerate(records, start=2):
        row = dict(zip(header, cells, strict=True))
        period = date.fromisoformat(f"{row['time']}-01")
        if row["I_COMMODITY"] != code.code or period.year != year:
            raise ValueError(f"row {row_number}: not the code and year that were requested")
        value = float(row["CON_VAL_MO"])
        if row["CTY_CODE"] == _ALL_COUNTRIES:
            published[period] = value
            continue
        if row["SUMMARY_LVL"] != "DET" or not _COUNTRY_CODE.match(row["CTY_CODE"]):
            continue
        # The flag is normally "-". "M" means the quantity is missing, so its number is not a zero.
        is_missing = row["CON_QY1_MO_FLAG"] == "M" or row["CON_QY1_MO"] is None
        quantity = None if is_missing else float(row["CON_QY1_MO"])
        unit = (row["UNIT_QY1"] or "").strip().upper()
        name = " ".join(row["CTY_NAME"].split())
        flows.append(
            TradeFlow(
                source_id=source_id,
                source_row=row_number,
                mineral_id=mineral.id,
                reporter_iso3="USA",
                partner_iso3=aliases.get(name.lower()),
                partner_raw=name,
                flow="import",
                basis="consumption",
                code_system=code.system,
                commodity_code=code.code,
                is_exact=code.exact,
                period_start=period,
                period_months=1,
                quantity=quantity,
                quantity_unit=unit or None,
                quantity_kg=quantity if unit == "KG" else None,
                value_usd=value,
            )
        )
    _check_totals(flows, published)
    return flows


def _check_totals(flows: list[TradeFlow], published: Mapping[date, float]) -> None:
    summed: defaultdict[date, float] = defaultdict(float)
    for flow in flows:
        summed[flow.period_start] += flow.value_usd
    for period in sorted(summed.keys() | published.keys()):
        if summed.get(period, 0.0) != published.get(period):
            raise ValueError(
                f"{period:%Y-%m}: countries add up to ${summed.get(period, 0.0):,.0f}, "
                f"but the published total is {published.get(period)}"
            )


def ingest(
    con: duckdb.DuckDBPyConnection,
    *,
    mineral: MineralConfig,
    code: TradeCode,
    year: int,
    content: bytes,
    data_dir: Path,
) -> IngestResult:
    """Store the response, with its records sorted, and replace this source's rows."""
    content = sort_records(content)
    sha256 = hashlib.sha256(content).hexdigest()
    source_id = f"census-imports-{code.code}-{year}-{sha256[:12]}"
    rows = parse_response(
        content,
        mineral=mineral,
        code=code,
        year=year,
        source_id=source_id,
        aliases=db.country_aliases(con),
    )
    if not rows:
        raise ValueError(f"no country rows for {code.code} in {year}")

    raw_path = Path("raw", "census", code.code, f"{year}-{sha256[:12]}.json")
    (data_dir / raw_path).parent.mkdir(parents=True, exist_ok=True)
    (data_dir / raw_path).write_bytes(content)

    source = db.SourceDocument(
        source_id=source_id,
        source_type="census_imports",
        publisher="U.S. Census Bureau",
        title=f"US imports for consumption, HTS {code.code}, {year}",
        url=query_url(code.code, year),
        published_on=None,
        retrieved_at=datetime.now(UTC),
        sha256=sha256,
        raw_path=raw_path.as_posix(),
    )
    placeholders = ", ".join("?" * len(TradeFlow.__dataclass_fields__))
    with db.transaction(con):
        db.record_source(con, source)
        con.execute(
            "DELETE FROM trade_flow WHERE source_id = ? AND mineral_id = ?",
            [source_id, mineral.id],
        )
        con.executemany(
            f"INSERT INTO trade_flow VALUES ({placeholders})", [astuple(r) for r in rows]
        )

    unknown = sorted({r.partner_raw for r in rows if r.partner_iso3 is None})
    if unknown:
        log.warning("partners missing from countries.csv: %s", ", ".join(unknown))
    return IngestResult(source_id=source_id, rows=len(rows), unknown_partners=unknown)
