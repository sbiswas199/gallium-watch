"""What the eval commands do. The command line options are in cli.py."""

import os
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path

import anthropic
import duckdb

from gallium_watch.agent.evidence import Ledger
from gallium_watch.agent.tools import Context
from gallium_watch.config import MineralConfig
from gallium_watch.evals import calibrate, cases, judge, report
from gallium_watch.evals.run import Result, Run, run
from gallium_watch.evals.spend import PRICES, Budget, Meter
from gallium_watch.graph import build

MIN_AGREEMENT = 0.9
"""Below this the judge's scores are not worth paying for."""


def check_answers(con: duckdb.DuckDBPyConnection, path: Path, docs_dir: Path) -> None:
    """Free: stop if a known answer no longer matches the store, and write the review page."""
    case_set = cases.load(path)
    _stop_if_stale(con, case_set.cases)
    page = docs_dir / "eval-questions.md"
    page.write_text(report.review_page(case_set), encoding="utf-8")
    print(f"All {len(case_set.cases)} known answers match the store. Wrote {page}")


def _stop_if_stale(con: duckdb.DuckDBPyConnection, chosen: Sequence[cases.Case]) -> None:
    problems = [f"{case.id}: {why}" for case in chosen for why in cases.stale(con, case)]
    if problems:
        raise SystemExit("These known answers need an update:\n" + "\n".join(problems))


def evaluate(
    con: duckdb.DuckDBPyConnection,
    mineral: MineralConfig,
    path: Path,
    *,
    model: str,
    judge_model: str,
    max_cost: float,
    only: Sequence[str],
    workers: int,
    out: Path,
) -> None:
    """Paid: test the judge, then ask and grade every question."""
    if unpriced := {model, judge_model} - PRICES.keys():
        raise SystemExit(f"No price known for {', '.join(unpriced)}. Add it to evals/spend.py.")
    case_set = cases.load(path)
    if unknown := set(only) - {case.id for case in case_set.cases}:
        raise SystemExit(f"No such question: {', '.join(sorted(unknown))}")
    chosen = [case for case in case_set.cases if not only or case.id in only]
    _stop_if_stale(con, chosen)
    graph = build.load(con, mineral.id)
    if not graph:
        raise SystemExit("The graph is empty. Run the ingests and build-graph first.")

    complete, budget = anthropic.Anthropic(max_retries=5).messages.create, Budget(max_cost)
    try:
        agreement = calibrate.check(
            Meter(complete, budget),
            calibrate.load(path.with_name(f"{path.stem}-judge.yaml")),
            model=judge_model,
        )
    except (anthropic.APIError, judge.JudgeError) as error:
        raise SystemExit(f"The judge could not be tested: {error}") from None
    print(f"The judge agrees with {100 * agreement.rate:.0f}% of {agreement.total} hand verdicts")
    print("\n".join(f"  {line}" for line in agreement.wrong))
    if agreement.rate < MIN_AGREEMENT:
        raise SystemExit("That is too low to trust its scores. No question was asked.")

    def new_context() -> Context:
        cursor = con.cursor()
        return Context(cursor, mineral, graph, Ledger(cursor))

    def done(result: Result) -> None:
        verdict = "right" if result.passed else "WRONG" if result.status == "graded" else "-"
        print(f"{result.case_id}: {result.status} {verdict} (${budget.spent:.2f})", flush=True)

    results = run(
        chosen,
        new_context,
        complete,
        model=model,
        judge_model=judge_model,
        asked_on=case_set.asked_on,
        budget=budget,
        workers=workers,
        done=done,
    )
    record = Run(
        model=model,
        judge_model=judge_model,
        asked_on=case_set.asked_on,
        ran_at=datetime.now(UTC).isoformat(timespec="minutes"),
        commit=os.environ.get("GITHUB_SHA", "")[:7],
        results=results,
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    out.with_suffix(".json").write_text(record.model_dump_json(indent=1) + "\n", encoding="utf-8")
    out.with_suffix(".md").write_text(report.summary(record), encoding="utf-8")
    print(report.summary(record))
    if any(result.status in ("error", "skipped") for result in results):
        raise SystemExit("Some questions were not scored. The accuracy above leaves them out.")
