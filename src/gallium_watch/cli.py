"""Command line entry point."""

import argparse
import logging
import os
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

import anthropic
import duckdb
import httpx

from gallium_watch import db
from gallium_watch.agent import analyst
from gallium_watch.agent.evidence import Ledger
from gallium_watch.agent.tools import Context
from gallium_watch.config import MineralConfig, load_mineral
from gallium_watch.evals import commands as eval_commands
from gallium_watch.evals import judge
from gallium_watch.graph import build, export
from gallium_watch.ingest import census, companies, federal_register, notes, usgs
from gallium_watch.monitor import brief, log, run


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="gallium-watch", description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/minerals/gallium.yaml"))
    parser.add_argument("--data-dir", type=Path, default=Path("data"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="create the database and apply migrations")
    ingest = commands.add_parser("ingest-usgs", help="load USGS Mineral Commodity Summaries")
    ingest.add_argument("--edition", type=int, help="edition year (default: newest configured)")
    ingest.add_argument("--file", type=Path, help="use a CSV already downloaded from USGS")
    commands.add_parser("ingest-trade", help="load US imports from Census (needs CENSUS_API_KEY)")
    commands.add_parser(
        "ingest-federal-register", help="load US government rules and notices that name the mineral"
    )
    commands.add_parser(
        "ingest-companies", help="load the hand-picked companies and the links between them"
    )
    commands.add_parser("ingest-notes", help="load the hand-picked background facts")
    graph = commands.add_parser(
        "build-graph", help="build the supply chain graph, its page and its chokepoint tables"
    )
    graph.add_argument("--docs-dir", type=Path, default=Path("docs"))
    monitor = commands.add_parser(
        "monitor", help="find new supply events and add them to the log (needs a Claude API key)"
    )
    events = commands.add_parser("ingest-events", help="load the event log that is in the repo")
    weekly = commands.add_parser(
        "brief", help="write the weekly disruption brief (needs a Claude API key)"
    )
    for command in (monitor, events, weekly):
        command.add_argument("--events-dir", type=Path, default=Path("events"))
    for command in (monitor, weekly):
        command.add_argument("--model", default=analyst.MODEL)
    weekly.add_argument("--briefs-dir", type=Path, default=Path("briefs"))
    question = commands.add_parser(
        "ask", help="answer a question from the store, with sources (needs a Claude API key)"
    )
    question.add_argument("question")
    question.add_argument("--model", default=analyst.MODEL)
    question.add_argument("--out", type=Path, help="also save the answer here, as .md and .json")
    check = commands.add_parser(
        "check-evals", help="check that the test set's known answers match the store (free)"
    )
    check.add_argument("--docs-dir", type=Path, default=Path("docs"))
    evals = commands.add_parser(
        "eval", help="ask the agent the test questions and grade it (costs money)"
    )
    evals.add_argument("--model", default=analyst.MODEL)
    evals.add_argument("--judge-model", default=judge.MODEL)
    evals.add_argument("--max-cost", type=float, required=True, help="stop asking at this many USD")
    evals.add_argument(
        "--only", nargs="*", default=[], help="ask only the questions with these ids"
    )
    evals.add_argument("--workers", type=int, default=4, help="questions asked at the same time")
    evals.add_argument("--out", type=Path, default=Path("data/evals/latest"))
    return parser


def _ingest_trade(con: duckdb.DuckDBPyConnection, mineral: MineralConfig, data_dir: Path) -> None:
    api_key = os.environ.get("CENSUS_API_KEY")
    if not api_key:
        raise SystemExit(
            "Set CENSUS_API_KEY first. Keys are free: https://api.census.gov/data/key_signup.html"
        )
    years = range(mineral.census.imports_since, datetime.now(UTC).year + 1)
    with httpx.Client(timeout=60) as client:
        for code in mineral.us_import_codes:
            rows = 0
            for year in years:
                content = census.fetch(client, code=code.code, year=year, api_key=api_key)
                if content is None:
                    print(f"{code.code} {year}: no records")
                    continue
                result = census.ingest(
                    con, mineral=mineral, code=code, year=year, content=content, data_dir=data_dir
                )
                rows += result.rows
            print(f"Loaded {rows} rows for {code.code} ({code.description})")


def _ingest_federal_register(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, data_dir: Path
) -> None:
    with httpx.Client(timeout=60) as client:
        records = federal_register.fetch(client, mineral.federal_register)
    result = federal_register.ingest(con, mineral=mineral, records=records, data_dir=data_dir)
    print(
        f"Loaded {result.documents} Federal Register documents that name {mineral.name.lower()}: "
        f"{result.added} new or changed, {result.incidental} name it only in passing"
    )


def _ingest_companies(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, config: Path, data_dir: Path
) -> None:
    path = config.parent.parent / "companies" / f"{mineral.id}.yaml"
    result = companies.ingest(con, company_list=companies.load(path), data_dir=data_dir)
    print(
        f"Loaded {result.companies} companies and {result.links} links, "
        f"citing {result.sources} sources"
    )


def _ingest_notes(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, config: Path, data_dir: Path
) -> None:
    path = config.parent.parent / "notes" / f"{mineral.id}.yaml"
    result = notes.ingest(con, note_list=notes.load(path), data_dir=data_dir)
    print(f"Loaded {result.notes} background notes, citing {result.sources} sources")


@contextmanager
def _claude_errors() -> Iterator[None]:
    """Turn what can go wrong with the Claude API into a one-line message."""
    try:
        yield
    except anthropic.AuthenticationError:
        raise SystemExit("Claude rejected the API key. Check ANTHROPIC_API_KEY.") from None
    except anthropic.APIError as error:
        raise SystemExit(f"The Claude API request failed: {error.message}") from None
    except TypeError as error:  # The SDK's own error when it finds no key.
        if "authentication" not in str(error):
            raise
        raise SystemExit(
            "Set ANTHROPIC_API_KEY first. Keys: https://platform.claude.com/settings/keys"
        ) from None
    except analyst.AgentError as error:
        raise SystemExit(str(error)) from None


def _print_usage(usage: analyst.Usage) -> None:
    print("Usage:", ", ".join(f"{name} {n:,}" for name, n in vars(usage).items()))


def _context(con: duckdb.DuckDBPyConnection, mineral: MineralConfig) -> Context:
    graph = build.load(con, mineral.id)
    if not graph:
        raise SystemExit("The graph is empty. Run the ingests and build-graph first.")
    return Context(con, mineral, graph, Ledger(con))


def _ingest_events(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, events_dir: Path, data_dir: Path
) -> None:
    entries = log.read(log.path_for(events_dir, mineral.id))
    result = log.ingest(con, mineral_id=mineral.id, entries=entries, data_dir=data_dir)
    print(f"Loaded {result.events} events with {result.reports} reports")


def _monitor(
    con: duckdb.DuckDBPyConnection,
    mineral: MineralConfig,
    model: str,
    events_dir: Path,
    data_dir: Path,
) -> None:
    client = anthropic.Anthropic()
    with _claude_errors(), httpx.Client(timeout=60) as web:
        result = run.run(
            con,
            web,
            client.messages.create,
            mineral=mineral,
            log_path=log.path_for(events_dir, mineral.id),
            data_dir=data_dir,
            now=datetime.now(UTC),
            model=model,
        )
    for entry in result.entries:
        what = f"{entry.label.kind}, {entry.label.effect}" if entry.label else "same event"
        print(f"{entry.published} [{what if entry.event else 'not an event'}] {entry.title}")
    new = sum(entry.label is not None for entry in result.entries)
    print(f"Read {len(result.entries)} new reports and found {new} new events")
    _print_usage(result.usage)
    if result.failures:
        raise SystemExit("Incomplete run: " + "; ".join(result.failures))


def _brief(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, model: str, briefs_dir: Path
) -> None:
    context = _context(con, mineral)
    client = anthropic.Anthropic()
    with _claude_errors():
        page = brief.write(
            client.messages.create, context, today=datetime.now(UTC).date(), model=model
        )
    briefs_dir.mkdir(parents=True, exist_ok=True)
    path = briefs_dir / f"{mineral.id}-{page.end}.md"
    path.write_text(page.text, encoding="utf-8")
    print(f"Wrote {path} on {page.events} events")
    _print_usage(page.usage)


def _ask(
    con: duckdb.DuckDBPyConnection,
    mineral: MineralConfig,
    question: str,
    model: str,
    out: Path | None,
) -> None:
    context = _context(con, mineral)
    client = anthropic.Anthropic()
    with _claude_errors():
        today = datetime.now(UTC).date()
        answer = analyst.ask(client.messages.create, context, question, today=today, model=model)
    print(analyst.to_markdown(answer))
    _print_usage(answer.usage)
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        out.with_suffix(".md").write_text(analyst.to_markdown(answer), encoding="utf-8")
        out.with_suffix(".json").write_text(analyst.to_json(answer), encoding="utf-8")


def _build_graph(con: duckdb.DuckDBPyConnection, mineral: MineralConfig, docs_dir: Path) -> None:
    build.build(con, mineral)
    graph = build.load(con, mineral.id)
    data = export.payload(con, graph, mineral)
    page, tables = docs_dir / "graph.html", docs_dir / "chokepoints.md"
    export.write_page(data, page)
    export.write_tables(export.tables(data), tables)
    print(
        f"Built {graph.number_of_nodes()} nodes and {graph.number_of_edges()} edges. "
        f"Wrote {page} and {tables}"
    )


def _eval_path(config: Path, mineral: MineralConfig) -> Path:
    return config.parent.parent / "evals" / f"{mineral.id}.yaml"


def main(argv: Sequence[str] | None = None) -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s: %(message)s")
    args = _parser().parse_args(argv)
    mineral = load_mineral(args.config)
    db_path = args.data_dir / "watch.duckdb"

    with db.connect(db_path) as con:
        if args.command == "init":
            print(f"Database ready at {db_path}")
            return
        if args.command == "ingest-trade":
            _ingest_trade(con, mineral, args.data_dir)
            return
        if args.command == "ingest-federal-register":
            _ingest_federal_register(con, mineral, args.data_dir)
            return
        if args.command == "ingest-companies":
            _ingest_companies(con, mineral, args.config, args.data_dir)
            return
        if args.command == "ingest-notes":
            _ingest_notes(con, mineral, args.config, args.data_dir)
            return
        if args.command == "ingest-events":
            _ingest_events(con, mineral, args.events_dir, args.data_dir)
            return
        if args.command == "monitor":
            _monitor(con, mineral, args.model, args.events_dir, args.data_dir)
            return
        if args.command == "brief":
            _ingest_events(con, mineral, args.events_dir, args.data_dir)
            _brief(con, mineral, args.model, args.briefs_dir)
            return
        if args.command == "ask":
            _ask(con, mineral, args.question, args.model, args.out)
            return
        if args.command == "check-evals":
            eval_commands.check_answers(con, _eval_path(args.config, mineral), args.docs_dir)
            return
        if args.command == "eval":
            eval_commands.evaluate(
                con,
                mineral,
                _eval_path(args.config, mineral),
                model=args.model,
                judge_model=args.judge_model,
                max_cost=args.max_cost,
                only=args.only,
                workers=args.workers,
                out=args.out,
            )
            return
        if args.command == "build-graph":
            _build_graph(con, mineral, args.docs_dir)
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
