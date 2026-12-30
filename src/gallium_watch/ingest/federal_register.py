"""Ingest Federal Register documents that mention the mineral.

The Federal Register is the US government's daily journal of rules, proposed rules and notices.
Each document is stored as its own source, so a repeat run adds only new or changed documents.
"""

import hashlib
import html
import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import astuple, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import duckdb
import httpx

from gallium_watch import db
from gallium_watch.config import FederalRegisterConfig, MineralConfig

API_URL = "https://www.federalregister.gov/api/v1/documents.json"

_FIELDS = (
    "document_number",
    "type",
    "title",
    "action",
    "abstract",
    "agencies",
    "publication_date",
    "effective_on",
    "comments_close_on",
    "excerpts",
    "html_url",
)
_PAGE_SIZE = 1000  # The most the API allows.
_TAG = re.compile(r"</?[a-zA-Z][^>]*>")


@dataclass(frozen=True)
class RegulatoryDocument:
    """Field order matches the regulatory_document table."""

    source_id: str
    mineral_id: str
    document_number: str
    document_type: str
    title: str
    action: str | None
    abstract: str | None
    agencies: list[str]
    publication_date: date
    effective_date: date | None
    comments_close_date: date | None
    excerpt: str | None
    is_incidental: bool
    html_url: str


@dataclass(frozen=True)
class IngestResult:
    documents: int
    incidental: int
    added: int
    """Documents that are new, or whose record changed since the last run."""


def fetch(client: httpx.Client, config: FederalRegisterConfig) -> list[dict[str, Any]]:
    """Return every matching document, or raise if the API did not deliver them all."""
    documents: dict[str, dict[str, Any]] = {}
    page = 1
    while True:
        response = client.get(
            API_URL,
            params={
                "conditions[term]": f'"{config.search_term}"',
                "conditions[publication_date][gte]": config.since.isoformat(),
                "fields[]": _FIELDS,
                "order": "oldest",
                "per_page": _PAGE_SIZE,
                "page": page,
            },
        )
        # The site redirects clients it takes for bots to a page that is not the API.
        if response.status_code != 200:
            raise RuntimeError(f"Federal Register returned HTTP {response.status_code}")
        body = response.json()
        documents |= {record["document_number"]: record for record in body.get("results", [])}
        if page >= body.get("total_pages", 1):
            break
        page += 1
    if len(documents) != body["count"]:
        raise RuntimeError(
            f"Federal Register reports {body['count']} documents but returned {len(documents)}"
        )
    return list(documents.values())


def _clean(text: str | None) -> str | None:
    """Drop the highlighting tags and line breaks that the API adds."""
    return " ".join(html.unescape(_TAG.sub("", text or "")).split()) or None


def _words(text: str) -> str:
    """Lower-case words with single spaces, so punctuation cannot hide a phrase."""
    return f" {' '.join(re.findall(r'[a-z0-9]+', text.lower()))} "


def is_incidental(excerpt: str | None, config: FederalRegisterConfig) -> bool:
    """True when nothing is left of the search term once the incidental phrases are removed."""
    if not excerpt:
        return False
    text, term = _words(excerpt), _words(config.search_term)
    if term not in text:
        return False
    for phrase in config.incidental_phrases:
        text = text.replace(_words(phrase), " | ")
    return term not in text


def _date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def parse_document(
    record: Mapping[str, Any], *, mineral: MineralConfig, source_id: str
) -> RegulatoryDocument:
    if missing := set(_FIELDS) - record.keys():
        raise ValueError(f"Federal Register record is missing fields: {sorted(missing)}")
    excerpt = _clean(record["excerpts"])
    return RegulatoryDocument(
        source_id=source_id,
        mineral_id=mineral.id,
        document_number=record["document_number"],
        document_type=record["type"],
        title=record["title"],
        action=record["action"],
        abstract=record["abstract"],
        # An agency that the site does not recognize has only the name as printed.
        agencies=[agency.get("name") or agency["raw_name"] for agency in record["agencies"]],
        publication_date=date.fromisoformat(record["publication_date"]),
        effective_date=_date(record["effective_on"]),
        comments_close_date=_date(record["comments_close_on"]),
        excerpt=excerpt,
        is_incidental=is_incidental(excerpt, mineral.federal_register),
        html_url=record["html_url"],
    )


def ingest(
    con: duckdb.DuckDBPyConnection,
    *,
    mineral: MineralConfig,
    records: Iterable[Mapping[str, Any]],
    data_dir: Path,
) -> IngestResult:
    """Store each record as a source and replace that source's row."""
    raw_dir = Path("raw", "federal_register")
    (data_dir / raw_dir).mkdir(parents=True, exist_ok=True)
    known = {row[0] for row in con.execute("SELECT source_id FROM source_document").fetchall()}
    retrieved_at = datetime.now(UTC)

    documents: list[RegulatoryDocument] = []
    sources: list[db.SourceDocument] = []
    for record in records:
        content = (json.dumps(record, indent=1, sort_keys=True) + "\n").encode()
        sha256 = hashlib.sha256(content).hexdigest()
        number = record["document_number"]
        document = parse_document(
            record, mineral=mineral, source_id=f"federal-register-{number}-{sha256[:12]}"
        )
        raw_path = raw_dir / f"{number}-{sha256[:12]}.json"
        (data_dir / raw_path).write_bytes(content)
        documents.append(document)
        sources.append(
            db.SourceDocument(
                source_id=document.source_id,
                source_type="federal_register",
                publisher="Office of the Federal Register",
                title=document.title,
                url=document.html_url,
                published_on=document.publication_date,
                retrieved_at=retrieved_at,
                sha256=sha256,
                raw_path=raw_path.as_posix(),
            )
        )
    if not documents:
        raise ValueError(f"no Federal Register documents for {mineral.name}")

    placeholders = ", ".join("?" * len(RegulatoryDocument.__dataclass_fields__))
    with db.transaction(con):
        for source in sources:
            db.record_source(con, source)
        con.executemany(
            "DELETE FROM regulatory_document WHERE source_id = ? AND mineral_id = ?",
            [(d.source_id, mineral.id) for d in documents],
        )
        con.executemany(
            f"INSERT INTO regulatory_document VALUES ({placeholders})",
            [astuple(d) for d in documents],
        )
    return IngestResult(
        documents=len(documents),
        incidental=sum(d.is_incidental for d in documents),
        added=sum(s.source_id not in known for s in sources),
    )
