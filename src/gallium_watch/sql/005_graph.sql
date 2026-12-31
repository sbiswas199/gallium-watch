-- The supply chain graph: curated plants and country facts, then the nodes and edges built from
-- every table. company_evidence is rebuilt because its claim_type check has to allow the new claims.

CREATE TABLE company_evidence_new (
    mineral_id   VARCHAR NOT NULL,
    claim_type   VARCHAR NOT NULL CHECK (claim_type IN ('company', 'link', 'facility', 'step', 'country_fact')),
    claim_id     VARCHAR NOT NULL,
    source_id    VARCHAR NOT NULL REFERENCES source_document (source_id),
    quote        VARCHAR NOT NULL,
    text_checked BOOLEAN NOT NULL
);
INSERT INTO company_evidence_new SELECT * FROM company_evidence;
DROP TABLE company_evidence;
ALTER TABLE company_evidence_new RENAME TO company_evidence;
COMMENT ON TABLE company_evidence IS 'The quotes behind every hand-written claim. claim_id is the id of the company, link, facility, step or country fact.';
COMMENT ON COLUMN company_evidence.text_checked IS 'True when the quote was matched against the downloaded document. Otherwise it was read through a web reader.';

CREATE TABLE facility (
    facility_id VARCHAR NOT NULL,
    mineral_id  VARCHAR NOT NULL,
    company_id  VARCHAR NOT NULL,
    name        VARCHAR NOT NULL,
    iso3        VARCHAR NOT NULL REFERENCES country (iso3),
    stages      VARCHAR[] NOT NULL,
    status      VARCHAR NOT NULL CHECK (status IN ('active', 'planned')),
    confidence  DOUBLE NOT NULL CHECK (confidence IN (0.5, 0.7, 0.9)),
    PRIMARY KEY (mineral_id, facility_id)
);
COMMENT ON TABLE facility IS 'Plants that a cited source names. A company without one here still has plants; no cited source names them.';

CREATE TABLE supply_step (
    step_id    VARCHAR NOT NULL,
    mineral_id VARCHAR NOT NULL,
    from_stage VARCHAR NOT NULL,
    to_stage   VARCHAR NOT NULL,
    confidence DOUBLE NOT NULL CHECK (confidence IN (0.5, 0.7, 0.9)),
    PRIMARY KEY (mineral_id, step_id)
);
COMMENT ON TABLE supply_step IS 'Which product is made into which, from raw metal to chip.';

CREATE TABLE country_fact (
    fact_id       VARCHAR NOT NULL,
    mineral_id    VARCHAR NOT NULL,
    iso3          VARCHAR NOT NULL REFERENCES country (iso3),
    fact_type     VARCHAR NOT NULL CHECK (fact_type IN ('refines', 'exports_to', 'supplies')),
    to_iso3       VARCHAR REFERENCES country (iso3),
    to_company_id VARCHAR,
    stage         VARCHAR NOT NULL,
    share         DOUBLE,
    period        VARCHAR NOT NULL,
    note          VARCHAR,
    confidence    DOUBLE NOT NULL CHECK (confidence IN (0.5, 0.7, 0.9)),
    PRIMARY KEY (mineral_id, fact_id)
);
COMMENT ON TABLE country_fact IS 'Country-level facts found in documents, not in the production or trade tables.';
COMMENT ON COLUMN country_fact.share IS 'Share of the receiving country''s imports, 0 to 1. NULL when the source gives none.';

CREATE TABLE graph_node (
    node_id    VARCHAR NOT NULL,
    mineral_id VARCHAR NOT NULL,
    node_type  VARCHAR NOT NULL CHECK (node_type IN ('country', 'company', 'facility', 'product')),
    label      VARCHAR NOT NULL,
    PRIMARY KEY (mineral_id, node_id)
);
COMMENT ON TABLE graph_node IS 'Built by build-graph from the other tables. node_id is the type, a colon, and the id in the source table.';

CREATE TABLE graph_edge (
    edge_id    VARCHAR NOT NULL,
    mineral_id VARCHAR NOT NULL,
    from_node  VARCHAR NOT NULL,
    to_node    VARCHAR NOT NULL,
    edge_type  VARCHAR NOT NULL,
    stage      VARCHAR,
    status     VARCHAR NOT NULL CHECK (status IN ('active', 'planned', 'unconfirmed')),
    period     VARCHAR,
    quantity   DOUBLE,
    unit       VARCHAR,
    share      DOUBLE,
    other_share DOUBLE,
    note       VARCHAR,
    confidence DOUBLE NOT NULL CHECK (confidence IN (0.5, 0.7, 0.9)),
    source_id  VARCHAR NOT NULL REFERENCES source_document (source_id),
    source_url VARCHAR NOT NULL,
    PRIMARY KEY (mineral_id, edge_id)
);
COMMENT ON TABLE graph_edge IS 'Built by build-graph. A missing edge means no source was found, not that no link exists.';
COMMENT ON COLUMN graph_edge.quantity IS 'The amount that share is computed from, in unit (kg or USD).';
COMMENT ON COLUMN graph_edge.share IS 'produces: share of world production. exports_to: share of the receiving country''s imports. owns: stake. All 0 to 1.';
COMMENT ON COLUMN graph_edge.other_share IS 'US imports only: the share by value where share is by weight, or by weight where it is by value.';
COMMENT ON COLUMN graph_edge.source_id IS 'The main source. graph_edge_source lists all of them.';

CREATE TABLE graph_edge_source (
    mineral_id VARCHAR NOT NULL,
    edge_id    VARCHAR NOT NULL,
    source_id  VARCHAR NOT NULL REFERENCES source_document (source_id),
    quote      VARCHAR
);
COMMENT ON TABLE graph_edge_source IS 'Every source behind an edge, with the quote when the source is a document.';
