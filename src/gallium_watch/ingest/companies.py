"""Load the hand-picked companies, their plants, and the links between them.

The list in config/companies/ is written by hand, so this module checks it instead of fetching it:
every claim needs a quote and a known source, and every link must join two listed companies.
Each cited page is stored as a source that holds only the quotes, not the whole page.
"""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Literal, Self

import duckdb
import yaml
from pydantic import Field, HttpUrl, model_validator

from gallium_watch import db
from gallium_watch.ingest import excerpts
from gallium_watch.ingest.excerpts import Confidence, Source, Strict

Stage = Literal["primary", "refining", "wafer", "epitaxy", "device"]


class Evidence(Strict):
    source: str
    quote: str = Field(min_length=1)


class Company(Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    name: str
    country: str
    operates_in: list[str]
    """Empty when the source does not say where the gallium work happens."""
    stages: list[Stage] = Field(min_length=1)
    status: Literal["active", "planned"]
    role: str
    us_relevance: str
    confidence: Confidence
    evidence: list[Evidence] = Field(min_length=1)


class Link(Strict):
    from_id: str = Field(alias="from")
    to_id: str = Field(alias="to")
    type: Literal["supplies", "owns", "licenses", "develops_with"]
    product: str | None = None
    share: float | None = Field(default=None, gt=0, le=1)
    status: Literal["active", "unconfirmed"]
    ends: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    note: str | None = None
    confidence: Confidence
    evidence: list[Evidence] = Field(min_length=1)

    @property
    def id(self) -> str:
        return f"{self.from_id}-{self.type}-{self.to_id}"

    @model_validator(mode="after")
    def _share_only_for_ownership(self) -> Self:
        if (self.type == "owns") != (self.share is not None):
            raise ValueError(f"{self.id}: share is required for owns and not allowed otherwise")
        return self


class Facility(Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    company: str
    name: str
    country: str
    stages: list[Stage] = Field(min_length=1)
    status: Literal["active", "planned"]
    confidence: Confidence
    evidence: list[Evidence] = Field(min_length=1)


class Step(Strict):
    """One product being made into the next."""

    from_stage: Stage = Field(alias="from")
    to_stage: Stage = Field(alias="to")
    confidence: Confidence
    evidence: list[Evidence] = Field(min_length=1)

    @property
    def id(self) -> str:
        return f"{self.from_stage}-made_into-{self.to_stage}"


class CountryFact(Strict):
    country: str
    type: Literal["refines", "exports_to", "supplies"]
    to_country: str | None = None
    to_company: str | None = None
    stage: Stage
    share: float | None = Field(default=None, gt=0, le=1)
    period: str
    note: str | None = None
    confidence: Confidence
    evidence: list[Evidence] = Field(min_length=1)

    @property
    def id(self) -> str:
        target = self.to_country or self.to_company or self.stage
        return f"{self.country}-{self.type}-{target}".lower()

    @model_validator(mode="after")
    def _target_fits_type(self) -> Self:
        targets = (self.to_country is not None, self.to_company is not None)
        needed = {"refines": (False, False), "exports_to": (True, False), "supplies": (False, True)}
        if targets != needed[self.type]:
            raise ValueError(
                f"{self.id}: exports_to needs only to_country, supplies needs only to_company, "
                "and refines needs neither"
            )
        return self


class LeftOut(Strict):
    name: str
    reason: str
    url: HttpUrl


class CompanyList(Strict):
    mineral: str
    reviewed_on: date
    sources: dict[str, Source]
    companies: list[Company] = Field(min_length=1)
    links: list[Link]
    facilities: list[Facility] = Field(default=[])
    steps: list[Step] = Field(default=[])
    country_facts: list[CountryFact] = Field(default=[])
    left_out: list[LeftOut] = Field(default=[])

    def claims(self) -> Iterator[tuple[str, str, Evidence]]:
        """Yield (claim type, claim id, evidence) for every quote in the list."""
        groups: dict[str, Sequence[Company | Link | Facility | Step | CountryFact]] = {
            "company": self.companies,
            "link": self.links,
            "facility": self.facilities,
            "step": self.steps,
            "country_fact": self.country_facts,
        }
        for claim_type, claims in groups.items():
            for claim in claims:
                for evidence in claim.evidence:
                    yield claim_type, claim.id, evidence

    @model_validator(mode="after")
    def _references_exist(self) -> Self:
        ids = [company.id for company in self.companies]
        repeatable = {
            "company": ids,
            "link": [link.id for link in self.links],
            "facility": [facility.id for facility in self.facilities],
            "step": [step.id for step in self.steps],
            "country fact": [fact.id for fact in self.country_facts],
        }
        for kind, values in repeatable.items():
            if repeated := {value for value in values if values.count(value) > 1}:
                raise ValueError(f"repeated {kind} ids: {sorted(repeated)}")
        ends = {end for link in self.links for end in (link.from_id, link.to_id)}
        if unknown := ends - set(ids):
            raise ValueError(f"links name companies that are not listed: {sorted(unknown)}")
        named = {facility.company for facility in self.facilities}
        named |= {fact.to_company for fact in self.country_facts if fact.to_company}
        if unknown := named - set(ids):
            raise ValueError(f"plants or facts name companies not listed: {sorted(unknown)}")
        for facility in self.facilities:
            company = next(c for c in self.companies if c.id == facility.company)
            if facility.country not in company.operates_in:
                raise ValueError(f"{facility.id}: {facility.country} is not in operates_in")
            if not set(facility.stages) <= set(company.stages):
                raise ValueError(f"{facility.id}: stages are not all stages of {company.id}")
        cited = {evidence.source for _, _, evidence in self.claims()}
        if cited != self.sources.keys():
            raise ValueError(
                f"sources that are cited but not listed, or listed but not cited: "
                f"{sorted(cited ^ self.sources.keys())}"
            )
        return self


@dataclass(frozen=True)
class IngestResult:
    companies: int
    links: int
    sources: int


def load(path: Path) -> CompanyList:
    return CompanyList.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def _store_sources(
    company_list: CompanyList, data_dir: Path
) -> tuple[dict[str, str], list[db.SourceDocument]]:
    """Save the quotes taken from each page, and return its source id by the key in the list."""
    documents = {
        key: excerpts.store(
            source,
            kind="company",
            key=key,
            quotes={e.quote for _, _, e in company_list.claims() if e.source == key},
            reviewed_on=company_list.reviewed_on,
            data_dir=data_dir,
        )
        for key, source in company_list.sources.items()
    }
    return {key: d.source_id for key, d in documents.items()}, list(documents.values())


def ingest(
    con: duckdb.DuckDBPyConnection, *, company_list: CompanyList, data_dir: Path
) -> IngestResult:
    """Replace the mineral's companies, links and evidence with the list."""
    mineral = company_list.mineral
    source_ids, documents = _store_sources(company_list, data_dir)
    with db.transaction(con):
        for document in documents:
            db.record_source(con, document)
        for table in (
            *("company_evidence", "company_link", "company"),
            *("facility", "supply_step", "country_fact"),
        ):
            con.execute(f"DELETE FROM {table} WHERE mineral_id = ?", [mineral])
        con.executemany(
            "INSERT INTO company VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    *(c.id, mineral, c.name, c.country, c.operates_in, c.stages),
                    *(c.status, c.role, c.us_relevance, c.confidence),
                )
                for c in company_list.companies
            ],
        )
        if company_list.links:
            con.executemany(
                "INSERT INTO company_link VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        *(link.id, mineral, link.from_id, link.to_id, link.type, link.product),
                        *(link.share, link.status, link.ends, link.note, link.confidence),
                    )
                    for link in company_list.links
                ],
            )
        if company_list.facilities:
            con.executemany(
                "INSERT INTO facility VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (f.id, mineral, f.company, f.name, f.country, f.stages, f.status, f.confidence)
                    for f in company_list.facilities
                ],
            )
        if company_list.steps:
            con.executemany(
                "INSERT INTO supply_step VALUES (?, ?, ?, ?, ?)",
                [
                    (s.id, mineral, s.from_stage, s.to_stage, s.confidence)
                    for s in company_list.steps
                ],
            )
        if company_list.country_facts:
            con.executemany(
                "INSERT INTO country_fact VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        *(f.id, mineral, f.country, f.type, f.to_country, f.to_company),
                        *(f.stage, f.share, f.period, f.note, f.confidence),
                    )
                    for f in company_list.country_facts
                ],
            )
        con.executemany(
            "INSERT INTO company_evidence VALUES (?, ?, ?, ?, ?, ?)",
            [
                (
                    *(mineral, claim_type, claim_id, source_ids[e.source], e.quote),
                    company_list.sources[e.source].text_checked,
                )
                for claim_type, claim_id, e in company_list.claims()
            ],
        )
    return IngestResult(len(company_list.companies), len(company_list.links), len(documents))
