"""Test the judge on pairs with verdicts set by hand, before trusting its scores."""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict

from gallium_watch.agent.analyst import Complete
from gallium_watch.evals import judge


class _Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    holds: bool
    kind: Literal["fact", "inference"]
    claim: str
    evidence: str


class _Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    holds: bool
    says: str
    claims: list[str]
    gaps: list[str] = []


class JudgeSet(BaseModel):
    model_config = ConfigDict(extra="forbid")
    citations: list[_Citation]
    answers: list[_Answer]


@dataclass(frozen=True)
class Agreement:
    total: int
    wrong: tuple[str, ...]

    @property
    def rate(self) -> float:
        return 1 - len(self.wrong) / self.total


def load(path: Path) -> JudgeSet:
    return JudgeSet.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def check(complete: Complete, pairs: JudgeSet, *, model: str = judge.MODEL) -> Agreement:
    claims = [judge.CitedClaim(p.claim, p.kind, (p.evidence,)) for p in pairs.citations]
    found = [
        (pair.claim, pair.holds, verdict)
        for pair, verdict in zip(
            pairs.citations, judge.grade_citations(complete, claims, model=model), strict=True
        )
    ]
    for pair in pairs.answers:
        (verdict,) = judge.grade_answer(
            complete, "What does the data say?", pair.claims, pair.gaps, [pair.says], model=model
        )
        found.append((pair.says, pair.holds, verdict))
    wrong = tuple(
        f"{text} Expected {expected}, got {verdict.holds}: {verdict.reason}"
        for text, expected, verdict in found
        if verdict.holds != expected
    )
    return Agreement(len(found), wrong)
