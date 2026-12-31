-- The company layer: a hand-picked list, kept in config/companies/ and loaded from there.

CREATE TABLE company (
    company_id   VARCHAR NOT NULL,
    mineral_id   VARCHAR NOT NULL,
    name         VARCHAR NOT NULL,
    iso3         VARCHAR NOT NULL REFERENCES country (iso3),
    operates_in  VARCHAR[] NOT NULL,
    stages       VARCHAR[] NOT NULL,
    status       VARCHAR NOT NULL CHECK (status IN ('active', 'planned')),
    role         VARCHAR NOT NULL,
    us_relevance VARCHAR NOT NULL,
    confidence   DOUBLE NOT NULL CHECK (confidence IN (0.5, 0.7, 0.9)),
    PRIMARY KEY (mineral_id, company_id)
);
COMMENT ON TABLE company IS 'Hand-picked companies. docs/companies.md explains the choices.';
COMMENT ON COLUMN company.iso3 IS 'Country of the head office, which can differ from operates_in.';
COMMENT ON COLUMN company.operates_in IS 'Countries where the gallium work happens. Use this, not iso3, for supply risk. Empty when the source does not say.';
COMMENT ON COLUMN company.stages IS 'primary, refining, wafer, epitaxy, device: the steps from raw metal to chip.';
COMMENT ON COLUMN company.confidence IS 'How well the cited source supports the role, not how important the company is.';

CREATE TABLE company_link (
    link_id         VARCHAR NOT NULL,
    mineral_id      VARCHAR NOT NULL,
    from_company_id VARCHAR NOT NULL,
    to_company_id   VARCHAR NOT NULL,
    link_type       VARCHAR NOT NULL CHECK (link_type IN ('supplies', 'owns', 'licenses', 'develops_with')),
    product         VARCHAR,
    ownership_share DOUBLE,
    status          VARCHAR NOT NULL CHECK (status IN ('active', 'unconfirmed')),
    ends            VARCHAR,
    note            VARCHAR,
    confidence      DOUBLE NOT NULL CHECK (confidence IN (0.5, 0.7, 0.9)),
    PRIMARY KEY (mineral_id, link_id)
);
COMMENT ON TABLE company_link IS 'Links between listed companies that a public source supports. A missing link means none was found, not that none exists.';
COMMENT ON COLUMN company_link.link_type IS 'Only supplies is a movement of goods.';
COMMENT ON COLUMN company_link.status IS 'unconfirmed: the source is old and no recent one shows the link still exists.';
COMMENT ON COLUMN company_link.ends IS 'Announced end, as YYYY-MM.';

CREATE TABLE company_evidence (
    mineral_id   VARCHAR NOT NULL,
    claim_type   VARCHAR NOT NULL CHECK (claim_type IN ('company', 'link')),
    claim_id     VARCHAR NOT NULL,
    source_id    VARCHAR NOT NULL REFERENCES source_document (source_id),
    quote        VARCHAR NOT NULL,
    text_checked BOOLEAN NOT NULL
);
COMMENT ON TABLE company_evidence IS 'The quotes behind each company (claim_id is company_id) and link (claim_id is link_id). Every claim has at least one.';
COMMENT ON COLUMN company_evidence.text_checked IS 'True when the quote was matched against the downloaded document. Otherwise it was read through a web reader.';
