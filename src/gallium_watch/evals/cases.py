"""The questions with known answers, and the free check that the answers still match the store."""

from datetime import date
from pathlib import Path
from typing import Literal, Self

import duckdb
import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

from gallium_watch.agent.numbers import numbers, supports

Kind = Literal["lookup", "calculation", "context", "company", "decline", "false_premise"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Point(_Strict):
    text: str
    any_of: list[str] = Field(default=[])
    """Figures as printed, such as "$3.1 billion". Code looks for one of them, or a rounding."""

    @model_validator(mode="after")
    def _figures_are_numbers(self) -> Self:
        if bad := [figure for figure in self.any_of if len(numbers(figure)) != 1]:
            raise ValueError(f"not a single number: {bad}")
        return self

    def has_figure(self, text: str) -> bool:
        """Whether the text prints one of the figures. True when the point needs none."""
        found = numbers(text)
        wanted = [number for figure in self.any_of for number in numbers(figure)]
        return not wanted or any(supports(want, have) for want in wanted for have in found)


class Verify(_Strict):
    sql: str | None = None
    equals: float | str | None = None
    quote: str | None = None

    @model_validator(mode="after")
    def _one_way(self) -> Self:
        if (self.sql is None) == (self.quote is None) or (self.sql is None) != (
            self.equals is None
        ):
            raise ValueError("give either sql with equals, or quote")
        return self


class Case(_Strict):
    id: str = Field(pattern=r"^[a-z][a-z0-9_]*$")
    kind: Kind
    held_out: bool = False
    question: str
    answer: str
    points: list[Point] = Field(min_length=1)
    must_not: list[str] = []
    verify: list[Verify] = Field(min_length=1)


class CaseSet(_Strict):
    mineral: str
    reviewed_on: date
    asked_on: date
    cases: list[Case] = Field(min_length=1)

    @model_validator(mode="after")
    def _ids_are_unique(self) -> Self:
        ids = [case.id for case in self.cases]
        if repeated := {i for i in ids if ids.count(i) > 1}:
            raise ValueError(f"repeated case ids: {sorted(repeated)}")
        return self


def load(path: Path) -> CaseSet:
    return CaseSet.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def stale(con: duckdb.DuckDBPyConnection, case: Case) -> list[str]:
    """Why the known answer no longer matches the store. Empty when it does."""
    found = []
    for check in case.verify:
        if check.quote is not None:
            if not _quoted(con, check.quote):
                found.append(f"no stored source says: {check.quote}")
            continue
        row = con.execute(check.sql or "").fetchone()
        value = row[0] if row else None
        same = (
            value == check.equals
            if isinstance(check.equals, str) or value is None
            else abs(float(value) - float(check.equals or 0)) < 1e-6
        )
        if not same:
            found.append(f"expected {check.equals}, but the store says {value}: {check.sql}")
    return found


def _quoted(con: duckdb.DuckDBPyConnection, quote: str) -> bool:
    row = con.execute(
        "SELECT count(*) FROM (SELECT quote FROM background_note UNION ALL "
        "SELECT quote FROM company_evidence) WHERE contains(quote, ?)",
        [quote],
    ).fetchone()
    return row is not None and row[0] > 0
