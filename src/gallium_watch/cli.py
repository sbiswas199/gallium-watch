"""Command line entry point."""

import argparse
import logging
from collections.abc import Sequence
from pathlib import Path

import httpx

from gallium_watch import db
from gallium_watch.config import load_mineral
from gallium_watch.ingest import usgs


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gallium-watch", description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/minerals/gallium.yaml"))
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="create the database and apply migrations")
    ingest = commands.add_parser("ingest-usgs", help="load USGS Mineral Commodity Summaries")
    ingest.add_argument("--edition", type=int, help="edition year (default: newest configured)")
    ingest.add_argument("--file", type=Path, help="use a CSV already downloaded from USGS")
    return parser


def main(argv: Sequence[str] | None = None) -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    args = _parser().parse_args(argv)
    mineral = load_mineral(args.config)
    db_path = args.data_dir / "watch.duckdb"

    with db.connect(db_path) as con:
        if args.command == "init":
            print(f"Database ready at {db_path}")
            return
        release = mineral.usgs.release(args.edition)
        if args.file:
            file_name, content = args.file.name, args.file.read_bytes()
        else:
            with httpx.Client(follow_redirects=True, timeout=60) as client:
                file_name, content = usgs.fetch(client, release)
        result = usgs.ingest(
            con,
            mineral=mineral,
            release=release,
            file_name=file_name,
            content=content,
            data_dir=args.data_dir,
        )
    print(f"Loaded {result.rows} {mineral.name} rows from {file_name} as {result.source_id}")


if __name__ == "__main__":
    main()
