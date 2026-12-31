"""Read the numbers out of a sentence, and tell whether one could be a rounding of another."""

import re
from dataclasses import dataclass
from typing import Literal

Kind = Literal["percent", "dollars", "plain"]

_SCALES = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
_NUMBER = re.compile(
    r"(?<![\w.,])(?P<dollar>(?:US)?\$)?\s?(?P<digits>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<percent>\s?(?:%|percent\b))?"
    r"(?:\s?(?P<scale>thousand|million|billion|trillion)\b)?"
    r"(?P<tons>\s(?:metric tons?|tonnes?|tons?|t)\b)?"
    r"(?P<dollars>\s(?:US )?dollars\b)?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Number:
    text: str
    value: float
    kind: Kind
    step: float
    """The smallest change the writer could have shown: 0.1 for 2.5, 1,000 for 24,000."""


def numbers(text: str) -> list[Number]:
    """Every number in the text. Tonnes are converted to kilograms, the unit the store uses."""
    found = []
    for match in _NUMBER.finditer(text):
        digits = match["digits"].replace(",", "")
        kind: Kind = "plain"
        if match["percent"]:
            kind = "percent"
        elif match["dollar"] or match["dollars"]:
            kind = "dollars"
        scale = _SCALES[match["scale"].lower()] if match["scale"] else 1.0
        if match["tons"]:
            scale *= 1000
        found.append(
            Number(
                text=match[0].strip(),
                value=float(digits) * scale,
                kind=kind,
                step=_step(digits, is_exact=kind == "percent" or _is_year(match)) * scale,
            )
        )
    return found


def _is_year(match: re.Match[str]) -> bool:
    bare = not any(match[g] for g in ("dollar", "percent", "scale", "tons", "dollars"))
    return bare and re.fullmatch(r"(19|20)\d\d", match["digits"]) is not None


def _step(digits: str, *, is_exact: bool) -> float:
    if "." in digits:
        return float(10 ** -len(digits.partition(".")[2]))
    if is_exact:
        return 1.0
    # Trailing zeros count as rounding, but at least two digits are taken at their word.
    zeros = len(digits) - len(digits.rstrip("0"))
    return float(10 ** max(0, min(zeros, len(digits) - 2)))


def supports(evidence: Number, claim: Number) -> bool:
    """Whether the claim's number is the evidence's number, or a rounding of it."""
    if evidence.kind != claim.kind:
        return False
    return abs(evidence.value - claim.value) <= claim.step / 2 + 1e-9 * abs(claim.value)


def matches(value: float, number: Number) -> bool:
    """Whether a bare value is the one printed, before or after its scale word is applied."""
    printed = numbers(re.sub(r"[^\d.,]", "", number.text).rstrip(".,"))
    candidates = [number.value, *(n.value for n in printed)]
    return any(abs(value - c) <= 1e-9 * max(1.0, abs(c)) for c in candidates)
