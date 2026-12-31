-- Background facts that no table holds, such as export controls. Kept in config/notes/.

CREATE TABLE background_note (
    note_id      VARCHAR NOT NULL,
    mineral_id   VARCHAR NOT NULL,
    topic        VARCHAR NOT NULL CHECK (topic IN ('export_control', 'market', 'use', 'modeled_impact')),
    happened     VARCHAR,
    summary      VARCHAR NOT NULL,
    source_id    VARCHAR NOT NULL REFERENCES source_document (source_id),
    quote        VARCHAR NOT NULL,
    text_checked BOOLEAN NOT NULL,
    confidence   DOUBLE NOT NULL CHECK (confidence IN (0.5, 0.7, 0.9)),
    PRIMARY KEY (mineral_id, note_id)
);
COMMENT ON TABLE background_note IS 'Hand-picked facts, one source each. The agent cites these for anything the other tables do not hold.';
COMMENT ON COLUMN background_note.happened IS 'YYYY-MM or YYYY-MM-DD: when it happened, or when the source reported it. NULL when it is not an event.';
COMMENT ON COLUMN background_note.text_checked IS 'True when the quote was matched against the downloaded document. Otherwise it was read through a web reader.';
