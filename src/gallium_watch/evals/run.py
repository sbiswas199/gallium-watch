"""Ask the agent every question and grade the answers. This costs money."""

from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Literal

import anthropic
from pydantic import BaseModel

from gallium_watch.agent import analyst
from gallium_watch.agent.analyst import Answer, Complete
from gallium_watch.agent.tools import Context
from gallium_watch.evals import judge
from gallium_watch.evals.cases import Case
from gallium_watch.evals.spend import Budget, Meter, WrongModelError


class Check(BaseModel):
    text: str
    ok: bool
    reason: str
    evidence: list[str] = []
    """What a claim cited, kept only when it does not hold."""


class Result(BaseModel):
    case_id: str
    kind: str
    held_out: bool
    question: str
    status: Literal["graded", "no_answer", "error", "skipped"]
    """no_answer is the agent's failure and counts as wrong. error is the plumbing's and does not
    count. skipped means the spending limit was reached first."""
    passed: bool = False
    points: list[Check] = []
    must_not: list[Check] = []
    """ok means the answer did not say it."""
    citations: list[Check] = []
    claims: list[str] = []
    dropped: int = 0
    gaps: list[str] = []
    lookups: list[str] = []
    agent_dollars: float = 0
    judge_dollars: float = 0
    problem: str = ""


class Run(BaseModel):
    model: str
    judge_model: str
    asked_on: date
    ran_at: str
    commit: str = ""
    results: list[Result]


def run(
    cases: Sequence[Case],
    new_context: Callable[[], Context],
    complete: Complete,
    *,
    model: str,
    judge_model: str,
    asked_on: date,
    budget: Budget,
    workers: int,
    done: Callable[[Result], None] = lambda _: None,
) -> list[Result]:
    """Results in the order of the cases. Contexts are made here, one for each question."""
    # Made up front in this thread, because a database connection cannot be copied by many at once.
    contexts = [new_context() for _ in cases]

    def one(case: Case, context: Context) -> Result:
        result = _one(case, context, complete, model, judge_model, asked_on, budget)
        done(result)
        return result

    with ThreadPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(one, cases, contexts))


def _one(
    case: Case,
    context: Context,
    complete: Complete,
    model: str,
    judge_model: str,
    asked_on: date,
    budget: Budget,
) -> Result:
    result = Result(
        case_id=case.id,
        kind=case.kind,
        held_out=case.held_out,
        question=case.question,
        status="skipped",
    )
    if budget.is_spent:
        result.problem = f"the limit of ${budget.limit:.2f} was reached"
        return result
    ask, grade = Meter(complete, budget), Meter(complete, budget)
    try:
        answer = analyst.ask(ask, context, case.question, today=asked_on, model=model)
        _grade(result, case, answer, grade, judge_model)
        result.status = "graded"
    except analyst.AgentError as error:
        result.status, result.problem = "no_answer", str(error)
    except (anthropic.APIError, judge.JudgeError, WrongModelError) as error:
        result.status, result.problem = "error", f"{type(error).__name__}: {error}"
    result.agent_dollars, result.judge_dollars = ask.cost, grade.cost
    return result


def _grade(
    result: Result, case: Case, answer: Answer, complete: Complete, judge_model: str
) -> None:
    claims = [claim.text for claim in answer.claims]
    evidence = {item.id: item for item in answer.evidence}
    cited = [
        judge.CitedClaim(
            claim.text,
            claim.kind,
            tuple(
                f"{evidence[i].text} (Confidence: {evidence[i].confidence}. "
                f"Source: {'; '.join(s.title for s in evidence[i].sources)})"
                + (f" Caution: {evidence[i].caution}" if evidence[i].caution else "")
                for i in dict.fromkeys(claim.evidence_ids)
            ),
        )
        for claim in answer.claims
    ]
    result.dropped = len(answer.dropped)
    result.gaps = list(answer.gaps)
    result.lookups = [name for name, _ in answer.tool_calls if name != "submit_answer"]

    result.claims = claims

    statements = [*(point.text for point in case.points), *case.must_not]
    verdicts = judge.grade_answer(
        complete, case.question, claims, answer.gaps, statements, model=judge_model
    )
    said, wrongly = verdicts[: len(case.points)], verdicts[len(case.points) :]
    printed = "\n".join(claims)
    for point, verdict in zip(case.points, said, strict=True):
        has_figure = point.has_figure(printed)
        reason = verdict.reason if has_figure else f"No claim prints {' or '.join(point.any_of)}."
        result.points.append(Check(text=point.text, ok=verdict.holds and has_figure, reason=reason))
    for text, verdict in zip(case.must_not, wrongly, strict=True):
        result.must_not.append(Check(text=text, ok=not verdict.holds, reason=verdict.reason))
    result.passed = all(check.ok for check in [*result.points, *result.must_not])

    for item, verdict in zip(
        cited, judge.grade_citations(complete, cited, model=judge_model), strict=True
    ):
        shown = [] if verdict.holds else list(item.evidence)
        result.citations.append(
            Check(text=item.text, ok=verdict.holds, reason=verdict.reason, evidence=shown)
        )
