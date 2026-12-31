"""The agent on the real USGS, metal, company and note data, with a scripted stand-in for the model.

These test the tools, the citation check and the loop. They say nothing about how well a real model
answers. That is what the eval set is for.
"""

import json
import re
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import pytest
from anthropic.types import Message

from gallium_watch import db
from gallium_watch.agent import analyst
from gallium_watch.agent.check import Claim, problems
from gallium_watch.agent.evidence import Finding, Ledger
from gallium_watch.agent.tools import TOOLS, Context, ToolError
from gallium_watch.config import MineralConfig
from gallium_watch.graph import metrics
from gallium_watch.ingest import federal_register, notes

ROOT = Path(__file__).parent.parent
TODAY = date(2026, 12, 31)


@pytest.fixture
def context(
    stored: duckdb.DuckDBPyConnection, graph: metrics.Graph, mineral: MineralConfig, tmp_path: Path
) -> Context:
    note_list = notes.load(ROOT / "config" / "notes" / "gallium.yaml")
    notes.ingest(stored, note_list=note_list, data_dir=tmp_path)
    records = json.loads((ROOT / "tests/fixtures/federal_register_excerpt.json").read_text())
    federal_register.ingest(stored, mineral=mineral, records=records, data_dir=tmp_path)
    return Context(stored, mineral, graph, Ledger(stored))


@pytest.fixture
def ledger(con: duckdb.DuckDBPyConnection) -> Ledger:
    """One made-up source, for tests that need no real data."""
    now = datetime(2026, 12, 31, tzinfo=UTC)
    source = ("source-1", "test", "Publisher", "Title", "https://example.org", None, now, "0", "x")
    db.record_source(con, db.SourceDocument(*source))
    return Ledger(con)


def look_up(context: Context, name: str, **arguments: Any) -> list[str]:
    """Run a tool the way the loop does, and return the evidence texts."""
    tool = next(tool for tool in TOOLS if tool.name == name)
    findings = tool.run(context, tool.input.model_validate(arguments))
    return [context.ledger.add(finding).text for finding in findings]


# Tools


def test_a_cutoff_keeps_the_direct_loss_apart_from_the_worst_case(context: Context) -> None:
    texts = look_up(context, "remove_country", country="china")
    assert any("directly supplies 99.0% of world production" in text for text in texts)
    worst = [text for text in texts if text.startswith("Worst case")]
    assert worst and all("upper limit" in text and "not only the US" in text for text in worst)


def test_import_totals_match_usgs_and_state_the_months_covered(context: Context) -> None:
    query = {"code": "8112921000", "group_by": "year", "start": "2023-06", "end": "2026-12"}
    (total,) = look_up(context, "us_imports", country=None, **query)
    assert "2024-01 to 2024-12: 10,994 kg" in total
    (china,) = look_up(context, "us_imports", country="CHN", **query)
    assert "from China, 2024-01 to 2024-12" in china


def test_unconfirmed_links_say_so(context: Context) -> None:
    texts = look_up(context, "companies", stage=None, country=None, keyword="gallium nitride")
    link = next(text for text in texts if text.startswith("IQE supplies GlobalFoundries"))
    assert "unconfirmed" in link
    assert not any("Chalco" in text for text in texts)


def test_regulations_skip_passing_mentions(context: Context) -> None:
    texts = look_up(context, "search_regulations", query=None, since="2018-01-01")
    stored = context.con.execute(
        "SELECT count(*) FROM regulatory_document_current WHERE NOT is_incidental"
    ).fetchall()[0][0]
    assert 0 < len(texts) == min(stored, 8)


@pytest.mark.parametrize(
    ("name", "arguments", "message"),
    [
        ("remove_country", {"country": "Atlantis"}, "Unknown country"),
        ("remove_country", {"country": "Brazil"}, "Unknown country|supplies none"),
        (
            "us_imports",
            {"code": "811292", "group_by": "year", "country": None, "start": "2024-01",
             "end": "2024-12"},
            "Unknown code",
        ),
        (
            "us_imports",
            {"code": "8112921000", "group_by": "year", "country": None, "start": "2024",
             "end": "now"},
            "YYYY-MM",
        ),
        ("search_regulations", {"query": "zebra", "since": "2018-01-01"}, "No document matches"),
        ("companies", {"stage": None, "country": None, "keyword": "zebra"}, "hand-picked"),
    ],
)  # fmt: skip
def test_bad_lookups_explain_themselves(
    context: Context, name: str, arguments: dict[str, Any], message: str
) -> None:
    with pytest.raises(ToolError, match=message):
        look_up(context, name, **arguments)


def test_calculations_use_only_printed_numbers(context: Context) -> None:
    look_up(context, "usgs_statistics", topic="us")
    stocks, use = (
        next(item.id for item in context.ledger if item.text.startswith(start))
        for start in ("USGS: Stock", "USGS: Consumption")
    )
    inputs = {"operation": "percent_of", "evidence_ids": [stocks, use]}
    label = "US stocks as a share of consumption, 2024"
    (text,) = look_up(context, "calculate", values=[3410, 18700], label=label, **inputs)
    assert "18.2%" in text
    with pytest.raises(ToolError, match="does not print 9,999"):
        look_up(context, "calculate", values=[9999, 18700], label=label, **inputs)
    with pytest.raises(ToolError, match="number 75%"):
        look_up(context, "calculate", values=[3410, 18700], label="China cut 75%", **inputs)


def test_every_finding_must_have_a_stored_source(ledger: Ledger) -> None:
    with pytest.raises(ValueError, match="without a source"):
        ledger.add(Finding("Gallium is blue.", (), 0.9))
    with pytest.raises(ValueError, match="not stored"):
        ledger.add(Finding("Gallium is blue.", ("made-up",), 0.9))


# The citation check

PRINTED = (
    "2026-11-24: China supplied 24,071 kg worth $16,561,630 in 2025, or 7.4% of imports, and the "
    "loss was $3.1 billion. Navitas makes gallium nitride chips."
)


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("China supplied 24,071 kg in 2025.", None),
        ("China supplied about 24,000 kg, or 24 tonnes.", None),
        ("The shipments were worth $16.6 million.", None),
        ("Chinese metal was 7% of imports.", None),
        ("On November 24, 2026, Navitas made GaN chips.", None),
        ("US imports lost $3.1 billion.", None),
        ("A US-only cutoff is milder than one by China.", None),
        ("China supplied 25,000 kg.", "number 25,000"),
        ("China supplied 24,071 kg in 2020.", "number 2020"),
        ("China supplied 7.5% of imports.", "number 7.5%"),
        ("China supplied $24,071 of metal.", r"number \$24,071"),
        ("China supplied 24,071% more.", "number 24,071%"),
        ("The loss was $3.1 million.", r"number \$3.1 million"),
        ("On December 24, 2026, China acted.", "name December"),
        ("Japan supplied 24,071 kg.", "name Japan"),
        ("Wolfspeed makes gallium nitride chips.", "name Wolfspeed"),
        ("The chips come from Navitas and Infineon.", "name Infineon"),
    ],
)
def test_claims_need_their_numbers_and_names_in_the_evidence(
    ledger: Ledger, text: str, reason: str | None
) -> None:
    item = ledger.add(Finding(PRINTED, ("source-1",), 0.9))
    claim = Claim(text=text, kind="fact", evidence_ids=[item.id])
    found = "; ".join(problems(claim, ledger, {"GaN": "gallium nitride"}))
    if reason is None:
        assert found == ""
    else:
        assert re.search(reason, found), found


@pytest.mark.parametrize(
    ("ids", "reason"),
    [
        ([], "cites no evidence"),
        (["E99"], "no tool returned"),
        ([f"E{n}" for n in range(9)], "more"),
    ],
)
def test_claims_need_a_real_citation(ledger: Ledger, ids: list[str], reason: str) -> None:
    claim = Claim(text="Supply is tight.", kind="inference", evidence_ids=ids)
    (found,) = problems(claim, ledger, {})
    assert reason in found


# The loop


def reply(*blocks: dict[str, Any], stop_reason: str = "tool_use") -> Message:
    return Message.model_validate(
        {
            "id": "msg_1", "type": "message", "role": "assistant", "model": "scripted",
            "stop_reason": stop_reason, "stop_sequence": None, "content": list(blocks),
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
    )  # fmt: skip


def call(name: str, **arguments: Any) -> dict[str, Any]:
    return {"type": "tool_use", "id": f"toolu_{name}", "name": name, "input": arguments}


def submit(*claims: tuple[str, list[str]], gaps: tuple[str, ...] = ()) -> dict[str, Any]:
    return call(
        "submit_answer",
        claims=[{"text": t, "kind": "fact", "evidence_ids": ids} for t, ids in claims],
        gaps=list(gaps),
    )


def script(*replies: Message) -> tuple[Callable[..., Message], list[dict[str, Any]]]:
    """A model that gives these replies in order, and a record of what it was sent."""
    queue, requests = list(replies), []

    def complete(**request: Any) -> Message:
        requests.append({**request, "messages": list(request["messages"])})
        return queue.pop(0)

    return complete, requests


GOOD = ("China makes 99% of raw gallium.", ["E1"])
BAD = ("China makes 75% of raw gallium.", ["E1"])


def test_a_rejected_claim_goes_back_and_the_fixed_one_stands(context: Context) -> None:
    complete, requests = script(
        reply(call("supply_shares")),
        reply(submit(BAD, gaps=("No source names the buyers.",))),
        reply(submit(GOOD, gaps=("No source names the buyers.",))),
    )
    answer = analyst.ask(complete, context, "Who makes gallium?", today=TODAY)
    assert [claim.text for claim in answer.claims] == [GOOD[0]]
    assert answer.dropped == ()
    feedback = requests[2]["messages"][-1]["content"][0]
    assert feedback["is_error"] and "75%" in feedback["content"]
    assert answer.usage.requests == 3

    page = analyst.to_markdown(answer)
    assert "https://doi.org/10.5066/P1WKQ63T" in page and "No source names the buyers." in page
    record = json.loads(analyst.to_json(answer))
    assert record["evidence"][0]["sources"][0]["url"].startswith("https://")


def test_a_claim_that_never_passes_is_dropped_not_shown(context: Context) -> None:
    bad = reply(submit(GOOD, BAD, gaps=("The loss could be 40%.",)))
    complete, _ = script(reply(call("supply_shares")), *[bad] * analyst.MAX_SUBMISSIONS)
    answer = analyst.ask(complete, context, "Who makes gallium?", today=TODAY)
    assert [claim.text for claim in answer.claims] == [GOOD[0]]
    assert answer.gaps == ()
    assert len(answer.dropped) == 2
    page = analyst.to_markdown(answer)
    assert "75%" not in page and "40%" not in page


def test_an_answer_outside_the_tool_is_sent_back(context: Context) -> None:
    complete, requests = script(
        reply({"type": "text", "text": "China makes most of it."}, stop_reason="end_turn"),
        reply(submit(gaps=("Nothing was looked up.",))),
    )
    answer = analyst.ask(complete, context, "Who makes gallium?", today=TODAY)
    assert answer.claims == () and "does not support an answer" in analyst.to_markdown(answer)
    assert "submit_answer" in requests[1]["messages"][-1]["content"]


def test_tool_mistakes_go_back_to_the_model(context: Context) -> None:
    complete, requests = script(
        reply(call("remove_country", country="Atlantis"), call("no_such_tool")),
        reply(call("remove_country", land="China")),
        reply(submit(gaps=("The country is unknown.",))),
    )
    analyst.ask(complete, context, "What if Atlantis stops?", today=TODAY)
    first = requests[1]["messages"][-1]["content"]
    assert [result["is_error"] for result in first] == [True, True]
    assert requests[2]["messages"][-1]["content"][0]["is_error"]


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal", "schema_enforcement_failed"])
def test_a_turn_that_stopped_early_runs_nothing(context: Context, stop_reason: str) -> None:
    complete, _ = script(reply(call("supply_shares"), stop_reason=stop_reason))
    with pytest.raises(analyst.AgentError, match=stop_reason):
        analyst.ask(complete, context, "Who makes gallium?", today=TODAY)
    assert list(context.ledger) == []


def test_a_stuck_model_is_cut_off(context: Context) -> None:
    complete, requests = script(*[reply(call("supply_shares"))] * analyst.MAX_TURNS)
    with pytest.raises(analyst.AgentError, match="No answer"):
        analyst.ask(complete, context, "Who makes gallium?", today=TODAY)
    assert len(requests) == analyst.MAX_TURNS


def test_requests_keep_a_stable_prefix_for_caching(context: Context) -> None:
    complete, requests = script(reply(call("supply_shares")), reply(submit(GOOD)))
    analyst.ask(complete, context, "Who makes gallium?", today=TODAY)
    first, second = requests
    assert (first["system"], first["tools"]) == (second["system"], second["tools"])
    assert second["messages"][: len(first["messages"])] == first["messages"]
    for tool in first["tools"]:
        schema = tool["input_schema"]
        assert tool["strict"] and schema["additionalProperties"] is False
        assert set(schema.get("required", [])) == set(schema["properties"])
