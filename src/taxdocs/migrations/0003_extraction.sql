-- Phase 2: Textextraktion, Metadatenerkennung, manuelle Metadaten-Korrekturen, Verarbeitungsläufe.

ALTER TABLE documents ADD COLUMN extraction_error TEXT;
ALTER TABLE documents ADD COLUMN extracted_at TEXT;
ALTER TABLE documents ADD COLUMN page_count INTEGER;
ALTER TABLE documents ADD COLUMN document_kind TEXT;          -- rechnung, kontoauszug, bescheid, ...
ALTER TABLE documents ADD COLUMN metadata_json TEXT;          -- Herkunft je Feld (Dateiname, Text, E-Mail, manuell)
ALTER TABLE documents ADD COLUMN extractor_version TEXT;
ALTER TABLE emails ADD COLUMN sender_name TEXT;     -- Anzeigename des Absenders (Briefkopf-Ersatz)
CREATE INDEX idx_documents_extraction ON documents(extraction_status);
CREATE INDEX idx_documents_doc_date ON documents(document_date);

-- Manuelle Korrekturen an erkannten Metadaten. Eine erneute Extraktion überschreibt sie nie.
CREATE TABLE document_overrides (
    id          INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    field       TEXT NOT NULL,
    value       TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (document_id, field)
);

CREATE TABLE processing_runs (
    id          INTEGER PRIMARY KEY,
    kind        TEXT NOT NULL CHECK (kind IN ('extract', 'classify')),
    started_at  TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at TEXT,
    status      TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'finished', 'cancelled', 'failed')),
    total       INTEGER NOT NULL DEFAULT 0,
    done        INTEGER NOT NULL DEFAULT 0,
    errors      INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE processing_errors (
    id          INTEGER PRIMARY KEY,
    run_id      INTEGER REFERENCES processing_runs(id) ON DELETE CASCADE,
    document_id INTEGER REFERENCES documents(id) ON DELETE CASCADE,
    stage       TEXT NOT NULL,
    error_type  TEXT NOT NULL,
    message     TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_processing_errors_doc ON processing_errors(document_id);
