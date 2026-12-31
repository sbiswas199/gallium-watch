"""Evidence: the numbered statements that tools return and claims cite."""

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

import duckdb


@dataclass(frozen=True)
class Finding:
    """One statement a tool read from the store, before it gets a number."""

    text: str
    source_ids: tuple[str, ...]
    confidence: float
    caution: str | None = None
    """How to read the statement. Shown to the model, but no claim can rest on it."""


@dataclass(frozen=True)
class Source:
    source_id: str
    publisher: str
    title: str
    url: str


@dataclass(frozen=True)
class Evidence:
    id: str
    text: str
    sources: tuple[Source, ...]
    confidence: float
    caution: str | None = None

    def render(self) -> str:
        """What the model reads."""
        note = f" Caution: {self.caution}" if self.caution else ""
        return f"[{self.id}] {self.text} (confidence {self.confidence}){note}"


class Ledger:
    """Everything the tools returned for one question. A claim can cite only what is in here."""

    def __init__(self, con: duckdb.DuckDBPyConnection) -> None:
        self._con = con
        self._items: dict[str, Evidence] = {}
        self._ids: dict[Finding, str] = {}

    def __iter__(self) -> Iterator[Evidence]:
        return iter(self._items.values())

    def get(self, evidence_id: str) -> Evidence | None:
        return self._items.get(evidence_id)

    def add(self, finding: Finding) -> Evidence:
        """Number a finding. The same finding keeps the number it already has."""
        if known := self._ids.get(finding):
            return self._items[known]
        if not finding.source_ids:
            raise ValueError(f"finding without a source: {finding.text}")
        item = Evidence(
            id=f"E{len(self._items) + 1}",
            text=finding.text,
            sources=self._sources(finding.source_ids),
            confidence=finding.confidence,
            caution=finding.caution,
        )
        self._items[item.id] = item
        self._ids[finding] = item.id
        return item

    def _sources(self, source_ids: Sequence[str]) -> tuple[Source, ...]:
        rows = {
            row[0]: Source(*row)
            for row in self._con.execute(
                "SELECT source_id, publisher, title, url FROM source_document "
                "WHERE list_contains(?, source_id)",
                [list(source_ids)],
            ).fetchall()
        }
        if missing := set(source_ids) - rows.keys():
            raise ValueError(f"sources that are not stored: {sorted(missing)}")
        return tuple(rows[source_id] for source_id in dict.fromkeys(source_ids))
