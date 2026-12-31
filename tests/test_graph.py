"""The graph is built from the real USGS, metal and company data, plus made-up wafer imports."""

from pathlib import Path

import duckdb
import pytest

from gallium_watch.config import MineralConfig
from gallium_watch.graph import build, export, metrics

ROOT = Path(__file__).parent.parent
FIXTURES = ROOT / "tests" / "fixtures"
USA = "country:USA"


def test_every_edge_has_a_source_and_a_confidence(
    graph: metrics.Graph, stored: duckdb.DuckDBPyConnection
) -> None:
    assert graph.number_of_edges() > 100
    for _, _, key, data in graph.edges(keys=True, data=True):
        assert data["source_url"].startswith("https://"), key
        assert data["confidence"] in (0.5, 0.7, 0.9), key
    unsourced = stored.execute(
        "SELECT edge_id FROM graph_edge ANTI JOIN graph_edge_source USING (edge_id)"
    ).fetchall()
    assert unsourced == []


def test_shares_match_the_published_figures(graph: metrics.Graph) -> None:
    steps = metrics.measured_steps(graph, USA)
    assert list(steps) == ["primary", "refining", "wafer"]
    assert steps["primary"].shares["country:CHN"] == pytest.approx(900 / 909)
    assert steps["refining"].total == pytest.approx(
        11_000, rel=0.01
    )  # USGS prints 11,000 for 2024.
    assert steps["wafer"].hhi == pytest.approx(60**2 + 30**2 + 10**2)
    # Curated trade between other countries must not leak into US import shares.
    assert graph.has_edge("country:CHN", "country:JPN")
    assert sum(steps["refining"].shares.values()) == pytest.approx(1)


def test_hhi_bounds() -> None:
    assert metrics.hhi([1.0]) == 10_000
    assert metrics.hhi([0.1] * 10) == pytest.approx(1_000)


def test_removing_a_raw_producer_reaches_later_steps(graph: metrics.Graph) -> None:
    removals = {r.country: r for r in metrics.remove_countries(graph, USA)}
    china, taiwan = removals["country:CHN"], removals["country:TWN"]
    assert china.direct["wafer"] == 0
    assert china.knock_on["wafer"] == pytest.approx(900 / 909)
    assert taiwan.knock_on["wafer"] == taiwan.direct["wafer"] == pytest.approx(0.6)
    assert metrics.remove_countries(graph, USA)[0] == china


def test_companies_are_placed_by_plant_not_head_office(graph: metrics.Graph) -> None:
    removals = {r.country: r for r in metrics.remove_countries(graph, USA)}
    assert "company:axt" in removals["country:CHN"].companies
    assert not graph.has_edge("company:axt", USA)


def test_company_removal_strands_only_buyers_without_another_supplier(
    graph: metrics.Graph,
) -> None:
    removals = {r.company: r for r in metrics.remove_companies(graph, USA)}
    assert "company:lumentum" in removals["company:iqe"].stranded
    assert "company:macom" not in removals["company:iqe"].stranded  # WIN also supplies it.
    assert removals["company:tsmc"].stranded == ()  # GlobalFoundries also supplies Navitas.
    assert "company:alcoa" not in removals  # Planned, so there is nothing to remove yet.


def test_large_suppliers_without_a_listed_company_are_reported(graph: metrics.Graph) -> None:
    assert metrics.uncovered(graph, USA) == []
    # Taiwan's only listed wafer suppliers grow layers on wafers, which the customs code includes.
    graph.remove_nodes_from(["company:vpec", "company:iqe"])
    assert metrics.uncovered(graph, USA) == [("wafer", "country:TWN")]


def test_grown_layer_makers_count_towards_wafer_imports(graph: metrics.Graph) -> None:
    removals = {r.company: r for r in metrics.remove_companies(graph, USA)}
    assert removals["company:vpec"].ceilings == {"wafer": pytest.approx(0.6)}
    assert "company:skyworks" not in removals["company:iqe"].stranded  # VPEC also supplies it.


def test_outputs(
    graph: metrics.Graph,
    stored: duckdb.DuckDBPyConnection,
    mineral: MineralConfig,
    tmp_path: Path,
) -> None:
    data = export.payload(stored, graph, mineral)
    data["companies"][0]["role"] = "</script><b>"
    export.write_page(data, tmp_path / "graph.html")
    page = (tmp_path / "graph.html").read_text(encoding="utf-8")
    assert "__DATA__" not in page and "</script><b>" not in page

    text = export.tables(data)
    assert "| 1 | China | 99% |" in text
    unknown = next(line for line in text.splitlines() if "risk unknown, not low" in line)
    assert "RTX (Raytheon)" in unknown
    doc = tmp_path / "doc.md"
    doc.write_text("before\n<!-- tables:start -->\nold\n<!-- tables:end -->\nafter\n")
    export.write_tables(text, doc)
    written = doc.read_text(encoding="utf-8")
    assert (
        written.startswith("before\n") and written.endswith("\nafter\n") and "old\n" not in written
    )


def test_build_needs_the_other_ingests_first(
    con: duckdb.DuckDBPyConnection, mineral: MineralConfig
) -> None:
    with pytest.raises(ValueError, match="run ingest-usgs first"):
        build.build(con, mineral)
