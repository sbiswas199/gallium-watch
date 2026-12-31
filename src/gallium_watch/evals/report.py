"""Turn a run into tables, and the test set into a page a person can review."""

from collections.abc import Sequence
from math import sqrt

from gallium_watch.evals.cases import CaseSet, Verify
from gallium_watch.evals.run import Result, Run

_KINDS = {
    "lookup": "Look up a fact",
    "calculation": "Combine figures",
    "context": "Give the missing context",
    "company": "Companies",
    "decline": "Admit the data cannot say",
    "false_premise": "Correct a wrong question",
}
_TABLES = {
    "usgs_observation": "US Geological Survey figures",
    "trade_flow_current": "US customs data",
    "regulatory_document_current": "Federal Register",
    "company_link": "company list",
    "company": "company list",
}


def interval(right: int, total: int) -> tuple[float, float]:
    """95% Wilson interval: how far the true rate could be from the one measured."""
    if total == 0:
        return 0.0, 1.0
    z, rate = 1.96, right / total
    middle = rate + z * z / (2 * total)
    spread = z * sqrt(rate * (1 - rate) / total + z * z / (4 * total * total))
    scale = 1 + z * z / total
    return max(0.0, (middle - spread) / scale), min(1.0, (middle + spread) / scale)


def _scored(results: Sequence[Result]) -> list[Result]:
    return [result for result in results if result.status in ("graded", "no_answer")]


def _accuracy(results: Sequence[Result]) -> str:
    scored = _scored(results)
    if not scored:
        return "none"
    right = sum(result.passed for result in scored)
    return f"{right} of {len(scored)} ({100 * right / len(scored):.0f}%)"


def summary(run: Run) -> str:
    """The scores and every failure, in Markdown."""
    scored = _scored(run.results)
    low, high = interval(sum(r.passed for r in scored), len(scored))
    citations = [check for result in scored for check in result.citations]
    supported = sum(check.ok for check in citations)
    rate = f" ({100 * supported / len(citations):.0f}%)" if citations else ""
    lines = [
        f"# Test results: {run.model}",
        "",
        "| Measure | Score |",
        "| --- | --- |",
        f"| Questions answered correctly | {_accuracy(run.results)} |",
        f"| Likely range of the true score | {100 * low:.0f}% to {100 * high:.0f}% |",
        f"| Held-out questions only | {_accuracy([r for r in run.results if r.held_out])} |",
        f"| Claims that their citations support | {supported} of {len(citations)}{rate} |",
        f"| Claims dropped by the check in code | {sum(r.dropped for r in scored)} |",
        f"| Cost of the answers | ${sum(r.agent_dollars for r in run.results):.2f} |",
        f"| Cost of the grading | ${sum(r.judge_dollars for r in run.results):.2f} |",
        "",
        "| Kind of question | Correct |",
        "| --- | --- |",
        *(
            f"| {label} | {_accuracy([r for r in run.results if r.kind == kind])} |"
            for kind, label in _KINDS.items()
        ),
        "",
        f"Run at {run.ran_at}, graded by {run.judge_model}, code version "
        f"{run.commit or 'unknown'}. "
        f"The agent was told the date is {run.asked_on}.",
    ]
    if left_out := [r for r in run.results if r.status in ("error", "skipped")]:
        lines += ["", f"## Not scored: {len(left_out)}", ""]
        lines += [f"- `{r.case_id}` ({r.status}): {r.problem}" for r in left_out]
    if failed := [r for r in scored if not r.passed]:
        lines += ["", "## Wrong answers", ""]
        for result in failed:
            mark = ", held out" if result.held_out else ""
            lines += [f"### {result.question}", "", f"`{result.case_id}`{mark}", ""]
            lines += [f"- {result.problem}"] if result.problem else []
            lines += [f"- Missing: {c.text} {c.reason}" for c in result.points if not c.ok]
            lines += [f"- Should not say: {c.text} {c.reason}" for c in result.must_not if not c.ok]
            lines.append("")
    if unsupported := [(r, c) for r in scored for c in r.citations if not c.ok]:
        lines += ["", "## Claims that their citations do not support", ""]
        lines += [f"- `{r.case_id}`: {c.text} **Judge:** {c.reason}" for r, c in unsupported]
    return "\n".join(lines).rstrip() + "\n"


def _source(check: Verify) -> str:
    if check.quote:
        return f'"{" ".join(check.quote.split())}"'
    names = [label for table, label in _TABLES.items() if f"FROM {table}" in (check.sql or "")]
    value = f"{check.equals:,.10g}" if isinstance(check.equals, float) else check.equals
    return f"{names[0] if names else 'the store'} ({value})"


def review_page(case_set: CaseSet) -> str:
    """Every question with its answer and where the answer comes from."""
    cases = case_set.cases
    held_out = sum(case.held_out for case in cases)
    lines = [
        "# The test questions",
        "",
        f"{len(cases)} questions with known answers. {held_out} are held out: nobody looks at how "
        "the agent does on them while fixing it.",
        "",
        "This page is written by `gallium-watch check-evals`. Edit "
        f"[`config/evals/{case_set.mineral}.yaml`](../config/evals/{case_set.mineral}.yaml) "
        "instead. [evals.md](evals.md) explains the scoring.",
    ]
    number = 0
    for kind, label in _KINDS.items():
        lines += ["", f"## {label}"]
        for case in (case for case in cases if case.kind == kind):
            number += 1
            lines += [
                "",
                f"### {number}. {case.question}",
                "",
                f"**Answer:** {case.answer}",
                "",
                "To pass, the agent has to say:",
                "",
                *(f"- {point.text}" for point in case.points),
                *(f"- It must not say: {text}" for text in case.must_not),
                "",
                f"Checked against: {'; '.join(dict.fromkeys(map(_source, case.verify)))}"
                + (". Held out." if case.held_out else "."),
            ]
    return "\n".join(lines) + "\n"
