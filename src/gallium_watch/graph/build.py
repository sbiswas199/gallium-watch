"""Build the supply chain graph from the stored tables.

Every edge comes from a row that already has a source, so nothing here is new information.
Edges are written to graph_edge and read back into NetworkX by load().
"""

from collections.abc import Sequence
from dataclasses import astuple, dataclass

import duckdb
import networkx as nx

from gallium_watch import db
from gallium_watch.config import ImportMeasure, MineralConfig

IMPORTER = "USA"

PRODUCTS = {
    "primary": "Raw gallium",
    "refining": "Refined gallium metal",
    "wafer": "Wafers",
    "epitaxy": "Wafers with grown chip layers",
    "device": "Chips",
}
"""The product of each stage, in order."""


@dataclass(frozen=True)
class Node:
    id: str
    type: str
    label: str


@dataclass(frozen=True)
class Edge:
    """Field order matches graph_edge, without mineral_id and the main source."""

    id: str
    from_node: str
    to_node: str
    type: str
    stage: str | None
    status: str
    period: str | None
    quantity: float | None
    unit: str | None
    share: float | None
    other_share: float | None
    note: str | None
    confidence: float


@dataclass(frozen=True)
class SourcedEdge:
    edge: Edge
    sources: tuple[tuple[str, str | None], ...]
    """(source_id, quote), main source first."""


def _edge(
    from_node: str,
    to_node: str,
    edge_type: str,
    *,
    confidence: float,
    sources: Sequence[tuple[str, str | None]],
    stage: str | None = None,
    status: str = "active",
    period: str | None = None,
    quantity: float | None = None,
    unit: str | None = None,
    share: float | None = None,
    other_share: float | None = None,
    note: str | None = None,
) -> SourcedEdge:
    edge_id = "|".join(filter(None, (from_node, edge_type, to_node, stage)))
    if not sources:
        raise ValueError(f"{edge_id} has no source")
    return SourcedEdge(
        Edge(
            *(edge_id, from_node, to_node, edge_type, stage, status, period),
            *(quantity, unit, share, other_share, note, confidence),
        ),
        tuple(sources),
    )


def _evidence(
    con: duckdb.DuckDBPyConnection, mineral_id: str
) -> dict[tuple[str, str], list[tuple[str, str | None]]]:
    found: dict[tuple[str, str], list[tuple[str, str | None]]] = {}
    for claim_type, claim_id, source_id, quote in con.execute(
        "SELECT claim_type, claim_id, source_id, quote FROM company_evidence "
        "WHERE mineral_id = ? ORDER BY rowid",
        [mineral_id],
    ).fetchall():
        found.setdefault((claim_type, claim_id), []).append((source_id, quote))
    return found


def _production(con: duckdb.DuckDBPyConnection, mineral_id: str) -> list[SourcedEdge]:
    """World production by country in the newest year of the newest edition.

    Shares use the sum of the countries, because USGS rounds its printed world total.
    """
    rows = con.execute(
        """
        WITH production AS (
            SELECT * FROM usgs_observation
            WHERE mineral_id = ? AND section LIKE 'World%' AND statistic = 'Production'
              AND area_type = 'country' AND value > 0
            QUALIFY edition = max(edition) OVER () AND source_id = max(source_id) OVER ()
        )
        SELECT iso3, area_raw, year_start, value, value / sum(value) OVER (PARTITION BY year_start),
               is_estimated, source_id
        FROM production
        QUALIFY year_start = max(year_start) OVER ()
        """,
        [mineral_id],
    ).fetchall()
    if missing := [row[1] for row in rows if row[0] is None]:
        raise ValueError(f"producers without a country code: {missing}")
    return [
        _edge(
            f"country:{iso3}",
            "product:primary",
            "produces",
            stage="primary",
            period=str(year),
            quantity=value,
            unit="kg",
            share=share,
            note="USGS marks this figure as an estimate." if estimated else None,
            confidence=0.7 if estimated else 0.9,
            sources=[(source_id, None)],
        )
        for iso3, _, year, value, share, estimated, source_id in rows
    ]


def _imports(
    con: duckdb.DuckDBPyConnection, mineral_id: str, measure: ImportMeasure
) -> list[SourcedEdge]:
    """US imports of one product by country of origin, over the newest 12 months."""
    other = "value_usd" if measure.measure == "quantity_kg" else "quantity_kg"
    rows = con.execute(
        f"""
        WITH recent AS (
            SELECT * FROM trade_flow_current
            WHERE mineral_id = ? AND commodity_code = ? AND flow = 'import' AND reporter_iso3 = ?
            QUALIFY period_start > max(period_start) OVER () - INTERVAL 12 MONTH
        )
        SELECT partner_iso3, min(partner_raw), sum({measure.measure}) AS amount, sum({other}),
               list(DISTINCT source_id ORDER BY source_id DESC),
               min(min(period_start)) OVER (), max(max(period_start)) OVER ()
        FROM recent
        GROUP BY partner_iso3
        HAVING amount > 0
        """,
        [mineral_id, measure.code, IMPORTER],
    ).fetchall()
    if missing := [row[1] for row in rows if row[0] is None]:
        raise ValueError(f"trade partners without a country code: {missing}")
    total = sum(row[2] for row in rows)
    other_total = sum(row[3] or 0 for row in rows)
    return [
        _edge(
            f"country:{iso3}",
            f"country:{IMPORTER}",
            "exports_to",
            stage=measure.stage,
            period=f"{first:%Y-%m} to {last:%Y-%m}",
            quantity=amount,
            unit="kg" if measure.measure == "quantity_kg" else "USD",
            share=amount / total,
            other_share=(other_amount or 0) / other_total if other_total else None,
            note="Customs records the country of origin, not who made the raw metal.",
            confidence=0.9,
            sources=[(source_id, None) for source_id in source_ids],
        )
        for iso3, _, amount, other_amount, source_ids, first, last in rows
    ]


def _curated(con: duckdb.DuckDBPyConnection, mineral_id: str) -> list[SourcedEdge]:
    """Edges from the hand-written list: companies, plants, steps, links and country facts."""
    evidence = _evidence(con, mineral_id)
    edges: list[SourcedEdge] = []
    for company_id, operates_in, stages, status, confidence in con.execute(
        "SELECT company_id, operates_in, stages, status, confidence FROM company "
        "WHERE mineral_id = ?",
        [mineral_id],
    ).fetchall():
        node, sources = f"company:{company_id}", evidence["company", company_id]
        edges += [
            _edge(
                *(node, f"product:{stage}", "makes"),
                **{"stage": stage, "status": status, "confidence": confidence, "sources": sources},
            )
            for stage in stages
        ]
        edges += [
            _edge(
                *(node, f"country:{iso3}", "operates_in"),
                **{"status": status, "confidence": confidence, "sources": sources},
            )
            for iso3 in operates_in
        ]
    for facility_id, company_id, iso3, stages, status, confidence in con.execute(
        "SELECT facility_id, company_id, iso3, stages, status, confidence FROM facility "
        "WHERE mineral_id = ?",
        [mineral_id],
    ).fetchall():
        node, sources = f"facility:{facility_id}", evidence["facility", facility_id]
        ends = [
            (f"company:{company_id}", node, "operates"),
            (node, f"country:{iso3}", "located_in"),
        ]
        edges += [
            _edge(*end, status=status, confidence=confidence, sources=sources) for end in ends
        ]
        edges += [
            _edge(
                *(node, f"product:{stage}", "makes"),
                **{"stage": stage, "status": status, "confidence": confidence, "sources": sources},
            )
            for stage in stages
        ]
    for step_id, from_stage, to_stage, confidence in con.execute(
        "SELECT step_id, from_stage, to_stage, confidence FROM supply_step WHERE mineral_id = ?",
        [mineral_id],
    ).fetchall():
        edges.append(
            _edge(
                *(f"product:{from_stage}", f"product:{to_stage}", "made_into"),
                confidence=confidence,
                sources=evidence["step", step_id],
            )
        )
    for (
        link_id,
        from_id,
        to_id,
        link_type,
        product,
        share,
        status,
        ends_on,
        note,
        conf,
    ) in con.execute(
        "SELECT link_id, from_company_id, to_company_id, link_type, product, ownership_share, "
        "status, ends, note, confidence FROM company_link WHERE mineral_id = ?",
        [mineral_id],
    ).fetchall():
        notes = (
            f"Product: {product}." if product else None,
            f"Ends {ends_on}." if ends_on else None,
        )
        edges.append(
            _edge(
                *(f"company:{from_id}", f"company:{to_id}", link_type),
                status=status,
                share=share,
                note=" ".join(filter(None, (*notes, note))) or None,
                confidence=conf,
                sources=evidence["link", link_id],
            )
        )
    for (
        fact_id,
        iso3,
        fact_type,
        to_iso3,
        to_company,
        stage,
        share,
        period,
        note,
        conf,
    ) in con.execute(
        "SELECT fact_id, iso3, fact_type, to_iso3, to_company_id, stage, share, period, note, "
        "confidence FROM country_fact WHERE mineral_id = ?",
        [mineral_id],
    ).fetchall():
        target = (
            f"country:{to_iso3}"
            if to_iso3
            else f"company:{to_company}"
            if to_company
            else f"product:{stage}"
        )
        edges.append(
            _edge(
                *(f"country:{iso3}", target, fact_type),
                stage=stage,
                period=period,
                share=share,
                note=note,
                confidence=conf,
                sources=evidence["country_fact", fact_id],
            )
        )
    return edges


def _nodes(
    con: duckdb.DuckDBPyConnection, mineral_id: str, edges: Sequence[SourcedEdge]
) -> list[Node]:
    labels = {f"product:{stage}": label for stage, label in PRODUCTS.items()}
    for query, params in (
        ("SELECT 'country:' || iso3, name FROM country", []),
        ("SELECT 'company:' || company_id, name FROM company WHERE mineral_id = ?", [mineral_id]),
        (
            "SELECT 'facility:' || facility_id, name FROM facility WHERE mineral_id = ?",
            [mineral_id],
        ),
    ):
        labels |= dict(con.execute(query, params).fetchall())
    used = {end for e in edges for end in (e.edge.from_node, e.edge.to_node)}
    return [Node(node, node.partition(":")[0], labels[node]) for node in sorted(used)]


def build(con: duckdb.DuckDBPyConnection, mineral: MineralConfig) -> None:
    """Replace the mineral's nodes and edges with ones built from the current tables."""
    edges = _production(con, mineral.id)
    if not edges:
        raise ValueError("no production figures: run ingest-usgs first")
    for measure in mineral.graph.imports:
        found = _imports(con, mineral.id, measure)
        if not found:
            raise ValueError(f"no imports for {measure.code}: run ingest-trade first")
        edges += found
    curated = _curated(con, mineral.id)
    if not curated:
        raise ValueError("no companies: run ingest-companies first")
    edges += curated
    nodes = _nodes(con, mineral.id, edges)
    urls = dict(con.execute("SELECT source_id, url FROM source_document").fetchall())
    with db.transaction(con):
        for table in ("graph_edge_source", "graph_edge", "graph_node"):
            con.execute(f"DELETE FROM {table} WHERE mineral_id = ?", [mineral.id])
        con.executemany(
            "INSERT INTO graph_node VALUES (?, ?, ?, ?)",
            [(n.id, mineral.id, n.type, n.label) for n in nodes],
        )
        con.executemany(
            f"INSERT INTO graph_edge VALUES ({', '.join('?' * 16)})",
            [
                (
                    e.edge.id,
                    mineral.id,
                    *astuple(e.edge)[1:],
                    e.sources[0][0],
                    urls[e.sources[0][0]],
                )
                for e in edges
            ],
        )
        con.executemany(
            "INSERT INTO graph_edge_source VALUES (?, ?, ?, ?)",
            [(mineral.id, e.edge.id, source, quote) for e in edges for source, quote in e.sources],
        )


def load(con: duckdb.DuckDBPyConnection, mineral_id: str) -> "nx.MultiDiGraph[str]":
    """Read the stored graph. Node and edge attributes are the table columns."""
    graph: nx.MultiDiGraph[str] = nx.MultiDiGraph()
    for node_id, node_type, label in con.execute(
        "SELECT node_id, node_type, label FROM graph_node WHERE mineral_id = ? ORDER BY node_id",
        [mineral_id],
    ).fetchall():
        graph.add_node(node_id, type=node_type, label=label)
    cursor = con.execute(
        "SELECT edge_id, from_node, to_node, edge_type AS type, stage, status, period, quantity, "
        "unit, share, other_share, note, confidence, source_id, source_url FROM graph_edge "
        "WHERE mineral_id = ? ORDER BY edge_id",
        [mineral_id],
    )
    names = [column[0] for column in cursor.description or []]
    for row in cursor.fetchall():
        attributes = dict(zip(names, row, strict=True))
        graph.add_edge(
            attributes.pop("from_node"),
            attributes.pop("to_node"),
            key=attributes.pop("edge_id"),
            **attributes,
        )
    return graph
