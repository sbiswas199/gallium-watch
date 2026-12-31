# How the agent is tested

The agent answers [41 questions with known answers](eval-questions.md). The scores will be published
here after the first full run.

## The questions

| Kind | What it tests |
| --- | --- |
| Look up a fact | Finds one figure or date |
| Combine figures | Shares, changes and totals |
| Give the missing context | The obvious number is true but misleads on its own |
| Companies | Who makes what, and how sure we are |
| Admit the data cannot say | The store has no answer, so any answer is made up |
| Correct a wrong question | The question assumes something false |

Every known answer comes from the store by a route the agent does not use: a direct database query, or
a word-for-word quote from a stored source. `gallium-watch check-evals` repeats those checks for free.
It fails when new data changes an answer. A paid run does the same check first.

Eleven questions are **held out**. Fixes are made by reading the failures on the others, so the
held-out score shows whether a fix works in general or only on the questions it was written for.

## The scores

**Accuracy.** Each question lists the points a correct answer has to make, and sometimes things it
must not say. A question passes only if all of them hold. There is no partial credit.

**Citation correctness.** The share of claims that their cited evidence really supports. The
[check in code](agent.md#what-the-check-does) already makes sure that the numbers and names are in the
evidence. This score catches what that misses, such as "fell" for "rose".

A second model, Claude Haiku 5.5, does the judging. It is not one of the models being compared, so none
grades itself. Two things keep it honest:

- Where a point needs a figure, code also looks for that figure. The judge cannot wave it through.
- Before each run, the judge is tested on
  [24 pairs with verdicts set by hand](../config/evals/gallium-judge.yaml). The run stops if it agrees
  with fewer than 90% of them.

## Limits

- **The set is small.** With 41 questions the true score can be more than 10 points away from the
  measured one. Each result shows its likely range.
- **Each question is asked once.** The same model can answer differently the next time.
- **The answers come from the same store.** The test shows whether the agent reads the store
  correctly, not whether the store is right.
- **The questions were drafted by Claude** and are for a person to review. They were not collected
  from real users.
- **The agent is told a fixed date**, the one in the test set, so that answers about "now" keep their
  known answer.

## Run it

In GitHub: Actions tab, **Test the agent**. Pick a model and a spending limit. Or on a computer, after
the ingests in the [README](../README.md):

```sh
uv run gallium-watch check-evals                     # free
uv run gallium-watch eval --max-cost 7               # about $5 for all questions on Sonnet
uv run gallium-watch eval --max-cost 1 --only ban_status us_only_ban
```

The limit stops new questions. Those already being answered still finish, so a run can end slightly
above it. A question that fails because of a network or service error is listed, but not scored as wrong.
