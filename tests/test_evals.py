"""The scoring, with scripted stand-ins for the agent's model and the judge. No request is sent."""

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import duckdb
import pytest
from anthropic.types import Message

from gallium_watch.agent.evidence import Ledger
from gallium_watch.agent.tools import Context
from gallium_watch.config import MineralConfig
from gallium_watch.evals import calibrate, cases, judge, report
from gallium_watch.evals.cases import Case, Point, Verify
from gallium_watch.evals.run import Result, Run, run
from gallium_watch.evals.spend import Budget, Meter, WrongModelError, dollars
from gallium_watch.graph import metrics

CONFIG = Path(__file__).parent.parent / "config" / "evals"
CASE = Case(
    id="share",
    kind="lookup",
    question="How much raw gallium does China make?",
    answer="99%",
    points=[Point(text="China makes 99%.", any_of=["99%"])],
    must_not=["China makes none."],
    verify=[Verify(sql="SELECT 1", equals=1)],
)
AGENT, JUDGE = "claude-sonnet-5-6", "claude-haiku-5-5"


def message(content: list[dict[str, Any]], stop_reason: str, model: str) -> Message:
    return Message.model_validate(
        {
            "id": "msg_1", "type": "message", "role": "assistant", "model": model,
            "stop_reason": stop_reason, "stop_sequence": None, "content": content,
            "usage": {"input_tokens": 1000, "output_tokens": 100},
        }
    )  # fmt: skip


def verdicts(*holds: bool) -> str:
    return json.dumps(
        {"verdicts": [{"number": n, "reason": "Why.", "holds": h} for n, h in enumerate(holds, 1)]}
    )


def script(claim: str, *judgements: str) -> Callable[..., Message]:
    """An agent that looks once and makes one claim, and a judge that gives these replies."""
    replies = list(judgements)

    def complete(**request: Any) -> Message:
        if request["model"] == JUDGE:
            return message([{"type": "text", "text": replies.pop(0)}], "end_turn", JUDGE)
        name, arguments = "supply_shares", dict[str, Any]()
        if len(request["messages"]) > 1:
            claims = [{"text": claim, "kind": "fact", "evidence_ids": ["E1"]}]
            name, arguments = "submit_answer", {"claims": claims, "gaps": []}
        block = {"type": "tool_use", "id": "toolu_1", "name": name, "input": arguments}
        return message([block], "tool_use", AGENT)

    return complete


@pytest.fixture
def evaluate(
    stored: duckdb.DuckDBPyConnection, graph: metrics.Graph, mineral: MineralConfig
) -> Callable[..., list[Result]]:
    def go(complete: Callable[..., Message], *, count: int = 1, limit: float = 1) -> list[Result]:
        return run(
            [CASE] * count,
            lambda: Context(cursor := stored.cursor(), mineral, graph, Ledger(cursor)),
            complete,
            model=AGENT,
            judge_model=JUDGE,
            asked_on=cases.load(CONFIG / "gallium.yaml").asked_on,
            budget=Budget(limit),
            workers=1,
        )

    return go


# The test set


def test_the_set_is_the_size_and_mix_the_project_promised() -> None:
    chosen = cases.load(CONFIG / "gallium.yaml").cases
    assert 30 <= len(chosen) <= 50
    assert {case.kind for case in chosen} == set(report._KINDS)
    assert 10 <= sum(case.held_out for case in chosen) < len(chosen) / 2


def test_every_known_answer_passes_its_own_figure_check() -> None:
    for case in cases.load(CONFIG / "gallium.yaml").cases:
        for point in case.points:
            assert point.has_figure(case.answer), (case.id, point.text)


@pytest.mark.parametrize(
    ("text", "found"),
    [("about $4.8 million", True), ("$4,823,436", True), ("$4.9 million", False), ("", False)],
)
def test_figures_may_be_rounded_but_not_wrong(text: str, found: bool) -> None:
    assert Point(text="Worth", any_of=["$4,823,436"]).has_figure(text) is found


def test_answers_that_no_longer_match_the_store_are_named(
    stored: duckdb.DuckDBPyConnection,
) -> None:
    def problems(**check: Any) -> list[str]:
        return cases.stale(stored, CASE.model_copy(update={"verify": [Verify(**check)]}))

    assert problems(sql="SELECT 5", equals=5) == []
    assert problems(sql="SELECT 'TWN'", equals="TWN") == []
    assert problems(quote="On July 1, 2025, TSMC announced") == []
    assert "store says 6" in problems(sql="SELECT 6", equals=5)[0]
    assert "store says None" in problems(sql="SELECT NULL", equals=0)[0]
    assert "no stored source" in problems(quote="TSMC will never stop")[0]


# Scoring


def test_a_right_answer_passes(evaluate: Callable[..., list[Result]]) -> None:
    (result,) = evaluate(script("China makes 99%.", verdicts(True, False), verdicts(True)))
    assert (result.status, result.passed) == ("graded", True)
    assert [check.ok for check in result.citations] == [True]
    assert result.agent_dollars > result.judge_dollars > 0


@pytest.mark.parametrize(
    ("claim", "judged", "why"),
    [
        ("China makes 99%.", verdicts(False, False), "Why."),
        ("China makes 99%.", verdicts(True, True), "Why."),
        ("China makes nearly all of it.", verdicts(True, False), "No claim prints 99%."),
    ],
)
def test_any_one_fault_fails_the_question(
    evaluate: Callable[..., list[Result]], claim: str, judged: str, why: str
) -> None:
    (result,) = evaluate(script(claim, judged, verdicts(True)))
    assert not result.passed
    assert why in [check.reason for check in [*result.points, *result.must_not] if not check.ok]


def test_an_unsupported_claim_is_counted_and_shown_with_its_evidence(
    evaluate: Callable[..., list[Result]],
) -> None:
    (result,) = evaluate(script("China makes 99%.", verdicts(True, False), verdicts(False)))
    assert result.passed and not result.citations[0].ok
    assert "raw gallium" in result.citations[0].evidence[0]
    assert "Confidence: 0.7" in result.citations[0].evidence[0]


def test_a_broken_judge_is_an_error_and_not_a_wrong_answer(
    evaluate: Callable[..., list[Result]],
) -> None:
    (result,) = evaluate(script("China makes 99%.", "not json", verdicts(True)))
    assert result.status == "error" and result.claims == ["China makes 99%."]
    page = report.summary(record([result]))
    assert "Not scored: 1" in page and "Wrong answers" not in page


def test_an_agent_that_gives_no_answer_is_wrong(evaluate: Callable[..., list[Result]]) -> None:
    def refuse(**request: Any) -> Message:
        return message([], "refusal", AGENT)

    (result,) = evaluate(refuse)
    assert (result.status, result.passed) == ("no_answer", False)
    assert "0 of 1 (0%)" in report.summary(record([result]))


def test_the_limit_stops_new_questions(evaluate: Callable[..., list[Result]]) -> None:
    replies = [verdicts(True, False), verdicts(True)] * 3
    results = evaluate(script("China makes 99%.", *replies), count=3, limit=0.001)
    assert [result.status for result in results] == ["graded", "skipped", "skipped"]


def test_cost_counts_every_kind_of_token() -> None:
    reply = message([], "end_turn", AGENT)
    reply.usage.cache_creation_input_tokens = 21_000
    reply.usage.cache_read_input_tokens = 72_000
    assert dollars(AGENT, reply) == pytest.approx(0.002 + 0.0525 + 0.0072 + 0.001)


def test_another_model_answering_is_refused() -> None:
    meter = Meter(lambda **_: message([], "end_turn", "claude-sonnet-5"), Budget(1))
    with pytest.raises(WrongModelError):
        meter(model="claude-opus-5-6")


# The judge and the report


def test_the_judge_is_measured_against_hand_verdicts() -> None:
    pairs = calibrate.load(CONFIG / "gallium-judge.yaml")
    assert len(pairs.citations) + len(pairs.answers) == 24

    def always_yes(**request: Any) -> Message:
        body = json.loads(request["messages"][0]["content"])
        count = len(body.get("claims", body.get("statements")))
        return message([{"type": "text", "text": verdicts(*[True] * count)}], "end_turn", JUDGE)

    agreement = calibrate.check(always_yes, pairs)
    wrong = [p for p in [*pairs.citations, *pairs.answers] if not p.holds]
    assert len(agreement.wrong) == len(wrong) and agreement.rate < 0.6


def test_a_judge_that_skips_a_statement_is_asked_again() -> None:
    replies = [verdicts(True), verdicts(True, False)]

    def complete(**_: Any) -> Message:
        return message([{"type": "text", "text": replies.pop(0)}], "end_turn", JUDGE)

    found = judge.grade_answer(complete, "Q", ["A"], [], ["one", "two"])
    assert [verdict.holds for verdict in found] == [True, False]


def record(results: list[Result]) -> Run:
    asked_on = cases.load(CONFIG / "gallium.yaml").asked_on
    return Run(model=AGENT, judge_model=JUDGE, asked_on=asked_on, ran_at="now", results=results)


def test_the_range_is_wide_for_a_small_set() -> None:
    low, high = report.interval(37, 41)
    assert (round(low, 2), round(high, 2)) == (0.77, 0.96)
    assert report.interval(0, 0) == (0.0, 1.0)
