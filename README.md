# gallium-watch

Open-source monitor for the gallium supply chain: public data pipeline, supply chain graph, and an analyst agent that cites every claim.

**Status:** the USGS, US import and Federal Register ingests work, and the supply chain graph is built from them and a [list of 23 companies](docs/companies.md). The [analyst agent](docs/agent.md) answers questions from them, such as [what happens to US GaN supply if China halts exports](docs/china-export-halt.md). It has a [test set of 41 questions with known answers](docs/evals.md), and the first scores are not in yet.

**Main finding so far:** China makes 99% of raw gallium and Taiwan ships about two thirds of US gallium arsenide wafer imports. See the [ranked chokepoints](docs/chokepoints.md).

**Start here:** [Who produces gallium, and who buys it?](notebooks/who-produces-and-buys-gallium.ipynb) shows the
database with real rows and the first findings. GitHub displays it with the results, so there is nothing to run.

## Quick start

Needs [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run gallium-watch ingest-usgs
```

This downloads the USGS Mineral Commodity Summaries 2026 data release, checks it against the
published checksum, and loads the gallium rows into `data/watch.duckdb`. If you already have the CSV,
pass it with `--file`.

US imports come from the Census Bureau, which needs a
[free API key](https://api.census.gov/data/key_signup.html):

```sh
export CENSUS_API_KEY=your-key
uv run gallium-watch ingest-trade
```

US government rules and notices that name gallium come from the Federal Register, with no key:

```sh
uv run gallium-watch ingest-federal-register
```

The [company list](docs/companies.md) is written by hand and needs no download:

```sh
uv run gallium-watch ingest-companies
```

So are the [background facts](config/notes/gallium.yaml), such as the dates of China's export bans:

```sh
uv run gallium-watch ingest-notes
```

Then build the graph. This writes an interactive page, `docs/graph.html`, and the tables in
[docs/chokepoints.md](docs/chokepoints.md):

```sh
uv run gallium-watch build-graph
```

## Ask the agent

This needs a paid [Claude API key](https://platform.claude.com/settings/keys):

```sh
export ANTHROPIC_API_KEY=your-key
uv run gallium-watch ask "What happens to US GaN supply if China halts gallium exports?"
```

Every claim in the answer links to its source. [How it works, and what it cannot check](docs/agent.md).

## Test the agent

The known answers can be checked against the database for free. Scoring the agent costs about $5:

```sh
uv run gallium-watch check-evals
uv run gallium-watch eval --max-cost 7
```

[How the scoring works, and its limits](docs/evals.md).

## Monitor

Every day a GitHub workflow looks for new supply events in the news and the Federal Register, and every
Monday it writes a [disruption brief](briefs/). To load the events it has found:

```sh
uv run gallium-watch ingest-events
```

[How it works, and what it misses](docs/monitor.md).

## Notebook

After the three ingests above, this rebuilds the notebook with your data:

```sh
uv run --group notebook jupyter nbconvert --to notebook --execute --inplace notebooks/*.ipynb
```

Its last cell fails if newer data no longer matches the numbers in the text.

## Layout

| Path | Contents |
| --- | --- |
| `config/minerals/` | One YAML file per mineral: data source ids, trade codes and search terms |
| `config/notes/` | Background facts, one source each: export bans, uses, published impact estimates |
| `config/companies/` | One hand-picked company list per mineral, with a source for every claim |
| `config/evals/` | The test questions with known answers, and the pairs that test the judge |
| `src/gallium_watch/ingest/` | One module per data source |
| `src/gallium_watch/graph/` | Builds the graph, measures chokepoints and writes the page |
| `src/gallium_watch/agent/` | The lookups, the citation check and the question loop |
| `src/gallium_watch/evals/` | The scoring of the agent, and the spending limit |
| `src/gallium_watch/monitor/` | Finds and sorts supply events, and writes the brief |
| `events/`, `briefs/` | The event log and the weekly briefs, both written by the monitor |
| `src/gallium_watch/sql/` | Database migrations and the country list |
| `notebooks/` | Analysis, saved with its results |
| `docs/companies.md` | The companies in plain words, how they were chosen, and the gaps |
| `docs/chokepoints.md`, `docs/graph.html` | Ranked chokepoints, and the interactive graph |
| `docs/agent.md` | How the agent answers, and the limits of its citation check |
| `docs/evals.md`, `docs/eval-questions.md` | How the agent is scored, and every test question |
| `docs/monitor.md` | How events are found and sorted, and what is missed |
| `docs/schema.md` | Tables, rules and known traps in the data |
| `data/` | Raw downloads and the database (not committed) |

## Development

```sh
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

## Data

USGS data is in the public domain: U.S. Geological Survey, Mineral Commodity Summaries 2026 Data
Release, https://doi.org/10.5066/P1WKQ63T.

US import data comes from the Census Bureau Data API. This product uses the Census Bureau Data API but
is not endorsed or certified by the Census Bureau.

Rules and notices come from the [Federal Register API](https://www.federalregister.gov/developers/documentation/api/v1).
Federal Register documents are in the public domain.

Headlines and links come from the [GDELT Project](https://www.gdeltproject.org/).
