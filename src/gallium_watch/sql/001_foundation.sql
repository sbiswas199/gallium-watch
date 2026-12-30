-- Week 1 tables: provenance, reference data, and the three public sources.
-- docs/schema.md explains the design. Column comments are stored in the database.

CREATE TABLE source_document (
    source_id    VARCHAR PRIMARY KEY,
    source_type  VARCHAR NOT NULL,
    publisher    VARCHAR NOT NULL,
    title        VARCHAR NOT NULL,
    url          VARCHAR NOT NULL,
    published_on DATE,
    retrieved_at TIMESTAMPTZ NOT NULL,
    sha256       VARCHAR NOT NULL,
    raw_path     VARCHAR NOT NULL
);
COMMENT ON TABLE source_document IS 'One row per distinct file or response fetched. Every fact points here.';
COMMENT ON COLUMN source_document.url IS 'Page a reader can open to check the claim.';
COMMENT ON COLUMN source_document.sha256 IS 'Hash of the raw bytes. A changed upstream file becomes a new source.';
COMMENT ON COLUMN source_document.raw_path IS 'Local copy of the raw bytes, relative to the data directory.';

CREATE TABLE country (
    iso3 VARCHAR PRIMARY KEY CHECK (length(iso3) = 3),
    name VARCHAR NOT NULL
);

CREATE TABLE country_alias (
    alias VARCHAR PRIMARY KEY,
    iso3  VARCHAR NOT NULL REFERENCES country (iso3)
);
COMMENT ON TABLE country_alias IS 'Lower-case spellings used by the sources, mapped to ISO 3166-1 alpha-3.';

CREATE TABLE usgs_observation (
    source_id        VARCHAR NOT NULL REFERENCES source_document (source_id),
    source_row       INTEGER NOT NULL,
    mineral_id       VARCHAR NOT NULL,
    edition          INTEGER NOT NULL,
    chapter          VARCHAR NOT NULL,
    section          VARCHAR,
    commodity        VARCHAR,
    area_raw         VARCHAR,
    area_type        VARCHAR NOT NULL CHECK (area_type IN ('country', 'world', 'other', 'unknown')),
    iso3             VARCHAR REFERENCES country (iso3),
    statistic        VARCHAR NOT NULL,
    statistic_detail VARCHAR,
    unit             VARCHAR,
    period_raw       VARCHAR NOT NULL,
    year_start       INTEGER,
    year_end         INTEGER,
    value_raw        VARCHAR,
    value            DOUBLE,
    value_status     VARCHAR NOT NULL CHECK (value_status IN (
        'reported', 'bound', 'zero', 'not_available', 'withheld',
        'small', 'net_exporter', 'not_calculable', 'missing', 'unparsed'
    )),
    is_estimated     BOOLEAN NOT NULL,
    notes            VARCHAR,
    other_notes      VARCHAR
);
COMMENT ON TABLE usgs_observation IS 'USGS Mineral Commodity Summaries, one row per published cell. Editions are kept side by side.';
COMMENT ON COLUMN usgs_observation.source_row IS 'Record number in the raw CSV, counting the header as 1. (source_id, source_row) is the citation key.';
COMMENT ON COLUMN usgs_observation.edition IS 'Edition year. USGS revises past years, so the same year can differ between editions.';
COMMENT ON COLUMN usgs_observation.value IS 'NULL unless value_status is reported, bound or zero. Never treat NULL as zero.';
COMMENT ON COLUMN usgs_observation.is_estimated IS 'True when the USGS note for the cell begins with "Estimated".';
COMMENT ON COLUMN usgs_observation.value_status IS 'What the printed cell means. bound is a limit such as >50 or <1; see value_raw.';

CREATE TABLE trade_flow (
    source_id     VARCHAR NOT NULL REFERENCES source_document (source_id),
    source_row    INTEGER NOT NULL,
    mineral_id    VARCHAR NOT NULL,
    reporter_iso3 VARCHAR NOT NULL REFERENCES country (iso3),
    partner_iso3  VARCHAR REFERENCES country (iso3),
    partner_raw   VARCHAR NOT NULL,
    flow          VARCHAR NOT NULL CHECK (flow IN ('import', 'export', 're-export')),
    code_system   VARCHAR NOT NULL,
    commodity_code VARCHAR NOT NULL,
    is_exact      BOOLEAN NOT NULL,
    period_start  DATE NOT NULL,
    period_months INTEGER NOT NULL CHECK (period_months IN (1, 12)),
    quantity_kg   DOUBLE,
    value_usd     DOUBLE
);
COMMENT ON TABLE trade_flow IS 'Customs trade between a reporter and a partner country.';
COMMENT ON COLUMN trade_flow.is_exact IS 'False when the code covers other materials too, as HS 811292 does.';

CREATE TABLE regulatory_document (
    source_id        VARCHAR NOT NULL REFERENCES source_document (source_id),
    mineral_id       VARCHAR NOT NULL,
    document_number  VARCHAR NOT NULL,
    document_type    VARCHAR NOT NULL,
    title            VARCHAR NOT NULL,
    abstract         VARCHAR,
    agencies         VARCHAR[] NOT NULL,
    publication_date DATE NOT NULL,
    effective_date   DATE,
    html_url         VARCHAR NOT NULL
);
COMMENT ON TABLE regulatory_document IS 'Federal Register documents that mention the mineral.';
