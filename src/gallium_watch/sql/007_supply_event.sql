-- Supply events that the monitor found. The original is the log in events/, loaded from there.

CREATE TABLE supply_event (
    event_id   VARCHAR NOT NULL,
    mineral_id VARCHAR NOT NULL,
    kind       VARCHAR NOT NULL CHECK (kind IN ('export_control', 'policy', 'plant_outage', 'new_capacity', 'market')),
    effect     VARCHAR NOT NULL CHECK (effect IN ('tightens', 'eases', 'unclear')),
    nodes      VARCHAR[] NOT NULL,
    PRIMARY KEY (mineral_id, event_id)
);
COMMENT ON TABLE supply_event IS 'One thing that happened, however many reports it has. kind, effect and nodes are a model''s judgment.';
COMMENT ON COLUMN supply_event.effect IS 'What it does to US supply if it goes ahead.';
COMMENT ON COLUMN supply_event.nodes IS 'What it touches, as ids of the supply chain graph, such as country:CHN.';

CREATE TABLE event_report (
    source_id    VARCHAR NOT NULL REFERENCES source_document (source_id),
    mineral_id   VARCHAR NOT NULL,
    event_id     VARCHAR NOT NULL,
    origin       VARCHAR NOT NULL CHECK (origin IN ('news', 'federal_register')),
    title        VARCHAR NOT NULL,
    publisher    VARCHAR NOT NULL,
    url          VARCHAR NOT NULL,
    published_on DATE NOT NULL
);
COMMENT ON TABLE event_report IS 'The reports behind each event. For news, only the headline was read.';
COMMENT ON COLUMN event_report.published_on IS 'For news, the day GDELT first saw the article.';
