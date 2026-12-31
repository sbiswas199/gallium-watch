# The event monitor

It looks for news that could change US gallium supply, once a day, and writes a brief every Monday.

## How it works

1. **Collect.** It searches [GDELT](https://www.gdeltproject.org/), a free index of world news, for
   English articles that mention gallium anywhere in the text, and the Federal Register for new US
   government documents that do. Anything already in the log is skipped.
2. **Sort.** A model decides which reports are supply events, which ones describe the same event, what
   kind each is, whether it could tighten or ease US supply, and which parts of the
   [graph](chokepoints.md) it touches. It writes no text, so headlines are always quoted word for word.
   Code checks that every report was placed once and that everything touched is really in the graph.
3. **Log.** Every report goes into `events/gallium.jsonl`, relevant or not. Reports of one event share
   its id.
4. **Brief.** On Mondays, `briefs/` gets a new page. Code lists the week's events and each country's
   share of supply. The [agent](agent.md) then writes what they could mean, with a citation for every
   claim. A week without events costs nothing, because no model is called.

| Kind | Meaning |
| --- | --- |
| `export_control` | A government limits or frees exports, or threatens to |
| `policy` | Any other government act: tariffs, stockpiles, subsidies, investment rules |
| `plant_outage` | A plant shuts, cuts output or is delayed |
| `new_capacity` | A plant is announced, funded, built, expanded or restarted |
| `market` | Shipments, prices, contracts, mergers |

## What it cannot do

- **It reads headlines, not articles.** GDELT gives no article text. A vague headline is dropped, even
  if the article matters. That is why news scores only 0.5 in confidence.
- **It sees only what GDELT finds.** GDELT misses many articles, and this search is English only.
  Chinese-language announcements appear once English media report them.
- **The labels are a model's judgment.** Their accuracy is not measured yet, and the
  [test set](evals.md) covers only the agent.
- **An event joins another only within 45 days.** After that, news about it starts a new event.

## Fix a wrong label

Edit the line in `events/gallium.jsonl`. To drop an event that is not one, set `event` and `label` to
`null` on all of its lines. The monitor never changes old lines.

## Run it

The **Monitor** workflow runs by itself, and by hand from the Actions tab. If GDELT refuses a run, the
workflow fails, GitHub sends an email, and the next run picks up what was missed. A brief that could
not be written on Monday is written after the next run that works.

```sh
uv run gallium-watch ingest-companies
uv run gallium-watch monitor        # needs ANTHROPIC_API_KEY
uv run gallium-watch ingest-events  # only loads the log, needs no key
uv run gallium-watch brief          # needs ANTHROPIC_API_KEY and the graph
```
