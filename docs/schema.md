# Database schema

The store is one DuckDB file, `data/watch.duckdb`. The table definitions are the numbered files in
`src/gallium_watch/sql/`, applied in order when the database is opened. To change the schema, add a
new numbered file. Column comments are stored in the database: `SELECT * FROM duckdb_columns()`.

## Tables

| Table | One row is | Filled by |
| --- | --- | --- |
| `source_document` | one distinct file or API response, with its hash and a local copy | every ingest |
| `country`, `country_alias` | a country, and a spelling that a source uses for it | `sql/countries.csv` |
| `usgs_observation` | one published USGS table cell | `ingest-usgs` |
| `trade_flow` | customs trade for one code, partner and month | `ingest-trade` |
| `trade_flow_current` | view: `trade_flow` with only the newest download | |
| `regulatory_document` | one US government rule or notice that names the mineral | `ingest-federal-register` |
| `regulatory_document_current` | view: `regulatory_document` with only the newest version of each | |
| `company`, `company_link` | a hand-picked company, and a link between two of them | `ingest-companies` |
| `facility` | a plant that a cited source names | `ingest-companies` |
| `supply_step` | one product being made into the next | `ingest-companies` |
| `country_fact` | a country-level fact from a document, such as who refines gallium | `ingest-companies` |
| `company_evidence` | one quote behind any of the five above, with its source | `ingest-companies` |
| `background_note` | a hand-picked fact that no table holds, such as an export ban, with its quote | `ingest-notes` |
| `supply_event`, `event_report` | a supply event, and one headline or document that reports it | `ingest-events`, `monitor` |
| `graph_node`, `graph_edge` | the supply chain graph: a thing, and a link between two things | `build-graph` |
| `graph_edge_source` | one source behind an edge, with its quote | `build-graph` |

## The graph

Nodes are countries, companies, facilities and products. An id is the type and the key in the source
table, such as `country:CHN`. `graph.build.load` reads the tables into NetworkX.

| Edge | From, to | Share means |
| --- | --- | --- |
| `produces` | country, raw gallium | share of world production |
| `exports_to` | country, country | share of the receiving country's imports |
| `refines` | country, refined gallium | |
| `supplies` | company or country, company | |
| `makes` | company or facility, product | |
| `operates_in`, `operates`, `located_in` | company to country, company to facility, facility to country | |
| `owns`, `licenses`, `develops_with` | company, company | stake, for `owns` |
| `made_into` | product, product | |

Every edge has a source URL and a confidence score. Customs figures score 0.9. Production figures
that USGS marks as estimates score 0.7. A missing edge means no source was found, not that no link
exists. [chokepoints.md](chokepoints.md) explains the metrics.

## Rules

**Every fact has a source.** Fact tables have a required `source_id`. For table data, `source_id`
plus `source_row` names the exact record in the saved raw file.

**A changed file is a new source.** `source_id` contains the content hash. Loading the same file
again changes nothing. If USGS replaces a file, both versions stay, so filter on one `source_id`.

**Editions stay side by side.** USGS revises past years in later editions, so a query on
`usgs_observation` must pick one `edition`.

**A code is not a number.** `value_status` says what the printed cell means:

| Status | Printed as | `value` |
| --- | --- | --- |
| `reported` | `839,000` | the number |
| `bound` | `>50`, `<1` | the limit, so read `value_raw` before using it |
| `zero` | `—` | 0 |
| `not_available`, `withheld`, `not_calculable` | `NA`, `W`, `XX` | null |
| `small`, `net_exporter` | `s`, `E` | null |
| `missing`, `unparsed` | blank, or any other text | null |

**Trade revisions stay side by side too.** Census revises past months, and each code and year is
its own source. Query `trade_flow_current`, or revised months are counted twice.
The saved response has its records sorted, because Census returns them in varying order.

**A missing quantity is null, not zero.** Census flags quantities it does not have. `quantity_kg`
is also null when a code is measured in another unit, so check `quantity_unit`.

**Country rows must add up.** The trade ingest stops if the countries in a month do not sum to the
total that Census publishes for that month.

**Passing mentions are marked, not deleted.** `regulatory_document.is_incidental` is true when
every mention in the excerpt is one of the `incidental_phrases` in the mineral's config file.
Most analysis should filter on `NOT is_incidental`.

**The company list is edited by hand, then loaded.** `config/companies/gallium.yaml` is the
original, and `ingest-companies` replaces the tables with it. The stored source holds the quotes,
not the whole page. See [companies.md](companies.md).

**The event log is kept in git, not in the database.** `events/gallium.jsonl` is the original, and
`ingest-events` replaces the tables with it. See [monitor.md](monitor.md).

## Traps in the gallium data

- **Undoped wafer weights are unreliable.** From September 2025, code 2853909010 shows large
  Chinese shipments at about $0.20 to $0.35 per kilogram, far too cheap to be wafers. They are
  probably another product filed under the wrong code. Check price per kilogram before using it.
- **Some metal is unusually cheap.** Singapore's 2026 gallium averages about $90 per kilogram,
  against about $1,100 overall, so it may be scrap or low-grade material.
- **Trade shows where goods came from, not who made the metal.** Census records the country of
  origin, so gallium refined in Canada from imported scrap counts as Canadian.
- **Imports are "for consumption"**, the basis USGS uses. They leave out goods held in bonded
  warehouses. Comtrade reports general imports, so the two do not match exactly.
- **Do not add wafers to metal.** Gallium arsenide wafer weights are gross weight, and much of that
  is arsenic.
- **The 2025 world total is rounded.** It prints as 900,000 kg, the same as China alone, although
  Japan and Russia add 9,000 kg. Compute shares from the sum of the countries, not the total.
- **US production appears twice**, in the salient statistics section and in the world section.
  Filter on `section` before adding up countries.
- **Production is low-purity primary gallium.** High-purity refining is a separate stage that this
  table does not cover.
- **HS 811292 is a basket.** The international 6-digit trade code mixes gallium with germanium,
  indium and other metals. `trade_flow.is_exact` marks which rows are gallium only.

- **Most Federal Register matches are noise.** Of the 166 documents from 2018 to 2026-12-30, 99 name
  gallium only in passing. Most are solar panel tariff notices that mention copper indium gallium
  selenide panels just to exclude them.
- **An excerpt is not the document.** The Federal Register picks the passages, so gallium may be
  named elsewhere too. Its full-text pages refuse scripts, so only the excerpt is stored.
- **The search finds only documents that say "gallium".** The April 2025 notice that opened the
  national security investigation of critical mineral imports (2025-07273) is not in the results.

## Check against USGS

USGS builds its import figures from the same Census data, so the two should agree. As downloaded on
2026-12-30, gallium metal in kilograms:

| Year | Census | USGS 2026 edition | Census $/kg | USGS $/kg |
| --- | --- | --- | --- | --- |
| 2021 | 8,885 | 8,890 | 277 | 277 |
| 2022 | 11,350 | 11,400 | 432 | 432 |
| 2023 | 11,438 | 11,400 | 365 | 365 |
| 2024 | 10,994 | 11,000 | 439 | 439 |
| 2025 | 24,071 | 25,000 (estimate) | 688 | 580 (estimate) |

Doped and undoped wafers together match USGS within 0.5% for 2021 to 2024.

## Example: who produces gallium

```sql
SELECT area_raw, value AS kg, round(100 * value / sum(value) OVER (), 1) AS share_pct,
       is_estimated, source_id, source_row
FROM usgs_observation
WHERE mineral_id = 'gallium' AND edition = 2026 AND year_start = 2025
  AND section LIKE 'World%' AND statistic = 'Production'
  AND area_type = 'country' AND value > 0
ORDER BY kg DESC;
```

## Example: recent US government actions on gallium

```sql
SELECT publication_date, document_type, title, excerpt, html_url
FROM regulatory_document_current
WHERE mineral_id = 'gallium' AND NOT is_incidental
ORDER BY publication_date DESC
LIMIT 20;
```

## Example: who sells gallium metal to the US

```sql
SELECT partner_raw, sum(quantity_kg) AS kg, sum(value_usd) AS usd
FROM trade_flow_current
WHERE commodity_code = '8112921000' AND year(period_start) = 2024
GROUP BY partner_raw
ORDER BY kg DESC;
```
