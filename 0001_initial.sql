-- Schema Version 1. Dokumente und steuerliche Zuordnungen sind bewusst getrennt.

CREATE TABLE application_settings (
    key   TEXT PRIMARY KEY,
    value TEXT
);

CREATE TABLE scan_runs (
    id            INTEGER PRIMARY KEY,
    source_type   TEXT NOT NULL CHECK (source_type IN ('nas', 'mbox')),
    source_path   TEXT NOT NULL,
    started_at    TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at   TEXT,
    status        TEXT NOT NULL DEFAULT 'running' CHECK (status IN ('running', 'finished', 'cancelled', 'failed')),
    files_seen    INTEGER NOT NULL DEFAULT 0,
    files_new     INTEGER NOT NULL DEFAULT 0,
    files_duplicate INTEGER NOT NULL DEFAULT 0,
    files_unchanged INTEGER NOT NULL DEFAULT 0,
    files_error   INTEGER NOT NULL DEFAULT 0,
    mails_seen    INTEGER NOT NULL DEFAULT 0,
    mails_new     INTEGER NOT NULL DEFAULT 0,
    mails_duplicate INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE scan_errors (
    id          INTEGER PRIMARY KEY,
    scan_run_id INTEGER NOT NULL REFERENCES scan_runs(id) ON DELETE CASCADE,
    location    TEXT,
    error_type  TEXT NOT NULL,
    message     TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

-- Ein Dokument = ein eindeutiger Dateiinhalt (SHA-256). Fundorte stehen in document_locations.
CREATE TABLE documents (
    id                   INTEGER PRIMARY KEY,
    sha256               TEXT NOT NULL UNIQUE,
    file_name            TEXT NOT NULL,
    file_type            TEXT NOT NULL,
    mime_type            TEXT,
    size_bytes           INTEGER NOT NULL,
    first_seen_at        TEXT NOT NULL DEFAULT (datetime('now')),
    -- Extraktion (ab Phase 2 befüllt)
    extracted_text       TEXT,
    text_source          TEXT,
    extraction_status    TEXT NOT NULL DEFAULT 'pending',
    document_date        TEXT,
    invoice_date         TEXT,
    service_period_start TEXT,
    service_period_end   TEXT,
    payment_date         TEXT,
    issuer               TEXT,
    recipient            TEXT,
    invoice_number       TEXT,
    amount               REAL,
    currency             TEXT,
    -- Vorläufige Einstufung (ab Phase 3 befüllt)
    classification_status TEXT NOT NULL DEFAULT 'unclassified'
        CHECK (classification_status IN ('relevant', 'potential', 'not_relevant', 'unclassified')),
    manually_reviewed    INTEGER NOT NULL DEFAULT 0,
    internal_comment     TEXT
);
CREATE INDEX idx_documents_status ON documents(classification_status);
CREATE INDEX idx_documents_type ON documents(file_type);

CREATE TABLE emails (
    id               INTEGER PRIMARY KEY,
    message_hash     TEXT NOT NULL UNIQUE,
    message_id       TEXT,
    mbox_source      TEXT NOT NULL,
    mbox_offset      INTEGER NOT NULL,
    sender           TEXT,
    recipients       TEXT,
    cc               TEXT,
    date_header      TEXT,
    date_iso         TEXT,
    subject          TEXT,
    body_text        TEXT,
    scan_run_id      INTEGER REFERENCES scan_runs(id),
    first_seen_at    TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_emails_message_id ON emails(message_id);

CREATE TABLE email_attachments (
    id           INTEGER PRIMARY KEY,
    email_id     INTEGER NOT NULL REFERENCES emails(id) ON DELETE CASCADE,
    document_id  INTEGER NOT NULL REFERENCES documents(id),
    part_index   INTEGER NOT NULL,
    file_name    TEXT NOT NULL,
    content_type TEXT,
    is_inline    INTEGER NOT NULL DEFAULT 0,
    size_bytes   INTEGER NOT NULL,
    sha256       TEXT NOT NULL,
    UNIQUE (email_id, part_index)
);
CREATE INDEX idx_email_attachments_doc ON email_attachments(document_id);

CREATE TABLE document_locations (
    id            INTEGER PRIMARY KEY,
    document_id   INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    location_type TEXT NOT NULL CHECK (location_type IN ('nas', 'email_attachment')),
    path          TEXT NOT NULL,       -- NAS: Originalpfad; E-Mail: logische Referenz
    stored_path   TEXT,                -- E-Mail-Anhang: kontrollierte lokale Kopie (eine pro Hash)
    file_name     TEXT NOT NULL,
    size_bytes    INTEGER,
    mtime_ns      INTEGER,
    email_id      INTEGER REFERENCES emails(id),
    scan_run_id   INTEGER REFERENCES scan_runs(id),
    first_seen_at TEXT NOT NULL DEFAULT (datetime('now')),
    last_seen_at  TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (location_type, path)
);
CREATE INDEX idx_locations_doc ON document_locations(document_id);

CREATE TABLE properties (
    id          INTEGER PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    address     TEXT,
    identifiers TEXT,
    notes       TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE tax_categories (
    id         INTEGER PRIMARY KEY,
    code       TEXT NOT NULL UNIQUE,
    name       TEXT NOT NULL,
    area       TEXT NOT NULL CHECK (area IN ('einkommensteuer', 'vermietung')),
    review_hint TEXT,
    sort_order INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE tax_years (
    year INTEGER PRIMARY KEY
);

-- Steuerliche Zuordnung getrennt vom Dokument; ein Dokument kann mehreren Jahren zugeordnet sein.
CREATE TABLE document_tax_assignments (
    id          INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    tax_year    INTEGER REFERENCES tax_years(year),
    category_id INTEGER REFERENCES tax_categories(id),
    property_id INTEGER REFERENCES properties(id),
    source      TEXT NOT NULL DEFAULT 'auto' CHECK (source IN ('auto', 'manual')),
    note        TEXT,
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_assign_doc ON document_tax_assignments(document_id);

CREATE TABLE classification_rules (
    id           INTEGER PRIMARY KEY,
    name         TEXT NOT NULL,
    category_id  INTEGER REFERENCES tax_categories(id),
    pattern_type TEXT NOT NULL DEFAULT 'keyword',
    pattern      TEXT NOT NULL,
    weight       REAL NOT NULL DEFAULT 1.0,
    enabled      INTEGER NOT NULL DEFAULT 1,
    config_json  TEXT
);

CREATE TABLE classification_history (
    id          INTEGER PRIMARY KEY,
    document_id INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    status      TEXT NOT NULL,
    category_id INTEGER REFERENCES tax_categories(id),
    rule_id     INTEGER REFERENCES classification_rules(id),
    reason      TEXT,
    confidence  REAL,
    source      TEXT NOT NULL DEFAULT 'auto' CHECK (source IN ('auto', 'manual')),
    created_at  TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX idx_history_doc ON classification_history(document_id);

-- Vorbereitung Hibiscus-Integration (Phase 5, noch ohne Funktion)
CREATE TABLE transactions (
    id             INTEGER PRIMARY KEY,
    account        TEXT,
    booking_date   TEXT,
    value_date     TEXT,
    amount         REAL,
    currency       TEXT,
    purpose        TEXT,
    counterparty   TEXT,
    property_id    INTEGER REFERENCES properties(id),
    source         TEXT,
    external_ref   TEXT,
    created_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE document_transaction_links (
    id             INTEGER PRIMARY KEY,
    document_id    INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
    source         TEXT NOT NULL DEFAULT 'manual',
    created_at     TEXT NOT NULL DEFAULT (datetime('now')),
    UNIQUE (document_id, transaction_id)
);

-- Stammdaten: Kategorien
INSERT INTO tax_categories (code, name, area, review_hint, sort_order) VALUES
 ('est_arbeitslohn_werbungskosten', 'Arbeitslohn und Werbungskosten', 'einkommensteuer', NULL, 10),
 ('est_versicherungen_vorsorge', 'Versicherungen und Vorsorgeaufwendungen', 'einkommensteuer', NULL, 20),
 ('est_handwerkerleistungen', 'Handwerkerleistungen', 'einkommensteuer', 'Zahlungsnachweis (unbar) prüfen', 30),
 ('est_haushaltsnahe_dienstleistungen', 'Haushaltsnahe Dienstleistungen', 'einkommensteuer', 'Zahlungsnachweis (unbar) prüfen', 40),
 ('est_aussergewoehnliche_belastungen', 'Außergewöhnliche Belastungen', 'einkommensteuer', NULL, 50),
 ('est_spenden', 'Spenden', 'einkommensteuer', NULL, 60),
 ('est_kinderbetreuung_ausbildung', 'Kinderbetreuung und Ausbildung', 'einkommensteuer', NULL, 70),
 ('est_sonstiges', 'Weitere steuerlich relevante Aufwendungen und Einnahmen', 'einkommensteuer', NULL, 80),
 ('vv_mieteinnahmen', 'Mieteinnahmen', 'vermietung', NULL, 110),
 ('vv_nebenkosteneinnahmen', 'Nebenkosteneinnahmen', 'vermietung', NULL, 120),
 ('vv_hausverwaltung', 'Hausverwaltung', 'vermietung', NULL, 130),
 ('vv_reparaturen_instandhaltung', 'Reparaturen und Instandhaltung', 'vermietung', 'Abgrenzung zu Herstellungskosten prüfen', 140),
 ('vv_versicherungen', 'Versicherungen', 'vermietung', NULL, 150),
 ('vv_grundsteuer', 'Grundsteuer', 'vermietung', NULL, 160),
 ('vv_finanzierungskosten', 'Finanzierungskosten und Darlehenszinsen', 'vermietung', NULL, 170),
 ('vv_sonstige_betriebskosten', 'Sonstige Betriebskosten', 'vermietung', NULL, 180),
 ('vv_weitere_werbungskosten', 'Weitere Werbungskosten', 'vermietung', NULL, 190),
 ('vv_anschaffung_herstellung', 'Anschaffungs- und Herstellungskosten', 'vermietung', 'Steuerliche Behandlung zwingend prüfen (Steuerberater)', 200),
 ('vv_abschreibung', 'Abschreibungsrelevante Dokumente', 'vermietung', 'Steuerliche Behandlung zwingend prüfen (Steuerberater)', 210);
