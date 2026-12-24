"""Open the DuckDB store, apply migrations, and record sources."""

import csv
from dataclasses import astuple, dataclass
from datetime import date, datetime
from importlib.resources import files
from pathlib import Path

import duckdb

_SQL = files("gallium_watch") / "sql"


@dataclass(frozen=True)
class SourceDocument:
    """Field order matches the source_document table."""

    source_id: str
    source_type: str
    publisher: str
    title: str
    url: str
    published_on: date | None
    retrieved_at: datetime
    sha256: str
    raw_path: str


def connect(path: Path | str) -> duckdb.DuckDBPyConnection:
    """Open the database, creating it and applying any pending migrations."""
    if isinstance(path, Path):
        path.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(path))
    _migrate(con)
    return con


def _migrate(con: duckdb.DuckDBPyConnection) -> None:
    con.execute(
        "CREATE TABLE IF NOT EXISTS schema_migration "
        "(name VARCHAR PRIMARY KEY, applied_at TIMESTAMPTZ NOT NULL DEFAULT now())"
    )
    applied = {row[0] for row in con.execute("SELECT name FROM schema_migration").fetchall()}
    migrations = (f for f in _SQL.iterdir() if f.name.endswith(".sql"))
    for migration in sorted(migrations, key=lambda f: f.name):
        if migration.name in applied:
            continue
        with transaction(con):
            con.execute(migration.read_text(encoding="utf-8"))
            con.execute("INSERT INTO schema_migration (name) VALUES (?)", [migration.name])
    _load_countries(con)


class transaction:
    """Commit on success, roll back on any error."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con

    def __enter__(self) -> None:
        self._con.execute("BEGIN")

    def __exit__(self, exc_type: type[BaseException] | None, *_: object) -> None:
        self._con.execute("COMMIT" if exc_type is None else "ROLLBACK")


def _load_countries(con: duckdb.DuckDBPyConnection) -> None:
    text = (_SQL / "countries.csv").read_text(encoding="utf-8")
    rows = list(csv.DictReader(text.splitlines()))
    aliases = [
        (alias, row["iso3"])
        for row in rows
        for alias in [row["name"].lower(), *filter(None, row["aliases"].split("|"))]
    ]
    con.executemany(
        "INSERT INTO country VALUES (?, ?) ON CONFLICT DO NOTHING",
        [(row["iso3"], row["name"]) for row in rows],
    )
    con.executemany("INSERT INTO country_alias VALUES (?, ?) ON CONFLICT DO NOTHING", aliases)


def country_aliases(con: duckdb.DuckDBPyConnection) -> dict[str, str]:
    return dict(con.execute("SELECT alias, iso3 FROM country_alias").fetchall())


def record_source(con: duckdb.DuckDBPyConnection, source: SourceDocument) -> None:
    """Store a source once. The id contains the content hash, so a repeat is the same bytes."""
    con.execute(
        "INSERT INTO source_document VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT DO NOTHING",
        astuple(source),
    )
