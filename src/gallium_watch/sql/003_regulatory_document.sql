-- Rebuild regulatory_document, which nothing has filled yet, to keep the passage that names the
-- mineral and to mark documents that only name it in passing.

DROP TABLE regulatory_document;

CREATE TABLE regulatory_document (
    source_id           VARCHAR NOT NULL REFERENCES source_document (source_id),
    mineral_id          VARCHAR NOT NULL,
    document_number     VARCHAR NOT NULL,
    document_type       VARCHAR NOT NULL,
    title               VARCHAR NOT NULL,
    action              VARCHAR,
    abstract            VARCHAR,
    agencies            VARCHAR[] NOT NULL,
    publication_date    DATE NOT NULL,
    effective_date      DATE,
    comments_close_date DATE,
    excerpt             VARCHAR,
    is_incidental       BOOLEAN NOT NULL,
    html_url            VARCHAR NOT NULL
);
COMMENT ON TABLE regulatory_document IS 'Federal Register documents that mention the mineral. Revisions are kept side by side; query regulatory_document_current.';
COMMENT ON COLUMN regulatory_document.document_number IS 'The Federal Register''s own id, printed in the document.';
COMMENT ON COLUMN regulatory_document.action IS 'What the agency says the document does, such as "Final rule."';
COMMENT ON COLUMN regulatory_document.agencies IS 'Issuing agencies, with parent departments listed as well.';
COMMENT ON COLUMN regulatory_document.effective_date IS 'NULL when the Federal Register lists none, which is normal for notices.';
COMMENT ON COLUMN regulatory_document.excerpt IS 'Passages around the search matches, chosen by the Federal Register. Not the full text.';
COMMENT ON COLUMN regulatory_document.is_incidental IS 'True when every mention in the excerpt is one of the incidental_phrases in the mineral config.';

CREATE VIEW regulatory_document_current AS
SELECT r.*
FROM regulatory_document r
JOIN source_document s USING (source_id)
QUALIFY s.retrieved_at = max(s.retrieved_at) OVER (PARTITION BY r.mineral_id, r.document_number);
COMMENT ON VIEW regulatory_document_current IS 'regulatory_document with only the newest version of each document.';
