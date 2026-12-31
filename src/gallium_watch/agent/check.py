"""Decide in code, not by asking a model, whether cited evidence can carry a claim.

It checks that the citation exists and that every number, date and name in the claim is in the
cited evidence. It cannot tell whether the sentence draws the right conclusion from them.
"""

import calendar
import re
from collections.abc import Mapping, Sequence
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from gallium_watch.agent.evidence import Evidence, Ledger
from gallium_watch.agent.numbers import numbers, supports

MAX_CITATIONS = 6
"""Enough for one sentence. Citing everything would let any number find a match."""

_MONTHS = {name.lower(): number for number, name in enumerate(calendar.month_name) if name}
_DEMONYMS = {
    "american": "us", "australian": "australia", "canadian": "canada", "chinese": "china",
    "german": "germany", "japanese": "japan", "korean": "korea", "russian": "russia",
    "taiwanese": "taiwan",
}  # fmt: skip
_ALWAYS_ALLOWED = {"us", "usa", "u.s", "united", "states", "i"}
_WORD = re.compile(r"[A-Za-z][A-Za-z0-9]*(?:[.&][A-Za-z0-9]+)*")


class Claim(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: str = Field(description="One sentence. Every number, date and name in it must be cited")
    kind: Literal["fact", "inference"] = Field(
        description="fact: the evidence says it. inference: you conclude it from the evidence"
    )
    evidence_ids: list[str] = Field(description=f"1 to {MAX_CITATIONS} ids, such as E3")


def problems(claim: Claim, ledger: Ledger, abbreviations: Mapping[str, str]) -> list[str]:
    """Why the claim cannot stand, in words the model can act on. Empty when it can."""
    if not claim.text.strip():
        return ["it is empty"]
    if not claim.evidence_ids:
        return ["it cites no evidence"]
    if len(set(claim.evidence_ids)) > MAX_CITATIONS:
        return [f"it cites more than {MAX_CITATIONS} pieces of evidence, so split it"]
    cited = {evidence_id: ledger.get(evidence_id) for evidence_id in claim.evidence_ids}
    if unknown := [evidence_id for evidence_id, item in cited.items() if item is None]:
        return [f"it cites evidence that no tool returned: {', '.join(unknown)}"]
    return unsupported(claim.text, [item for item in cited.values() if item], abbreviations)


def unsupported(
    text: str, evidence: Sequence[Evidence], abbreviations: Mapping[str, str]
) -> list[str]:
    """The numbers, months and names in the text that the evidence does not contain."""
    body = "\n".join(item.text for item in evidence)
    printed = numbers(body)
    found = [
        f"the number {number.text} is not in the cited evidence"
        for number in numbers(text)
        if not any(supports(candidate, number) for candidate in printed)
    ]
    known_months = {int(month) for month in re.findall(r"\b\d{4}-(\d\d)\b", body)}
    haystack = (
        body + "\n" + "\n".join(f"{s.publisher} {s.title}" for i in evidence for s in i.sources)
    )
    words = {_normal(word) for word in _WORD.findall(haystack)}
    lowered = haystack.lower()
    for word in _names(text):
        plain = _normal(word)
        if _MONTHS.get(plain) in known_months:
            continue
        if plain in words or abbreviations.get(word, "\0") in lowered:
            continue
        found.append(f"the name {word} is not in the cited evidence")
    return list(dict.fromkeys(found))


def _normal(word: str) -> str:
    lowered = word.lower()
    return _DEMONYMS.get(lowered, lowered)


def _names(text: str) -> list[str]:
    """Capitalized words. One that opens a sentence counts only if it is not an everyday word."""
    names = []
    for match in _WORD.finditer(text):
        word = match[0]
        if not any(c.isupper() for c in word) or _normal(word) in _ALWAYS_ALLOWED:
            continue
        opens = re.search(r"(?:^|[.!?:]\s+[\"'(]*)$", text[: match.start()]) is not None
        if opens and word == word.capitalize() and word.lower() in _OPENERS:
            continue
        names.append(word)
    return names


_OPENERS = frozenset(
    """
    a about above according after against all almost already also although an and another any as
    at because before below between both but by chip chips companies countries crystal customs
    despite direct during each even every exporters exports few fewer first for four from gallium
    had half has if import imports in instead it its last later less losing low made makers making
    many metal military more most much nearly neither no none nor not of on once one only or other
    others outside over per prices primary probably production raw refined refining removing
    shipments since so some still stocks such supply that the their then there these they this
    those though three through together total two under unless until up us using value wafer
    wafers was were what when where whether which while who with without world yet
    """.split()  # noqa: SIM905
)
"""Everyday words that may open a sentence without being in the evidence."""
"""Everyday words that may open a sentence without being in the evidence."""
