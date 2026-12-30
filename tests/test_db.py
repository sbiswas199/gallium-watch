from pathlib import Path

from gallium_watch import db


def test_reopening_a_database_does_not_reapply_migrations(tmp_path: Path) -> None:
    path = tmp_path / "watch.duckdb"
    db.connect(path).close()
    with db.connect(path) as con:
        count = con.execute("SELECT count(*) FROM schema_migration").fetchone()
        tables = {row[0] for row in con.execute("SHOW TABLES").fetchall()}
    assert count == (1,)
    assert {"source_document", "usgs_observation", "trade_flow", "regulatory_document"} <= tables
