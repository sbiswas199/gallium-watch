"""The event log: one line of JSON for every report the monitor has read, relevant or not.

The log is kept in git, because the database is rebuilt from scratch on every machine. It also stops
the monitor from paying to read the same headline twice. A wrong line can be corrected by hand.
"""

import hashlib
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal, Self

import duckdb
from pydantic import HttpUrl, model_validator

from gallium_watch import db
from gallium_watch.graph.build import PRODUCTS
from gallium_watch.ingest import excerpts
from gallium_watch.ingest.excerpts import Source, Strict

Kind = Literal["export_control", "policy", "plant_outage", "new_capacity", "market"]
Effect = Literal["tightens", "eases", "unclear"]
Origin = Literal["news", "federal_register"]


class Label(Strict):
    """What a model decided about an event."""

    kind: Kind
    effect: Effect
    nodes: tuple[str, ...]


class Entry(Strict):
    id: str
    origin: Origin
    published: date
    publisher: str
    title: str
    url: str
    reviewed: date
    model: str
    event: str | None
    """The id of the event's first report, or null when this is not a supply event."""
    label: Label | None = None
    """Only on the event's first report."""

    @model_validator(mode="after")
    def _first_report_has_the_label(self) -> Self:
        if (self.event == self.id) != (self.label is not None):
            raise ValueError("the first report of an event, and only that one, needs a label")
        return self


def report_id(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:12]


def path_for(events_dir: Path, mineral_id: str) -> Path:
    return events_dir / f"{mineral_id}.jsonl"


def read(path: Path) -> list[Entry]:
    if not path.exists():
        return []
    lines = path.read_text(encoding="utf-8").splitlines()
    entries = [Entry.model_validate_json(line) for line in lines if line.strip()]
    ids = [entry.id for entry in entries]
    if len(set(ids)) != len(ids):
        raise ValueError(f"{path} lists a report twice")
    if orphans := {e.event for e in entries if e.event} - {e.id for e in entries if e.label}:
        raise ValueError(f"{path} names events that have no first report: {sorted(orphans)}")
    return entries


def append(path: Path, entries: Iterable[Entry]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as file:
        file.writelines(entry.model_dump_json() + "\n" for entry in entries)


@dataclass(frozen=True)
class IngestResult:
    events: int
    reports: int


def ingest(
    con: duckdb.DuckDBPyConnection, *, mineral_id: str, entries: Sequence[Entry], data_dir: Path
) -> IngestResult:
    """Replace the mineral's events with those in the log."""
    reports = [entry for entry in entries if entry.event]
    sources = [
        excerpts.store(
            Source(
                publisher=entry.publisher,
                title=entry.title,
                url=HttpUrl(entry.url),
                published=entry.published,
                text_checked=False,
            ),
            kind="event",
            key=entry.id,
            quotes=[entry.title],
            reviewed_on=entry.reviewed,
            data_dir=data_dir,
        )
        for entry in reports
    ]
    events = [(e.id, mineral_id, e.label) for e in reports if e.label]
    with db.transaction(con):
        for source in sources:
            db.record_source(con, source)
        con.execute("DELETE FROM event_report WHERE mineral_id = ?", [mineral_id])
        con.execute("DELETE FROM supply_event WHERE mineral_id = ?", [mineral_id])
        for event_id, mineral, label in events:
            con.execute(
                "INSERT INTO supply_event VALUES (?, ?, ?, ?, ?)",
                [event_id, mineral, label.kind, label.effect, list(label.nodes)],
            )
        for source, entry in zip(sources, reports, strict=True):
            con.execute(
                "INSERT INTO event_report VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    *(source.source_id, mineral_id, entry.event, entry.origin),
                    *(entry.title, entry.publisher, entry.url, entry.published),
                ],
            )
    return IngestResult(len(events), len(reports))


@dataclass(frozen=True)
class Report:
    source_id: str
    origin: Origin
    title: str
    publisher: str
    url: str
    published_on: date


@dataclass(frozen=True)
class Event:
    id: str
    kind: Kind
    effect: Effect
    nodes: tuple[str, ...]
    reports: tuple[Report, ...]
    """Oldest first."""


def events(con: duckdb.DuckDBPyConnection, mineral_id: str, *, since: date) -> list[Event]:
    """Events with a report on or after the date, newest report first, with all their reports."""
    rows = con.execute(
        """
        SELECT event_id, kind, effect, nodes, r.source_id, origin, title, publisher, url,
               published_on
        FROM supply_event e JOIN event_report r USING (mineral_id, event_id)
        WHERE mineral_id = ?
        QUALIFY max(published_on) OVER (PARTITION BY event_id) >= ?
        ORDER BY max(published_on) OVER (PARTITION BY event_id) DESC, event_id,
                 published_on, r.source_id
        """,
        [mineral_id, since],
    ).fetchall()
    grouped: dict[str, Event] = {}
    for event_id, kind, effect, nodes, *report in rows:
        known = grouped.get(event_id)
        reports = (*(known.reports if known else ()), Report(*report))
        grouped[event_id] = Event(event_id, kind, effect, tuple(nodes), reports)
    return list(grouped.values())


def node_labels(con: duckdb.DuckDBPyConnection, mineral_id: str) -> dict[str, str]:
    """Every graph id an event may touch, with a readable name."""
    rows = con.execute(
        """
        SELECT 'company:' || company_id, name FROM company WHERE mineral_id = $mineral
        UNION ALL
        SELECT 'facility:' || facility_id, c.name || ', ' || f.name
        FROM facility f JOIN company c USING (mineral_id, company_id)
        WHERE mineral_id = $mineral
        UNION ALL
        SELECT 'country:' || iso3, name FROM country
        ORDER BY 1
        """,
        {"mineral": mineral_id},
    ).fetchall()
    return {f"product:{stage}": name for stage, name in PRODUCTS.items()} | dict(rows)
