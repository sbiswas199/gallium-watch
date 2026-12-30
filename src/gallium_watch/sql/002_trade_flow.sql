-- Rebuild trade_flow, which nothing has filled yet, to fit what customs data reports.

DROP TABLE trade_flow;

CREATE TABLE trade_flow (
    source_id       VARCHAR NOT NULL REFERENCES source_document (source_id),
    source_row      INTEGER NOT NULL,
    mineral_id      VARCHAR NOT NULL,
    reporter_iso3   VARCHAR NOT NULL REFERENCES country (iso3),
    partner_iso3    VARCHAR REFERENCES country (iso3),
    partner_raw     VARCHAR NOT NULL,
    flow            VARCHAR NOT NULL CHECK (flow IN ('import', 'export', 're-export')),
    basis           VARCHAR NOT NULL CHECK (basis IN ('consumption', 'general')),
    code_system     VARCHAR NOT NULL,
    commodity_code  VARCHAR NOT NULL,
    is_exact        BOOLEAN NOT NULL,
    period_start    DATE NOT NULL,
    period_months   INTEGER NOT NULL CHECK (period_months IN (1, 12)),
    quantity        DOUBLE,
    quantity_unit   VARCHAR,
    quantity_kg     DOUBLE,
    value_usd       DOUBLE NOT NULL
);
COMMENT ON TABLE trade_flow IS 'Customs trade between a reporter and a partner country. Revisions are kept side by side; query trade_flow_current.';
COMMENT ON COLUMN trade_flow.source_row IS 'Record number in the raw response, counting the header as 1. (source_id, source_row) is the citation key.';
COMMENT ON COLUMN trade_flow.partner_iso3 IS 'NULL when partner_raw is not in country_alias yet.';
COMMENT ON COLUMN trade_flow.basis IS 'consumption: goods cleared for use in the reporter country. general: all arrivals, including into bonded warehouses.';
COMMENT ON COLUMN trade_flow.is_exact IS 'False when the code covers other materials too, as HS 811292 does.';
COMMENT ON COLUMN trade_flow.quantity IS 'NULL when the source marks the quantity as missing. Never treat NULL as zero.';
COMMENT ON COLUMN trade_flow.quantity_kg IS 'NULL when the quantity is missing or is not measured in kilograms.';
COMMENT ON COLUMN trade_flow.value_usd IS 'Customs value: the price paid for the goods, without freight, insurance or duty.';

CREATE VIEW trade_flow_current AS
SELECT t.*
FROM trade_flow t
JOIN source_document s USING (source_id)
QUALIFY s.retrieved_at = max(s.retrieved_at) OVER (
    PARTITION BY t.mineral_id, s.source_type, t.reporter_iso3, t.flow, t.commodity_code,
                 year(t.period_start)
);
COMMENT ON VIEW trade_flow_current IS 'trade_flow with only the newest download of each code and year.';
