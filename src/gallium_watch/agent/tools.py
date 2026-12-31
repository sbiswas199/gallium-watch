"""The lookups the model can call. Each returns findings that name their stored sources.

Every figure is written out in plain words with its unit and period, because the citation check
compares a claim with this text.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any, Literal

import anthropic
import duckdb
import networkx as nx
from anthropic.types import ToolParam
from pydantic import BaseModel, ConfigDict, Field

from gallium_watch.agent.check import unsupported
from gallium_watch.agent.evidence import Evidence, Finding, Ledger
from gallium_watch.agent.numbers import matches, numbers
from gallium_watch.config import MineralConfig
from gallium_watch.graph import metrics
from gallium_watch.graph.build import IMPORTER, PRODUCTS
from gallium_watch.monitor import log
from gallium_watch.monitor.log import Kind

Graph = nx.MultiDiGraph
Stage = Literal["primary", "refining", "wafer", "epitaxy", "device"]
_IMPORTER_NODE = f"country:{IMPORTER}"
_MAX_MONTHS = 24
_MAX_EVENTS = 20
_MAX_REPORTS = 8
_WORST_CASE = (
    "This is an upper limit, not a forecast. It assumes the country stops supplying the whole "
    "world, not only the US, and that no scrap, stocks or other producers make up the loss."
)


class ToolError(Exception):
    """A lookup the model can fix by asking differently."""


@dataclass(frozen=True)
class Context:
    con: duckdb.DuckDBPyConnection
    mineral: MineralConfig
    graph: "Graph[str]"
    ledger: Ledger


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SupplyShares(_Input):
    """Who supplies each measured step of the chain, and how concentrated it is.

    Call this for questions about dominance, dependence, concentration or chokepoints. Covers world
    production of raw metal, and US imports of metal and of wafers. Later steps have no volumes.
    """


class RemoveCountry(_Input):
    """What the US and the world lose if one country stops supplying.

    Call this for any 'what if' question about a country. Returns the direct loss and a worst case.
    For a cutoff aimed only at the US, also look at how imports moved during earlier bans.
    """

    country: str = Field(description="Country name or ISO alpha-3 code, such as China or CHN")


class UsImports(_Input):
    """US customs imports by weight, value and average price.

    Call this to see how trade changed over time, or who the US buys from.
    """

    code: str = Field(description="One of the 10-digit tariff codes listed in the system prompt")
    group_by: Literal["year", "month", "country"]
    country: str | None = Field(description="Only this country of origin, or null for all")
    start: str = Field(description="First month, as YYYY-MM")
    end: str = Field(description="Last month, as YYYY-MM")


class UsgsStatistics(_Input):
    """US Geological Survey yearly figures.

    Covers US consumption, stocks, price, imports and import reliance, and world production and
    capacity by country. Call this for US demand, spare capacity outside a country, or stocks.
    """

    topic: Literal["us", "world"]


class Companies(_Input):
    """The hand-picked companies, what they do, where, and who supplies them.

    Call this for any question about firms, plants, or one use such as gallium nitride. A missing
    supplier means no public source was found, not that none exists.
    """

    stage: Stage | None = Field(description="Only this step of the chain, or null")
    country: str | None = Field(description="Only companies that work in this country, or null")
    keyword: str | None = Field(
        description="Only companies whose role, plants or links mention this word, or null"
    )


class BackgroundNotes(_Input):
    """Export controls and their dates, uses of the mineral, and published impact estimates.

    Call this for any question about bans, licenses, substitutes or economic impact.
    """

    topic: Literal["export_control", "market", "use", "modeled_impact"] | None = Field(
        description="One topic, or null for all"
    )


class SearchRegulations(_Input):
    """US government rules and notices that name the mineral, from the Federal Register."""

    query: str | None = Field(description="Words that must all appear, or null for the newest")
    since: str = Field(description="Earliest publication date, as YYYY-MM-DD")


class RecentEvents(_Input):
    """Supply events that the monitor found in the news and the Federal Register, newest first.

    Call this for anything that happened lately. For news only the headline was read. The tool
    returns at most 20 events. No result means the monitor found none, not that nothing happened.
    """

    since: str = Field(description="Only events reported on or after this date, as YYYY-MM-DD")
    kind: Kind | None = Field(description="Only this kind, or null for all")
    keyword: str | None = Field(
        description="Only events whose headlines or touched countries, companies or products "
        "mention this word, or null"
    )


class Calculate(_Input):
    """Work out a figure from evidence you already have.

    Any number that is not printed in the evidence has to come from here, or the claim is rejected.
    The result becomes new evidence with the same sources.
    """

    operation: Literal["sum", "difference", "ratio", "percent_change", "percent_of"] = Field(
        description="difference: a - b. ratio: a / b. percent_change: from a to b. percent_of: a "
        "as a percentage of b"
    )
    values: list[float] = Field(
        description="The inputs in order, in the unit the evidence prints. Two, except for sum"
    )
    evidence_ids: list[str] = Field(description="The evidence that prints each input, same order")
    label: str = Field(description="What the result is, with its unit, period and countries")


def _country(ctx: Context, name: str) -> tuple[str, str]:
    row = ctx.con.execute(
        "SELECT iso3, name FROM country WHERE iso3 = upper(?) OR iso3 = "
        "(SELECT iso3 FROM country_alias WHERE alias = lower(?))",
        [name.strip(), name.strip()],
    ).fetchone()
    if row is None:
        raise ToolError(f"Unknown country: {name}. Try its English name or its ISO alpha-3 code.")
    return row[0], row[1]


def _percent(share: float) -> str:
    return f"{100 * share:.1f}%"


def _edge_sources(ctx: Context, edge_ids: Sequence[str]) -> tuple[str, ...]:
    rows = ctx.con.execute(
        "SELECT DISTINCT source_id FROM graph_edge_source "
        "WHERE mineral_id = ? AND list_contains(?, edge_id) ORDER BY source_id DESC",
        [ctx.mineral.id, list(edge_ids)],
    ).fetchall()
    return tuple(row[0] for row in rows)


def _step_name(ctx: Context, stage: str) -> str:
    labels: dict[str, str] = {measure.stage: measure.label for measure in ctx.mineral.graph.imports}
    return labels.get(stage, f"world production of raw {ctx.mineral.name.lower()}")


def _step_sources(ctx: Context, stage: str) -> tuple[tuple[str, ...], float]:
    edges = [
        (key, data["confidence"])
        for _, to_node, key, data in ctx.graph.edges(keys=True, data=True)
        if data["stage"] == stage
        and data["share"] is not None
        and (
            data["type"] == "produces"
            or (data["type"] == "exports_to" and to_node == _IMPORTER_NODE)
        )
    ]
    return _edge_sources(ctx, [key for key, _ in edges]), min(level for _, level in edges)


def supply_shares(ctx: Context, _: SupplyShares) -> list[Finding]:
    findings = []
    codes: dict[str, str] = {measure.stage: measure.code for measure in ctx.mineral.graph.imports}
    cautions = {code.code: code.caution for code in ctx.mineral.trade_codes}
    for stage, step in metrics.measured_steps(ctx.graph, _IMPORTER_NODE).items():
        basis = "value" if step.unit == "USD" else "weight"
        shares = ", ".join(
            f"{ctx.graph.nodes[node]['label']} {_percent(share)}"
            for node, share in step.shares.items()
            if share >= 0.005
        )
        sources, confidence = _step_sources(ctx, stage)
        findings.append(
            Finding(
                f"Shares of {_step_name(ctx, stage)} by {basis}, {step.period}: {shares}. "
                f"Concentration (HHI, out of 10,000; above {metrics.HIGH_CONCENTRATION:,} is "
                f"highly concentrated): {step.hhi:,.0f}.",
                sources,
                confidence,
                cautions.get(codes.get(stage, "")),
            )
        )
    return findings


def remove_country(ctx: Context, args: RemoveCountry) -> list[Finding]:
    iso3, name = _country(ctx, args.country)
    removals = {r.country: r for r in metrics.remove_countries(ctx.graph, _IMPORTER_NODE)}
    removal = removals.get(f"country:{iso3}")
    if removal is None:
        raise ToolError(f"{name} supplies none of the measured steps.")
    steps = metrics.measured_steps(ctx.graph, _IMPORTER_NODE)
    raw_sources, raw_confidence = _step_sources(ctx, metrics.PRIMARY)
    findings = []
    for stage, lost in removal.direct.items():
        sources, confidence = _step_sources(ctx, stage)
        what, period = _step_name(ctx, stage), steps[stage].period
        findings.append(
            Finding(
                f"{name} directly supplies {_percent(lost)} of {what} ({period}).",
                sources,
                confidence,
            )
        )
        if removal.knock_on[stage] > lost:
            findings.append(
                Finding(
                    f"Worst case for {what} if {name} stops supplying the whole world: "
                    f"{_percent(removal.knock_on[stage])} lost, counting the raw "
                    f"{ctx.mineral.name.lower()} that other countries would no longer get. "
                    f"{_WORST_CASE}",
                    (*raw_sources, *sources),
                    min(raw_confidence, confidence, 0.5),
                )
            )
    return findings


def us_imports(ctx: Context, args: UsImports) -> list[Finding]:
    code = next((c for c in ctx.mineral.us_import_codes if c.code == args.code), None)
    if code is None:
        known = ", ".join(c.code for c in ctx.mineral.us_import_codes)
        raise ToolError(f"Unknown code {args.code}. Use one of: {known}")
    iso3, name = _country(ctx, args.country) if args.country else (None, "all countries")
    group = {
        "year": "strftime(period_start, '%Y')",
        "month": "strftime(period_start, '%Y-%m')",
        "country": "coalesce(c.name, partner_raw)",
    }[args.group_by]
    try:
        rows = ctx.con.execute(
            f"""
            SELECT {group} AS label, sum(quantity_kg), sum(value_usd),
                   count(*) FILTER (quantity_kg IS NULL),
                   list(DISTINCT source_id ORDER BY source_id DESC)
            FROM trade_flow_current LEFT JOIN country c ON c.iso3 = partner_iso3
            WHERE mineral_id = $mineral AND commodity_code = $code AND flow = 'import'
              AND reporter_iso3 = $importer AND ($iso3 IS NULL OR partner_iso3 = $iso3)
              AND period_start BETWEEN CAST($start || '-01' AS DATE) AND CAST($end || '-01' AS DATE)
            GROUP BY label
            ORDER BY {"sum(value_usd) DESC" if args.group_by == "country" else "label"}
            """,
            {
                **{"mineral": ctx.mineral.id, "code": code.code, "importer": IMPORTER},
                **{"iso3": iso3, "start": args.start, "end": args.end},
            },
        ).fetchall()
    except duckdb.ConversionException:
        raise ToolError("start and end must be months written as YYYY-MM") from None
    earliest, latest = ctx.con.execute(
        "SELECT strftime(min(period_start), '%Y-%m'), strftime(max(period_start), '%Y-%m') "
        "FROM trade_flow_current WHERE mineral_id = ? AND commodity_code = ?",
        [ctx.mineral.id, code.code],
    ).fetchall()[0]
    if not rows:
        raise ToolError(f"No imports from {name} then. The data runs from {earliest} to {latest}.")
    if len(rows) > _MAX_MONTHS and args.group_by == "month":
        raise ToolError(
            f"That is {len(rows)} months. Ask for {_MAX_MONTHS} or fewer, or group by year."
        )
    findings = []
    for label, kg, usd, unknown, sources in rows:
        partner = label if args.group_by == "country" else name
        # The months asked for and covered, not only those with a shipment.
        first, last = max(args.start, earliest), min(args.end, latest)
        if args.group_by == "year":
            first, last = max(first, f"{label}-01"), min(last, f"{label}-12")
        elif args.group_by == "month":
            first = last = label
        period = first if first == last else f"{first} to {last}"
        weight = f"{kg:,.0f} kg" if kg is not None else "weight not reported"
        price = f", averaging ${usd / kg:,.0f} per kg" if kg and not unknown else ""
        gap = f" Weight is missing for {unknown} entries." if unknown and kg is not None else ""
        findings.append(
            Finding(
                f"US imports of {code.description}, code {code.code}, from {partner}, {period}: "
                f"{weight}, ${usd:,.0f}{price}.{gap}",
                tuple(sources),
                0.9,
                code.caution,
            )
        )
    return findings


def usgs_statistics(ctx: Context, args: UsgsStatistics) -> list[Finding]:
    rows = ctx.con.execute(
        """
        WITH newest AS (
            SELECT * FROM usgs_observation WHERE mineral_id = ?
            QUALIFY edition = max(edition) OVER () AND source_id = max(source_id) OVER ()
        )
        SELECT concat_ws(', ', statistic, statistic_detail), coalesce(area_raw, ''), unit,
               source_id,
               list({'period': period_raw, 'raw': value_raw, 'value': value,
                     'status': value_status, 'estimated': is_estimated} ORDER BY period_raw),
               bool_or(is_estimated)
        FROM newest
        WHERE value_status IN ('reported', 'bound', 'zero')
          AND CASE WHEN ? = 'us' THEN section LIKE 'Salient%' OR section = 'Import Sources'
                   ELSE section LIKE 'World%' END
        GROUP BY ALL ORDER BY 1, 2
        """,
        [ctx.mineral.id, args.topic],
    ).fetchall()
    findings = []
    for detail, area, unit, source_id, cells, estimated in rows:
        figures = "; ".join(
            f"{cell['period']}: "
            + ("$" if (unit or "").startswith("dollars") else "")
            + (cell["raw"] if cell["status"] == "bound" else f"{cell['value']:,.10g}")
            + ("%" if unit == "percent" else "")
            + (" (estimate)" if cell["estimated"] else "")
            for cell in cells
        )
        place = f", {area}" if area else ""
        findings.append(
            Finding(
                f"USGS: {detail}{place}, in {unit}. {figures}.",
                (source_id,),
                0.7 if estimated else 0.9,
            )
        )
    return findings


def companies(ctx: Context, args: Companies) -> list[Finding]:
    iso3 = _country(ctx, args.country)[0] if args.country else None
    rows = ctx.con.execute(
        "SELECT company_id, name, operates_in, stages, status, role, us_relevance, confidence "
        "FROM company WHERE mineral_id = ? AND (? IS NULL OR list_contains(stages, ?)) "
        "AND (? IS NULL OR list_contains(operates_in, ?)) ORDER BY name",
        [ctx.mineral.id, args.stage, args.stage, iso3, iso3],
    ).fetchall()
    places = dict(ctx.con.execute("SELECT iso3, name FROM country").fetchall())
    findings = []
    for company_id, name, operates_in, stages, status, role, relevance, confidence in rows:
        found = [
            Finding(
                f"{name} ({status}). {role} {relevance} Works in: "
                f"{', '.join(places[i] for i in operates_in) or 'not stated by the source'}. "
                f"Steps: {', '.join(PRODUCTS[s].lower() for s in stages)}.",
                _evidence_sources(ctx, "company", company_id),
                confidence,
            ),
            *_facilities(ctx, company_id, name, places),
            *_links(ctx, company_id),
        ]
        if args.keyword:
            word = args.keyword.lower()
            if not any(word in finding.text.lower() for finding in found):
                continue
        findings += found
    if not findings:
        raise ToolError("No listed company matches. The list is hand-picked, so it has gaps.")
    return list(dict.fromkeys(findings))


def _evidence_sources(ctx: Context, claim_type: str, claim_id: str) -> tuple[str, ...]:
    rows = ctx.con.execute(
        "SELECT source_id FROM company_evidence "
        "WHERE mineral_id = ? AND claim_type = ? AND claim_id = ? ORDER BY rowid",
        [ctx.mineral.id, claim_type, claim_id],
    ).fetchall()
    return tuple(dict.fromkeys(row[0] for row in rows))


def _facilities(ctx: Context, company_id: str, name: str, places: dict[str, str]) -> list[Finding]:
    return [
        Finding(
            f"{name} has a plant: {plant}, {places[iso3]} ({status}). "
            f"Steps: {', '.join(PRODUCTS[s].lower() for s in stages)}.",
            _evidence_sources(ctx, "facility", facility_id),
            confidence,
        )
        for facility_id, plant, iso3, stages, status, confidence in ctx.con.execute(
            "SELECT facility_id, name, iso3, stages, status, confidence FROM facility "
            "WHERE mineral_id = ? AND company_id = ? ORDER BY name",
            [ctx.mineral.id, company_id],
        ).fetchall()
    ]


_LINK_WORDS = {
    "supplies": "supplies",
    "owns": "owns part of",
    "licenses": "licenses technology to",
    "develops_with": "develops technology with",
}


def _links(ctx: Context, company_id: str) -> list[Finding]:
    findings = []
    for (
        link_id,
        seller,
        buyer,
        link_type,
        product,
        share,
        status,
        ends,
        note,
        level,
    ) in ctx.con.execute(
        "SELECT link_id, a.name, b.name, link_type, product, ownership_share, l.status, ends, "
        "note, l.confidence FROM company_link l "
        "JOIN company a ON a.company_id = from_company_id AND a.mineral_id = l.mineral_id "
        "JOIN company b ON b.company_id = to_company_id AND b.mineral_id = l.mineral_id "
        "WHERE l.mineral_id = ? AND ? IN (from_company_id, to_company_id) ORDER BY link_id",
        [ctx.mineral.id, company_id],
    ).fetchall():
        parts = [
            f"{seller} {_LINK_WORDS[link_type]} {buyer}",
            f"product: {product}" if product else None,
            f"stake: {_percent(share)}" if share else None,
            "unconfirmed: the source is old and the link may have ended"
            if status == "unconfirmed"
            else None,
            f"announced to end {ends}" if ends else None,
        ]
        text = "; ".join(filter(None, parts)) + "." + (f" {note}" if note else "")
        findings.append(Finding(text, _evidence_sources(ctx, "link", link_id), level))
    return findings


def background_notes(ctx: Context, args: BackgroundNotes) -> list[Finding]:
    rows = ctx.con.execute(
        "SELECT happened, summary, quote, source_id, confidence FROM background_note "
        "WHERE mineral_id = ? AND (? IS NULL OR topic = ?) ORDER BY topic, happened, note_id",
        [ctx.mineral.id, args.topic, args.topic],
    ).fetchall()
    return [
        Finding(
            (f"{happened}: " if happened else "") + f'{summary} Source\'s words: "{quote}"',
            (source_id,),
            confidence,
        )
        for happened, summary, quote, source_id, confidence in rows
    ]


def search_regulations(ctx: Context, args: SearchRegulations) -> list[Finding]:
    words = (args.query or "").lower().split()
    try:
        rows = ctx.con.execute(
            """
            SELECT publication_date, document_type, title, agencies, coalesce(action, ''),
                   coalesce(abstract, ''), coalesce(excerpt, ''), effective_date, source_id
            FROM regulatory_document_current
            WHERE mineral_id = $mineral AND NOT is_incidental
              AND publication_date >= CAST($since AS DATE)
              AND list_bool_and([true] || list_transform($words, lambda w: contains(
                    lower(concat_ws(' ', title, action, abstract, excerpt)), w)))
            ORDER BY publication_date DESC LIMIT 8
            """,
            {"mineral": ctx.mineral.id, "since": args.since, "words": words},
        ).fetchall()
    except duckdb.ConversionException:
        raise ToolError("since must be a date written as YYYY-MM-DD") from None
    if not rows:
        raise ToolError("No document matches. Try fewer words or an earlier date.")
    findings = []
    for day, kind, title, agencies, action, abstract, excerpt, effective, source_id in rows:
        parts = [
            f"Federal Register, {day}: {kind} by {', '.join(agencies)}: {title}.",
            f"Action: {action}" if action else None,
            f"Effective {effective}." if effective else None,
            f"Abstract: {abstract[:600]}" if abstract else None,
            f"Passage that names {ctx.mineral.name.lower()}: {excerpt[:600]}" if excerpt else None,
        ]
        findings.append(Finding(" ".join(filter(None, parts)), (source_id,), 0.9))
    return findings


def recent_events(ctx: Context, args: RecentEvents) -> list[Finding]:
    try:
        since = date.fromisoformat(args.since)
    except ValueError:
        raise ToolError("since must be a date written as YYYY-MM-DD") from None
    labels = log.node_labels(ctx.con, ctx.mineral.id)
    findings = []
    for event in log.events(ctx.con, ctx.mineral.id, since=since):
        if args.kind and event.kind != args.kind:
            continue
        official = any(r.origin == "federal_register" for r in event.reports)
        shown = _reports_to_show(event)
        reports = " ".join(
            ("Federal Register, " if r.origin == "federal_register" else "News headline, ")
            + f'{r.published_on}, {r.publisher}: "{r.title}".'
            for r in shown
        )
        more = len(event.reports) - len(shown)
        touched = ", ".join(labels.get(node, node) for node in event.nodes)
        text = (
            f"{reports}"
            + (f" Reports not shown: {more}." if more else "")
            + f" Kind: {event.kind.replace('_', ' ')}. Effect on US supply if it goes ahead: "
            f"{event.effect}. Touches: {touched or 'not clear'}."
        )
        if args.keyword and args.keyword.lower() not in text.lower():
            continue
        findings.append(
            Finding(
                text,
                tuple(r.source_id for r in shown),
                0.9 if official else 0.5,
                None if official else _HEADLINE_ONLY,
            )
        )
    if not findings:
        raise ToolError("The monitor logged no such event. Try an earlier date or fewer filters.")
    return findings[:_MAX_EVENTS]


_HEADLINE_ONLY = (
    "Only headlines were read, and a model judged the kind, effect and what it touches. Say it was "
    "reported, not that it is confirmed, and add no detail that the headline does not give."
)


def _reports_to_show(event: log.Event) -> list[log.Report]:
    """The first report and the newest ones. A later headline can change the story."""
    return list(dict.fromkeys((event.reports[0], *event.reports[1:][-(_MAX_REPORTS - 1) :])))


def calculate(ctx: Context, args: Calculate) -> list[Finding]:
    if args.operation == "sum":
        if len(args.values) < 2:
            raise ToolError("sum needs at least two values")
    elif len(args.values) != 2:
        raise ToolError(f"{args.operation} needs exactly two values")
    if len(args.evidence_ids) != len(args.values):
        raise ToolError("Give one evidence id for each value, in the same order")
    used: list[Evidence] = []
    for value, evidence_id in zip(args.values, args.evidence_ids, strict=True):
        item = ctx.ledger.get(evidence_id)
        if item is None:
            raise ToolError(f"There is no evidence {evidence_id}")
        if not any(matches(value, found) for found in numbers(item.text)):
            raise ToolError(f"{evidence_id} does not print {value:,.10g}")
        used.append(item)
    if faults := unsupported(args.label, used, ctx.mineral.abbreviations):
        raise ToolError(f"The label must describe the inputs only: {'; '.join(faults)}")
    a, b = args.values[0], args.values[1]
    if args.operation != "sum" and args.operation != "difference":
        divisor = a if args.operation == "percent_change" else b
        if divisor == 0:
            raise ToolError("That divides by zero")
    result = {
        "sum": lambda: f"{sum(args.values):,.10g}",
        "difference": lambda: f"{a - b:,.10g}",
        "ratio": lambda: f"{a / b:,.2f} times",
        "percent_change": lambda: f"{100 * (b - a) / a:,.1f}% change",
        "percent_of": lambda: f"{100 * a / b:,.1f}%",
    }[args.operation]()
    inputs = ", ".join(
        f"{value:,.10g} [{item.id}]" for value, item in zip(args.values, used, strict=True)
    )
    sources = tuple(dict.fromkeys(s.source_id for item in used for s in item.sources))
    basis = " ".join(dict.fromkeys(item.text for item in used))
    return [
        Finding(
            f"Calculated, {args.label}: {result} ({args.operation} of {inputs}). Worked out from: "
            f"{basis}",
            sources,
            min(item.confidence for item in used),
        )
    ]


@dataclass(frozen=True)
class Tool:
    name: str
    input: type[_Input]
    run: Callable[[Context, Any], list[Finding]]

    def definition(self) -> ToolParam:
        return {
            "name": self.name,
            "description": " ".join((self.input.__doc__ or "").split()),
            "input_schema": anthropic.transform_schema(self.input),
            "strict": True,
        }


TOOLS = (
    Tool("supply_shares", SupplyShares, supply_shares),
    Tool("remove_country", RemoveCountry, remove_country),
    Tool("us_imports", UsImports, us_imports),
    Tool("usgs_statistics", UsgsStatistics, usgs_statistics),
    Tool("companies", Companies, companies),
    Tool("background_notes", BackgroundNotes, background_notes),
    Tool("search_regulations", SearchRegulations, search_regulations),
    Tool("recent_events", RecentEvents, recent_events),
    Tool("calculate", Calculate, calculate),
)
