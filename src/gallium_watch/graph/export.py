"""Write the graph and its metrics as a web page and as the tables in docs/chokepoints.md."""

import json
from collections.abc import Iterable
from importlib.resources import files
from pathlib import Path
from typing import Any

import duckdb
import networkx as nx

from gallium_watch.config import MineralConfig
from gallium_watch.graph import metrics
from gallium_watch.graph.build import IMPORTER, PRODUCTS

Graph = nx.MultiDiGraph
_IMPORTER_NODE = f"country:{IMPORTER}"
_SMALL_SHARE = 0.02
"""Countries below this share with no listed company are left off the page."""
_START, _END = "<!-- tables:start -->", "<!-- tables:end -->"


def _sources(con: duckdb.DuckDBPyConnection, mineral_id: str) -> dict[str, list[dict[str, Any]]]:
    found: dict[str, list[dict[str, Any]]] = {}
    for edge_id, publisher, title, url, quote in con.execute(
        "SELECT edge_id, publisher, title, url, quote FROM graph_edge_source "
        "JOIN source_document USING (source_id) WHERE mineral_id = ? ORDER BY source_id DESC",
        [mineral_id],
    ).fetchall():
        found.setdefault(edge_id, []).append(
            {"publisher": publisher, "title": title, "url": url, "quote": quote}
        )
    return found


def _companies(con: duckdb.DuckDBPyConnection, mineral_id: str) -> list[dict[str, Any]]:
    rows = con.execute(
        "SELECT 'company:' || company_id, name, 'country:' || iso3, "
        "list_transform(operates_in, lambda x: 'country:' || x), stages, status, role, "
        "us_relevance, confidence FROM company WHERE mineral_id = ? ORDER BY name",
        [mineral_id],
    ).fetchall()
    names = ("id", "name", "home", "places", "stages", "status", "role", "relevance", "confidence")
    return [dict(zip(names, row, strict=True)) for row in rows]


def payload(
    con: duckdb.DuckDBPyConnection, graph: "Graph[str]", mineral: MineralConfig
) -> dict[str, Any]:
    """Everything the page shows."""
    steps = metrics.measured_steps(graph, _IMPORTER_NODE)
    countries = metrics.remove_countries(graph, _IMPORTER_NODE)
    companies = _companies(con, mineral.id)
    staffed = {place for company in companies for place in company["places"]}
    labels: dict[str, str] = {measure.stage: measure.label for measure in mineral.graph.imports}
    labels["primary"] = "World production"
    shown = [
        c
        for c in countries
        if c.score >= _SMALL_SHARE or c.direct["primary"] > 0 or c.country in staffed
    ]
    rows = [
        {
            "id": c.country,
            "name": graph.nodes[c.country]["label"],
            "direct": c.direct,
            "other": {s: step.other_shares.get(c.country) for s, step in steps.items()},
            "knock_on": c.knock_on,
        }
        for c in shown
    ]
    extra = staffed - {c.country for c in shown}
    rows += [
        {"id": node, "name": graph.nodes[node]["label"], "direct": {}, "other": {}, "knock_on": {}}
        for node in sorted(extra)
    ]
    rows.sort(key=lambda row: row["id"] == _IMPORTER_NODE)
    sources = _sources(con, mineral.id)
    return {
        "mineral": mineral.name,
        "importer": _IMPORTER_NODE,
        "high_hhi": metrics.HIGH_CONCENTRATION,
        "stages": [
            {
                "id": stage,
                "name": product,
                "measure": labels.get(stage),
                "unit": steps[stage].unit if stage in steps else None,
                "period": steps[stage].period if stage in steps else None,
                "total": steps[stage].total if stage in steps else None,
                "hhi": steps[stage].hhi if stage in steps else None,
                "other_hhi": steps[stage].other_hhi if stage in steps else None,
            }
            for stage, product in PRODUCTS.items()
        ],
        "countries": rows,
        "hidden": len(countries) - len(shown),
        "companies": companies,
        "removals": {
            r.company: {
                "customers": r.customers,
                "stranded": r.stranded,
                "ceilings": r.ceilings,
            }
            for r in metrics.remove_companies(graph, _IMPORTER_NODE)
        },
        "uncovered": metrics.uncovered(graph, _IMPORTER_NODE),
        "nodes": {node: data["label"] for node, data in graph.nodes(data=True)},
        "edges": [
            {
                "id": key,
                "from": a,
                "to": b,
                **{
                    name: data[name]
                    for name in (
                        *("type", "stage", "status", "period", "quantity", "unit"),
                        *("share", "note", "confidence"),
                    )
                },
                "sources": sources[key],
            }
            for a, b, key, data in graph.edges(keys=True, data=True)
        ],
    }


def write_page(data: dict[str, Any], path: Path) -> None:
    """Fill the template. The page is one file and needs no server."""
    template = (files("gallium_watch") / "graph" / "templates" / "graph.html").read_text("utf-8")
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(template.replace("__DATA__", text), encoding="utf-8")


def _percent(share: float) -> str:
    return "under 1%" if 0 < share < 0.005 else f"{share:.0%}"


def _table(header: Iterable[str], rows: Iterable[Iterable[str]]) -> str:
    lines = [list(header)]
    lines.append(["---"] * len(lines[0]))
    lines += [list(row) for row in rows]
    return "\n".join(f"| {' | '.join(line)} |" for line in lines)


def tables(data: dict[str, Any], *, top: int = 6) -> str:
    """The ranked chokepoints and the company findings, as Markdown."""
    stages = [stage for stage in data["stages"] if stage["hhi"] is not None]
    names = data["nodes"]
    concentration = _table(
        ("Step", "Measured by", "Period", "HHI", "The other way", "Largest supplier"),
        (
            (
                stage["name"],
                f"{stage['measure']}, by {'weight' if stage['unit'] == 'kg' else 'value'}",
                stage["period"],
                f"{stage['hhi']:,.0f}",
                f"{stage['other_hhi']:,.0f}" if stage["other_hhi"] is not None else "no data",
                f"{leader['name']}, {_percent(leader['direct'][stage['id']])}",
            )
            for stage in stages
            for leader in [max(data["countries"], key=lambda c: c["direct"].get(stage["id"], 0))]
        ),
    )
    ranked = [c for c in data["countries"] if c["direct"]]
    ranked.sort(key=lambda c: -max(c["direct"].values()))
    countries = _table(
        (
            *("Rank", "Country"),
            *(f"{s['name']}: {s['measure']}" for s in stages),
            "Worst case, if nothing replaces its raw metal",
        ),
        (
            (
                str(rank),
                country["name"],
                *(_percent(country["direct"][s["id"]]) for s in stages),
                _percent(max(country["knock_on"].values())),
            )
            for rank, country in enumerate(ranked[:top], start=1)
        ),
    )
    status = {(e["from"], e["to"]): e["status"] for e in data["edges"] if e["type"] == "supplies"}

    def listed(company: str, others: Iterable[str]) -> str:
        return ", ".join(
            names[other] + (" (unconfirmed)" if status[company, other] == "unconfirmed" else "")
            for other in others
        )

    suppliers = _table(
        ("Company", "Known customers", "Customers with no other supplier found"),
        (
            (
                names[company],
                listed(company, r["customers"]),
                listed(company, r["stranded"]) or "none",
            )
            for company, r in data["removals"].items()
            if r["customers"]
        ),
    )
    unknown = [names[c] for c, r in data["removals"].items() if not r["customers"]]
    gaps = [
        f"- {names[country]}: {next(s['name'] for s in stages if s['id'] == stage).lower()}"
        for stage, country in data["uncovered"]
    ]
    return "\n\n".join(
        (
            *("### Concentration at each step", concentration),
            *("### Countries, ranked", countries),
            *("### Companies with known customers", suppliers),
            "**No known customers, so risk unknown, not low:** " + ", ".join(unknown) + ".",
            "### Large suppliers with no company on the list",
            "\n".join(gaps) or "None.",
        )
    )


def write_tables(text: str, path: Path) -> None:
    """Replace the generated part of a Markdown file and leave the rest."""
    before, start, rest = path.read_text(encoding="utf-8").partition(_START)
    _, end, after = rest.partition(_END)
    if not start or not end:
        raise ValueError(f"{path} needs the lines {_START} and {_END}")
    path.write_text(f"{before}{_START}\n\n{text}\n\n{_END}{after}", encoding="utf-8")
