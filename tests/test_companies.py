"""These run on the real list, because the list itself is what needs checking."""

from pathlib import Path
from typing import Any

import duckdb
import pytest
import yaml
from pydantic import ValidationError

from gallium_watch.ingest import companies

PATH = Path(__file__).parent.parent / "config" / "companies" / "gallium.yaml"


@pytest.fixture
def raw() -> dict[str, Any]:
    loaded: dict[str, Any] = yaml.safe_load(PATH.read_text(encoding="utf-8"))
    return loaded


def test_every_claim_has_a_source_url(con: duckdb.DuckDBPyConnection, tmp_path: Path) -> None:
    company_list = companies.load(PATH)
    for _ in range(2):  # A repeat run replaces the rows instead of adding to them.
        result = companies.ingest(con, company_list=company_list, data_dir=tmp_path)
    assert 15 <= result.companies <= 23
    uncited = con.execute(
        "SELECT claim_id FROM (SELECT company_id AS claim_id, 'company' AS claim_type FROM company "
        "UNION ALL SELECT link_id, 'link' FROM company_link) "
        "ANTI JOIN (SELECT * FROM company_evidence JOIN source_document USING (source_id) "
        "WHERE url LIKE 'https://%') USING (claim_id, claim_type)"
    ).fetchall()
    assert uncited == []
    counts = con.execute(
        "SELECT (SELECT count(*) FROM company), (SELECT count(*) FROM company_link), "
        "(SELECT count(*) FROM source_document)"
    ).fetchone()
    assert counts == (result.companies, result.links, result.sources)


def test_countries_are_known(con: duckdb.DuckDBPyConnection) -> None:
    known = {row[0] for row in con.execute("SELECT iso3 FROM country").fetchall()}
    for company in companies.load(PATH).companies:
        assert {company.country, *company.operates_in} <= known, company.id


def test_unconfirmed_links_score_lowest() -> None:
    for link in companies.load(PATH).links:
        assert (link.status == "unconfirmed") == (link.confidence == 0.5), link.id


@pytest.mark.parametrize(
    ("section", "change", "message"),
    [
        ("links", {"to": "nobody"}, "not listed"),
        ("links", {"evidence": [{"source": "nowhere", "quote": "x"}]}, "cited but not listed"),
        ("links", {"evidence": []}, "at least 1 item"),
        ("links", {"share": 0.5}, "share is required for owns"),
        ("facilities", {"company": "nobody"}, "companies not listed"),
        ("facilities", {"country": "USA"}, "not in operates_in"),
        ("facilities", {"stages": ["device"]}, "not all stages"),
        ("country_facts", {"to_country": "JPN"}, "refines needs neither"),
        ("companies", {"confidence": 0.95}, "0.5, 0.7 or 0.9"),
        ("companies", {"id": "vital"}, "repeated company ids"),
    ],
)
def test_bad_entries_are_rejected(
    raw: dict[str, Any], section: str, change: dict[str, Any], message: str
) -> None:
    raw[section][0] |= change
    with pytest.raises(ValidationError, match=message):
        companies.CompanyList.model_validate(raw)
