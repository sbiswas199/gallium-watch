"""One monitoring run: collect reports that are not in the log, sort them, and add them to it."""

import logging
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path

import duckdb
import httpx
from pydantic import HttpUrl, ValidationError

from gallium_watch.agent.analyst import Complete, Usage
from gallium_watch.config import MineralConfig
from gallium_watch.ingest import federal_register
from gallium_watch.monitor import classify, gdelt, log
from gallium_watch.monitor.classify import Item
from gallium_watch.monitor.log import Entry, Origin

FIRST_RUN_DAYS = 88
"""How far back to look when the log is empty. GDELT holds 3 months."""
OVERLAP_DAYS = 3
"""Look this far behind the newest logged report, because some arrive late."""
KNOWN_DAYS = 45
"""A new report can join an event that was in the news this recently."""

_log = logging.getLogger(__name__)


@dataclass
class Result:
    entries: list[Entry] = field(default_factory=list)
    """What this run added to the log."""
    failures: list[str] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)


def run(
    con: duckdb.DuckDBPyConnection,
    client: httpx.Client,
    complete: Complete,
    *,
    mineral: MineralConfig,
    log_path: Path,
    data_dir: Path,
    now: datetime,
    model: str,
) -> Result:
    """Add new reports to the log and load it. A source that fails does not stop the other."""
    result = Result()
    logged = log.read(log_path)
    collectors: list[Callable[[], Iterable[Item]]] = [
        lambda: _news(client, mineral, _since(logged, "news", now), now),
        lambda: _regulations(
            con, client, mineral, data_dir, _since(logged, "federal_register", now)
        ),
    ]
    items: dict[str, Item] = {}
    for collect in collectors:
        try:
            items |= {item.id: item for item in collect()}
        except (RuntimeError, httpx.HTTPError) as error:
            _log.warning("%s", error)
            result.failures.append(str(error))
    seen = {entry.id for entry in logged}
    new = sorted(
        (item for item in items.values() if item.id not in seen), key=lambda i: (i.published, i.id)
    )
    labels = log.node_labels(con, mineral.id)
    for start in range(0, len(new), classify.BATCH):
        batch = new[start : start + classify.BATCH]
        try:
            entries = classify.classify(
                complete,
                batch,
                known=_recent_events(logged, batch[0].published),
                labels=labels,
                mineral_name=mineral.name,
                model=model,
                today=now.date(),
                usage=result.usage,
            )
        except classify.ClassifyError as error:
            result.failures.append(str(error))
            break  # The next run picks these up again.
        log.append(log_path, entries)
        logged += entries
        result.entries += entries
    log.ingest(con, mineral_id=mineral.id, entries=logged, data_dir=data_dir)
    return result


def _since(logged: Sequence[Entry], origin: Origin, now: datetime) -> date:
    earliest = now.date() - timedelta(days=FIRST_RUN_DAYS)
    newest = max((e.published for e in logged if e.origin == origin), default=None)
    return max(earliest, newest - timedelta(days=OVERLAP_DAYS)) if newest else earliest


def _recent_events(logged: Sequence[Entry], before: date) -> list[Entry]:
    oldest = before - timedelta(days=KNOWN_DAYS)
    recent = {entry.event for entry in logged if entry.event and entry.published >= oldest}
    return [entry for entry in logged if entry.label and entry.id in recent]


def _news(client: httpx.Client, mineral: MineralConfig, since: date, now: datetime) -> list[Item]:
    start = datetime.combine(since, time(), UTC)
    return [
        Item("news", article.seen_at.date(), article.domain, article.title, article.url)
        for article in gdelt.fetch(client, mineral.news.query, since=start, until=now)
        if article.title and _is_web_address(article.url)
    ]


def _is_web_address(url: str) -> bool:
    try:
        HttpUrl(url)
    except ValidationError:
        return False
    return True


def _regulations(
    con: duckdb.DuckDBPyConnection,
    client: httpx.Client,
    mineral: MineralConfig,
    data_dir: Path,
    since: date,
) -> list[Item]:
    records = federal_register.fetch(client, mineral.federal_register)
    federal_register.ingest(con, mineral=mineral, records=records, data_dir=data_dir)
    rows = con.execute(
        "SELECT publication_date, title, html_url, "
        "concat_ws(' ', document_type, action, left(abstract, 800), left(excerpt, 800)) "
        "FROM regulatory_document_current "
        "WHERE mineral_id = ? AND NOT is_incidental AND publication_date >= ?",
        [mineral.id, since],
    ).fetchall()
    return [
        Item("federal_register", day, "Office of the Federal Register", title, url, text)
        for day, title, url, text in rows
    ]
