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
| `trade_flow` | customs trade for one code, partner and period | not built yet |
| `regulatory_document` | one Federal Register document | not built yet |

Graph node and edge tables come with the graph itself.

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

## Traps in the gallium data

- **The 2025 world total is rounded.** It prints as 900,000 kg, the same as China alone, although
  Japan and Russia add 9,000 kg. Compute shares from the sum of the countries, not the total.
- **US production appears twice**, in the salient statistics section and in the world section.
  Filter on `section` before adding up countries.
- **Production is low-purity primary gallium.** High-purity refining is a separate stage that this
  table does not cover.
- **HS 811292 is a basket.** The international 6-digit trade code mixes gallium with germanium,
  indium and other metals. `trade_flow.is_exact` marks which rows are gallium only.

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
