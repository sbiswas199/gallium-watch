"""Measure chokepoints: concentration, single points of failure, and what a removal breaks.

Shares exist for three steps only: world production of raw metal, and US imports of metal and of
wafers. Later steps have companies but no volumes, so they get no concentration figure.
"""

from collections.abc import Iterable
from dataclasses import dataclass

import networkx as nx

from gallium_watch.graph.build import PRODUCTS

Graph = nx.MultiDiGraph  # Stubs make this generic, but it cannot be subscripted at runtime.

HIGH_CONCENTRATION = 1800
"""US Department of Justice and FTC Merger Guidelines (2023), guideline 1."""

SINGLE_POINT = 0.5
"""A supplier above this share cannot be replaced even if every other supplier doubles."""

PRIMARY = "primary"


@dataclass(frozen=True)
class Step:
    """One measured step of the chain."""

    stage: str
    shares: dict[str, float]
    """Share by country node, largest first."""
    other_shares: dict[str, float]
    """The same by value instead of weight, or the reverse. Empty when there is only one."""
    unit: str
    period: str
    total: float

    @property
    def hhi(self) -> float:
        return hhi(self.shares.values())

    @property
    def other_hhi(self) -> float | None:
        return hhi(self.other_shares.values()) if self.other_shares else None


@dataclass(frozen=True)
class CountryRemoval:
    country: str
    direct: dict[str, float]
    """Share of each measured step that the country supplies itself."""
    knock_on: dict[str, float]
    """Share lost if the raw metal it makes is also gone and nothing replaces it."""
    companies: tuple[str, ...]
    """Active listed companies that work there."""

    @property
    def score(self) -> float:
        return max(self.direct.values())


@dataclass(frozen=True)
class CompanyRemoval:
    company: str
    customers: tuple[str, ...]
    """Companies it is known to supply."""
    stranded: tuple[str, ...]
    """Customers with no other supplier in the graph. Links marked unconfirmed count."""
    ceilings: dict[str, float]
    """The most it could supply itself at each step: the share of the countries it works in."""


def hhi(shares: Iterable[float]) -> float:
    """Herfindahl-Hirschman index: the sum of squared percentage shares, from near 0 to 10,000."""
    return sum((100 * share) ** 2 for share in shares)


def measured_steps(graph: "Graph[str]", importer: str) -> dict[str, Step]:
    """Production, and imports of the importer, by stage."""
    edges: dict[str, list[tuple[str, dict[str, object]]]] = {}
    for from_node, to_node, data in graph.edges(data=True):
        is_production = data["type"] == "produces"
        is_import = data["type"] == "exports_to" and to_node == importer
        if (is_production or is_import) and data["share"] is not None:
            edges.setdefault(data["stage"], []).append((from_node, data))
    steps = {}
    order = list(PRODUCTS)
    for stage, found in sorted(edges.items(), key=lambda item: order.index(item[0])):
        found.sort(key=lambda item: -_number(item[1]["share"]))
        shares = {node: _number(data["share"]) for node, data in found}
        if abs(sum(shares.values()) - 1) > 1e-6:
            raise ValueError(f"{stage} shares add up to {sum(shares.values())}, not 1")
        steps[stage] = Step(
            stage=stage,
            shares=shares,
            other_shares={
                node: _number(data["other_share"])
                for node, data in found
                if data["other_share"] is not None
            },
            unit=str(found[0][1]["unit"]),
            period=str(found[0][1]["period"]),
            total=sum(_number(data["quantity"]) for _, data in found),
        )
    return steps


def _number(value: object) -> float:
    if not isinstance(value, int | float):
        raise TypeError(f"expected a number, not {value!r}")
    return float(value)


def _active(graph: "Graph[str]", edge_type: str) -> list[tuple[str, str, dict[str, object]]]:
    return [
        (a, b, data)
        for a, b, data in graph.edges(data=True)
        if data["type"] == edge_type and data["status"] != "planned"
    ]


def remove_countries(graph: "Graph[str]", importer: str) -> list[CountryRemoval]:
    """Remove each supplier country in turn, worst first.

    The knock-on figure is a worst case. It assumes every other country draws on one world pool of
    raw metal, and ignores scrap, stocks, idle plants and anyone else raising output.
    """
    steps = measured_steps(graph, importer)
    raw = steps[PRIMARY].shares
    workers: dict[str, list[str]] = {}
    for company, country, _ in _active(graph, "operates_in"):
        workers.setdefault(country, []).append(company)
    removals = []
    for country in {node for step in steps.values() for node in step.shares}:
        direct = {stage: step.shares.get(country, 0.0) for stage, step in steps.items()}
        raw_left = 1 - raw.get(country, 0.0)
        knock_on = {
            stage: lost if stage == PRIMARY else 1 - (1 - lost) * raw_left
            for stage, lost in direct.items()
        }
        removals.append(
            CountryRemoval(country, direct, knock_on, tuple(sorted(workers.get(country, []))))
        )
    return sorted(removals, key=lambda r: (-r.score, r.country))


def remove_companies(graph: "Graph[str]", importer: str) -> list[CompanyRemoval]:
    """Remove each active company in turn. No company publishes volumes, so there is no loss figure.

    What can be said is which known customers it strands, and the most it could account for.
    """
    steps = measured_steps(graph, importer)
    suppliers: dict[str, set[str]] = {}
    customers: dict[str, set[str]] = {}
    for a, b, _ in _active(graph, "supplies"):
        suppliers.setdefault(b, set()).add(a)
        customers.setdefault(a, set()).add(b)
    places: dict[str, set[str]] = {}
    for company, country, _ in _active(graph, "operates_in"):
        places.setdefault(company, set()).add(country)
    makes: dict[str, set[str]] = {}
    for maker, product, _ in _active(graph, "makes"):
        makes.setdefault(maker, set()).add(product.partition(":")[2])
    removals = []
    for company in sorted(node for node in makes if graph.nodes[node]["type"] == "company"):
        served = customers.get(company, set())
        ceilings = {
            stage: sum(step.shares.get(country, 0.0) for country in places.get(company, set()))
            for stage, step in steps.items()
            if _feeds(makes[company], stage)
        }
        removals.append(
            CompanyRemoval(
                company=company,
                customers=tuple(sorted(served)),
                stranded=tuple(sorted(c for c in served if suppliers[c] == {company})),
                ceilings={stage: value for stage, value in ceilings.items() if value > 0},
            )
        )
    return sorted(removals, key=lambda r: (-len(r.stranded), -len(r.customers), r.company))


def _feeds(made: set[str], stage: str) -> bool:
    """Whether a maker's product can be inside the customs code that measures a stage.

    Imported metal can be raw or refined. The wafer code covers wafers with grown layers too: US
    Customs puts goods with a uniform epitaxial layer under heading 3818 (see docs/chokepoints.md).
    """
    also = {"refining": PRIMARY, "wafer": "epitaxy"}
    return stage in made or also.get(stage) in made


def uncovered(graph: "Graph[str]", importer: str, *, floor: float = 0.1) -> list[tuple[str, str]]:
    """(stage, country) pairs with a large share but no active listed company making it there."""
    places = {(company, country) for company, country, _ in _active(graph, "operates_in")}
    makes = [
        (maker, product.partition(":")[2])
        for maker, product, _ in _active(graph, "makes")
        if graph.nodes[maker]["type"] == "company"
    ]
    return [
        (stage, country)
        for stage, step in measured_steps(graph, importer).items()
        for country, share in step.shares.items()
        if share >= floor
        and not any(
            (company, country) in places and _feeds({made}, stage) for company, made in makes
        )
    ]
