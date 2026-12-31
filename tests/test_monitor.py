"""The monitor on real GDELT headlines (links shortened), with a scripted stand-in for the model."""

import json
import re
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import duckdb
import httpx
import pytest
from anthropic.types import Message

from gallium_watch.agent.analyst import Usage
from gallium_watch.agent.evidence import Ledger
from gallium_watch.agent.tools import TOOLS, Context, ToolError
from gallium_watch.config import MineralConfig
from gallium_watch.graph import metrics
from gallium_watch.monitor import brief, classify, gdelt, log, run
from gallium_watch.monitor.classify import Item

FIXTURES = Path(__file__).parent / "fixtures"
NEWS = (FIXTURES / "gdelt_gallium_2026-12.json").read_text(encoding="utf-8")
NOW = datetime(2026, 12, 31, 12, tzinfo=UTC)
TODAY = NOW.date()
LABELS = {"country:CHN": "China", "country:USA": "United States", "product:primary": "Raw gallium"}


def says(content: Any, stop_reason: str = "end_turn") -> Message:
    text = content if isinstance(content, str) else json.dumps(content)
    return Message.model_validate(
        {
            "id": "msg_1", "type": "message", "role": "assistant", "model": "scripted",
            "stop_reason": stop_reason, "stop_sequence": None,
            "content": [{"type": "text", "text": text}] if text else [],
            "usage": {"input_tokens": 10, "output_tokens": 5},
        }
    )  # fmt: skip


def script(*replies: Message) -> tuple[Callable[..., Message], list[dict[str, Any]]]:
    queue, requests = list(replies), []

    def complete(**request: Any) -> Message:
        requests.append({**request, "messages": list(request["messages"])})
        return queue.pop(0)

    return complete, requests


def event(*reports: int, known: str | None = None, **changes: Any) -> dict[str, Any]:
    found = {"kind": "export_control", "effect": "tightens", "nodes": ["country:CHN"]}
    return {"reports": list(reports), "known_event": known, **found, **changes}


def sort(items: list[Item], complete: Any, known: list[log.Entry] | None = None) -> list[log.Entry]:
    return classify.classify(
        complete, items, known=known or [], labels=LABELS, mineral_name="Gallium",
        model="scripted", today=TODAY, usage=Usage(),
    )  # fmt: skip


def item(number: int, title: str, day: int = 27) -> Item:
    return Item("news", date(2026, 12, day), "example.org", title, f"https://example.org/{number}")


# GDELT


def gdelt_client(*responses: httpx.Response) -> tuple[httpx.Client, list[httpx.Request]]:
    queue, seen = list(responses), []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return queue.pop(0)

    return httpx.Client(transport=httpx.MockTransport(handle)), seen


def search(client: httpx.Client, waits: list[float]) -> list[gdelt.Article]:
    since = NOW - timedelta(days=7)
    return gdelt.fetch(client, "gallium", since=since, until=NOW, sleep=waits.append)


@pytest.mark.parametrize(
    ("raw", "tidied"),
    [
        ("Intersects 13 . 3 Meters , Montana", "Intersects 13.3 Meters, Montana"),
        ("Connecting 10 , 000+ GPUs", "Connecting 10,000+ GPUs"),
        (
            "sales to China starting Jan . 1 . Here what",
            "sales to China starting Jan. 1. Here what",
        ),
        ("  Year - End Letter ", "Year - End Letter"),
        ("Worth $ 5 Billion ( 2034 )", "Worth $5 Billion (2034)"),
    ],
)
def test_headlines_lose_the_extra_spaces(raw: str, tidied: str) -> None:
    assert gdelt.tidy(raw) == tidied


def test_a_refused_search_waits_and_tries_again() -> None:
    client, seen = gdelt_client(
        httpx.Response(429, text="Please limit requests"), httpx.Response(200, text=NEWS)
    )
    waits: list[float] = []
    articles = search(client, waits)
    assert len(articles) == len(json.loads(NEWS)["articles"]) and waits == [10]
    assert seen[0].url.params["startdatetime"] == "20261224120000"


def test_a_search_that_keeps_failing_raises() -> None:
    client, _ = gdelt_client(*[httpx.Response(429, text="Please limit requests")] * 6)
    with pytest.raises(RuntimeError, match="429"):
        search(client, [])
    client, _ = gdelt_client(httpx.Response(200, text="Your query was too short."))
    with pytest.raises(RuntimeError, match="too short"):
        search(client, [])


def test_a_full_page_is_followed_by_the_next(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gdelt, "MAX_RECORDS", 2)
    records = json.loads(NEWS)["articles"][:3]
    pages = [records[:2], records[1:3], records[2:]]
    client, seen = gdelt_client(*[httpx.Response(200, json={"articles": p}) for p in pages])
    assert [a.url for a in search(client, [])] == [r["url"] for r in records]
    assert len(seen) == 3


# Sorting


def test_copies_are_read_once_and_events_take_their_first_report() -> None:
    items = [
        item(1, "Beijing vows to hit back", 28),
        item(2, "Watches that make perfect gifts", 26),
        item(3, "Beijing Vows To Hit Back", 27),
        item(4, "China threatens curbs", 29),
    ]
    complete, requests = script(says({"events": [event(2, 3)], "not_events": [1]}))
    entries = sort(items, complete)
    assert requests[0]["messages"][0]["content"].count('"from"') == 3
    assert [e.title for e in entries if e.event is None] == ["Watches that make perfect gifts"]
    reports = [e for e in entries if e.event]
    assert {e.event for e in reports} == {items[2].id} and len(reports) == 3
    assert [e.id for e in reports if e.label] == [items[2].id]


def test_a_report_can_join_a_known_event() -> None:
    (first,) = sort([item(1, "Curbs")], script(says({"events": [event(1)], "not_events": []}))[0])
    reply = says({"events": [event(1, known=first.id)], "not_events": []})
    (second,) = sort([item(2, "More on curbs", 30)], script(reply)[0], [first])
    assert second.event == first.id and second.label is None


@pytest.mark.parametrize(
    ("sorting", "reason"),
    [
        ({"events": [event(1)], "not_events": []}, r"not placed: \[2\]"),
        ({"events": [event(1, 2)], "not_events": [2]}, "twice"),
        ({"events": [event(1, 7)], "not_events": [2]}, r"not in the list: \[7\]"),
        ({"events": [event(1, known="made-up")], "not_events": [2]}, "made-up"),
        ({"events": [event(1, nodes=["company:acme"])], "not_events": [2]}, "company:acme"),
        ({"events": [event()], "not_events": [1, 2]}, "no reports"),
        ("not json", "Invalid JSON"),
    ],
)
def test_a_faulty_sorting_goes_back_and_is_never_used(sorting: Any, reason: str) -> None:
    items = [item(1, "One", 27), item(2, "Two", 28)]
    good = says({"events": [event(1)], "not_events": [2]})
    complete, requests = script(says(sorting), good)
    assert [bool(e.event) for e in sort(items, complete)] == [True, False]
    assert re.search(reason, requests[1]["messages"][-1]["content"])
    with pytest.raises(classify.ClassifyError, match=reason):
        sort(items, script(*[says(sorting)] * classify.MAX_TRIES)[0])


def test_an_early_stop_is_never_used() -> None:
    good = {"events": [event(1)], "not_events": []}
    with pytest.raises(classify.ClassifyError, match="refusal"):
        sort([item(1, "One")], script(says(good, "refusal"))[0])
    complete, _ = script(says(good, "schema_enforcement_failed"), says(good))
    assert len(sort([item(1, "One")], complete)) == 1


# A whole run


def web(news: httpx.Response, records: list[dict[str, Any]]) -> httpx.Client:
    def handle(request: httpx.Request) -> httpx.Response:
        if request.url.host == "api.gdeltproject.org":
            return news
        return httpx.Response(
            200, json={"count": len(records), "total_pages": 1, "results": records}
        )

    return httpx.Client(transport=httpx.MockTransport(handle))


@pytest.fixture
def records() -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = json.loads(
        (FIXTURES / "federal_register_excerpt.json").read_text(encoding="utf-8")
    )
    return found


def nothing_happened(**request: Any) -> Message:
    count = request["messages"][0]["content"].split("Reports to sort:\n")[1].count("\n") + 1
    return says({"events": [], "not_events": list(range(1, count + 1))})


def start(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path, client: httpx.Client,
    complete: Any,
) -> run.Result:  # fmt: skip
    return run.run(
        con, client, complete, mineral=mineral, log_path=tmp_path / "events" / "gallium.jsonl",
        data_dir=tmp_path, now=NOW, model="scripted",
    )  # fmt: skip


def test_a_second_run_reads_nothing_again(
    stored: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path,
    records: list[dict[str, Any]],
) -> None:  # fmt: skip
    client = web(httpx.Response(200, text=NEWS), records)
    first = start(stored, mineral, tmp_path, client, nothing_happened)
    assert len(first.entries) >= len(json.loads(NEWS)["articles"]) and not first.failures
    second = start(stored, mineral, tmp_path, client, script()[0])
    assert second.entries == [] and second.usage.requests == 0


def test_one_dead_source_does_not_stop_the_other(
    stored: duckdb.DuckDBPyConnection, mineral: MineralConfig, tmp_path: Path,
    records: list[dict[str, Any]],
) -> None:  # fmt: skip
    records = [record | {"publication_date": "2026-12-15"} for record in records]
    dead = httpx.Response(404, text="gone")
    result = start(stored, mineral, tmp_path, web(dead, records), nothing_happened)
    assert "404" in result.failures[0]
    assert {e.origin for e in result.entries} == {"federal_register"}


# The log, the agent's lookup and the brief


@pytest.fixture
def context(
    stored: duckdb.DuckDBPyConnection, graph: metrics.Graph, mineral: MineralConfig, tmp_path: Path
) -> Context:
    items = [
        item(1, "Beijing [vows](https://evil.example) to hit back <b>", 27),
        item(2, "China threatens gallium curbs", 29),
        item(3, "Watches", 30),
    ]
    complete, _ = script(says({"events": [event(1, 2)], "not_events": [3]}))
    path = tmp_path / "gallium.jsonl"
    log.append(path, sort(items, complete))
    log.ingest(stored, mineral_id="gallium", entries=log.read(path), data_dir=tmp_path)
    return Context(stored, mineral, graph, Ledger(stored))


def look_up(context: Context, **arguments: Any) -> list[Any]:
    tool = next(tool for tool in TOOLS if tool.name == "recent_events")
    query = {"kind": None, "keyword": None, **arguments}
    return tool.run(context, tool.input.model_validate(query))


def test_the_agent_sees_headlines_as_headlines(context: Context) -> None:
    (finding,) = look_up(context, since="2026-12-28")
    evidence = context.ledger.add(finding)
    assert 'News headline, 2026-12-29, example.org: "China threatens gallium curbs"' in finding.text
    assert "Touches: China" in finding.text and "Watches" not in finding.text
    assert finding.confidence == 0.5 and "not that it is confirmed" in (finding.caution or "")
    assert {s.url for s in evidence.sources} == {"https://example.org/1", "https://example.org/2"}
    for query in ({"since": "2026-12-30"}, {"since": "2026-12-01", "kind": "market"}):
        with pytest.raises(ToolError, match="no such event"):
            look_up(context, **query)
    with pytest.raises(ToolError, match="YYYY-MM-DD"):
        look_up(context, since="last week")


def test_the_agent_sees_every_headline_up_to_a_limit(context: Context, tmp_path: Path) -> None:
    items = [item(n, f"Headline {n}", n) for n in range(1, 11)]
    for count, hidden in ((4, False), (10, True)):
        reply = says({"events": [event(*range(1, count + 1))], "not_events": []})
        entries = sort(items[:count], script(reply)[0])
        log.ingest(context.con, mineral_id="gallium", entries=entries, data_dir=tmp_path)
        (finding,) = look_up(context, since="2026-12-01")
        assert finding.text.count("News headline") == min(count, 8)
        assert '"Headline 1"' in finding.text and f'"Headline {count}"' in finding.text
        assert ("Reports not shown: 2" in finding.text) is hidden


def test_the_brief_links_its_events_and_shows_exposure(context: Context) -> None:
    submission = {
        "claims": [
            {
                "text": "A headline reported that China threatens gallium curbs.",
                "kind": "fact",
                "evidence_ids": ["E1"],
            }
        ],
        "gaps": [],
    }

    def call(name: str, arguments: dict[str, Any]) -> Message:
        block = {"type": "tool_use", "id": "toolu_1", "name": name, "input": arguments}
        return says("").model_copy(
            update={
                "stop_reason": "tool_use",
                "content": Message.model_validate(
                    {**says("").model_dump(), "content": [block]}
                ).content,
            }
        )

    complete, _ = script(
        call("recent_events", {"since": "2026-12-25", "kind": None, "keyword": None}),
        call("submit_answer", submission),
    )
    page = brief.write(complete, context, today=TODAY, model="scripted")
    assert page.events == 1
    assert "](https://example.org/2)" in page.text
    assert "China (99% of world production of raw gallium" in page.text
    assert "China threatens gallium curbs. [[" in page.text
    assert "[vows](https://evil" not in page.text and "<b>" not in page.text


def test_a_week_without_events_costs_nothing(context: Context) -> None:
    page = brief.write(script()[0], context, today=date(2027, 3, 1), model="scripted")
    assert page.events == 0 and "no supply events" in page.text


def test_a_broken_log_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "gallium.jsonl"
    entries = sort([item(1, "One")], script(says({"events": [event(1)], "not_events": []}))[0])
    log.append(path, entries * 2)
    with pytest.raises(ValueError, match="twice"):
        log.read(path)
    path.write_text(
        entries[0].model_dump_json().replace(f'"event":"{entries[0].id}"', '"event":"x"')
    )
    with pytest.raises(ValueError, match="needs a label"):
        log.read(path)


def test_the_committed_log_loads(stored: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    root = Path(__file__).parent.parent
    for path in (root / "events").glob("*.jsonl"):
        entries = log.read(path)
        log.ingest(stored, mineral_id=path.stem, entries=entries, data_dir=tmp_path)
        labels = log.node_labels(stored, path.stem)
        assert {n for e in entries if e.label for n in e.label.nodes} <= labels.keys()
