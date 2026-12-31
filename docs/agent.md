# The analyst agent

It answers a question from the stored data and links every claim to a source.

## How a question is answered

1. The model picks lookups. Each result is a numbered piece of evidence with its stored source.
2. The model submits an answer: a list of claims, each naming the evidence it rests on, and a list of
   what the data cannot say.
3. Code checks every claim. Failed claims go back to the model with the reason.
4. After three tries, claims that still fail are dropped. The answer says how many.

| Lookup | What it reads |
| --- | --- |
| `supply_shares` | Who supplies each measured step, and how concentrated it is |
| `remove_country` | The direct loss if a country stops, and the worst case |
| `us_imports` | US customs figures by year, month or country |
| `usgs_statistics` | US use, stocks and prices, and world production and capacity |
| `companies` | Companies, plants, and who supplies whom |
| `background_notes` | Export bans, uses, and published impact estimates |
| `search_regulations` | US government rules and notices |
| `recent_events` | Supply events found in the news and the Federal Register |
| `calculate` | Sums, ratios and percentages of figures already in the evidence |

## What the check does

A claim stands only if:

- it cites one to six pieces of evidence that a lookup returned for this question
- every number in it is in that evidence, in the same unit, or is a fair rounding of it
- every name and month in it is in that evidence or in the title of its source

## What the check cannot do

- **It does not judge meaning.** "Imports fell to 24,071 kg" passes if the evidence says they rose to
  24,071 kg. The [test set](evals.md) has to catch this.
- **It reads digits, not words.** "Doubled" and "two thirds" are not checked.
- **It does not check the gaps list**, except that a gap with a figure in it is removed.
- **It trusts the store.** A wrong note or a wrong company entry gives a wrong answer with a citation.

Each claim shows a confidence score: the lowest score among the evidence it cites. Claims marked
*Inference* are the model's own conclusions.

News comes from the [event monitor](monitor.md), which stores headlines and not articles. The agent can
say what was reported, not whether it is true.

## Model and cost

The default is Claude Sonnet 5.6. Pass `--model` to use another. A question is limited to 16 requests
to the model. `--out path/name` also saves the answer as `.md` and a full record as `.json`, with the
evidence, the lookups and the tokens used.

## Run it on GitHub

The **Ask the agent** workflow on the Actions tab does the whole run, including the downloads. It needs
two repository secrets, `ANTHROPIC_API_KEY` and `CENSUS_API_KEY`. This repository is public, so anyone
can read the answers on the run's page. The keys stay hidden.
