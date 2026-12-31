"""The weekly disruption brief: what was reported, what it touches, and what it could mean.

Code writes the first part from the store. The analyst agent writes the second, under its usual
citation check.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, timedelta

from gallium_watch.agent import analyst
from gallium_watch.agent.analyst import Complete, Usage
from gallium_watch.agent.markdown import escape, link
from gallium_watch.agent.tools import Context
from gallium_watch.graph import metrics
from gallium_watch.graph.build import IMPORTER
from gallium_watch.monitor import log

DAYS = 7
MAX_REPORTS = 4
"""Reports linked for each event. The rest are counted."""

_KINDS = {
    "export_control": "Export control",
    "policy": "Government policy",
    "plant_outage": "Plant outage",
    "new_capacity": "New capacity",
    "market": "Market",
}
_EFFECTS = {
    "tightens": "could tighten US supply",
    "eases": "could ease US supply",
    "unclear": "effect on US supply unclear",
}


@dataclass(frozen=True)
class Brief:
    end: date
    events: int
    text: str
    usage: Usage


def write(complete: Complete, context: Context, *, today: date, model: str) -> Brief:
    start = today - timedelta(days=DAYS - 1)
    events = log.events(context.con, context.mineral.id, since=start)
    name = context.mineral.name
    lines = [f"# {name} disruption brief, {start} to {today}", "", "## What was reported", ""]
    if not events:
        lines.append("The monitor found no supply events this week.")
        return Brief(today, 0, "\n".join(lines) + "\n", Usage())

    labels = log.node_labels(context.con, context.mineral.id)
    shares = _shares(context)
    for event in events:
        lines += _event_lines(event, labels, shares, start)
    lines += [
        "",
        "For news, the monitor reads only the headline. A model judged the type, the effect and "
        "what each event touches. Shares and their sources are in "
        "[the chokepoint tables](../docs/chokepoints.md).",
        "",
        "## What it could mean",
        "",
    ]
    question = (
        f"What do the supply events reported from {start} to {today} mean for US "
        f"{name.lower()} supply? Look up those events first. For each one that matters, say "
        "what it could change and how exposed the US is, using stored figures. Include any known "
        "deadline in the next two months. If the events change little, say so."
    )
    answer = analyst.ask(complete, context, question, today=today, model=model)
    text = "\n".join(lines) + "\n" + analyst.body_markdown(answer)
    return Brief(today, len(events), text, answer.usage)


def _event_lines(
    event: log.Event, labels: Mapping[str, str], shares: Mapping[str, str], start: date
) -> list[str]:
    recent = [report for report in event.reports if report.published_on >= start]
    first = event.reports[0].published_on
    earlier = f", first reported {first}" if first < start else ""
    lines = [f"- **{_KINDS[event.kind]}, {_EFFECTS[event.effect]}**{earlier}"]
    lines += [
        f"  - {report.published_on}, {escape(report.publisher)}: {link(report.title, report.url)}"
        for report in recent[:MAX_REPORTS]
    ]
    if len(recent) > MAX_REPORTS:
        lines.append(f"  - and {len(recent) - MAX_REPORTS} more reports")
    touched = [
        labels.get(node, node) + (f" ({shares[node]})" if node in shares else "")
        for node in event.nodes
    ]
    if touched:
        lines.append(f"  - Touches: {'; '.join(touched)}")
    return lines


def _shares(context: Context) -> dict[str, str]:
    """What each country supplies, in words."""
    found: dict[str, list[str]] = {}
    names: dict[str, str] = {m.stage: m.label for m in context.mineral.graph.imports}
    raw = f"world production of raw {context.mineral.name.lower()}"
    country = f"country:{IMPORTER}"
    for stage, step in metrics.measured_steps(context.graph, country).items():
        for node, share in step.shares.items():
            if share >= 0.01:
                found.setdefault(node, []).append(f"{share:.0%} of {names.get(stage, raw)}")
    return {node: ", ".join(parts) for node, parts in found.items()}
