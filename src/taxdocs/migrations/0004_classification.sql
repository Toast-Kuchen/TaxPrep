-- Phase 3: Regelwerk, Klassifizierung, Immobilien, Steuerjahre, Historie.

ALTER TABLE documents ADD COLUMN classified_at TEXT;
ALTER TABLE documents ADD COLUMN review_flags TEXT;            -- kommagetrennte Codes, siehe classification/flags.py
CREATE INDEX idx_documents_reviewed ON documents(manually_reviewed);

-- Kategorien, bei denen die steuerliche Behandlung zwingend geprüft werden muss: nie „steuerlich relevant“ allein
-- aus automatischen Regeln.
ALTER TABLE tax_categories ADD COLUMN always_review INTEGER NOT NULL DEFAULT 0;
UPDATE tax_categories SET always_review=1 WHERE code IN ('vv_anschaffung_herstellung', 'vv_abschreibung');

-- Regeln: Standardregeln stammen aus default_rules.json (rule_key), eigene Regeln legt der Anwender an.
ALTER TABLE classification_rules ADD COLUMN rule_key TEXT;
ALTER TABLE classification_rules ADD COLUMN origin TEXT NOT NULL DEFAULT 'user' CHECK (origin IN ('default', 'user'));
ALTER TABLE classification_rules ADD COLUMN scope TEXT NOT NULL DEFAULT 'any'
    CHECK (scope IN ('any', 'text', 'filename', 'path', 'sender', 'subject', 'issuer'));
ALTER TABLE classification_rules ADD COLUMN effect TEXT NOT NULL DEFAULT 'category'
    CHECK (effect IN ('category', 'not_relevant'));
ALTER TABLE classification_rules ADD COLUMN note TEXT;
ALTER TABLE classification_rules ADD COLUMN user_modified INTEGER NOT NULL DEFAULT 0;
CREATE UNIQUE INDEX idx_rules_key ON classification_rules(rule_key) WHERE rule_key IS NOT NULL;

-- Historie: Details (alle Treffer, Immobilienkandidaten, Jahresherleitung, Prüfhinweise) als JSON.
ALTER TABLE classification_history ADD COLUMN details_json TEXT;

-- Zuordnung: Sicherheit und Herleitung je Teilentscheidung.
ALTER TABLE document_tax_assignments ADD COLUMN category_confidence REAL;
ALTER TABLE document_tax_assignments ADD COLUMN property_confidence REAL;
ALTER TABLE document_tax_assignments ADD COLUMN year_basis TEXT;      -- zahlungsdatum, leistungszeitraum, ...
ALTER TABLE document_tax_assignments ADD COLUMN year_confidence REAL;
ALTER TABLE document_tax_assignments ADD COLUMN updated_at TEXT;
CREATE INDEX idx_assign_year ON document_tax_assignments(tax_year);
CREATE INDEX idx_assign_property ON document_tax_assignments(property_id);
CREATE INDEX idx_assign_category ON document_tax_assignments(category_id);

-- Immobilien: Erkennungsmerkmale (Adresse, Kunden-/Vertragsnummer, IBAN, Aussteller, Stichwort, Ordner).
ALTER TABLE properties ADD COLUMN active INTEGER NOT NULL DEFAULT 1;
CREATE TABLE property_keys (
    id          INTEGER PRIMARY KEY,
    property_id INTEGER NOT NULL REFERENCES properties(id) ON DELETE CASCADE,
    key_type    TEXT NOT NULL CHECK (key_type IN ('address', 'plz_ort', 'customer_no', 'contract_no', 'iban',
                                                  'issuer', 'keyword', 'path')),
    value       TEXT NOT NULL,
    strength    REAL NOT NULL DEFAULT 0.7,
    enabled     INTEGER NOT NULL DEFAULT 1,
    UNIQUE (property_id, key_type, value)
);
CREATE INDEX idx_property_keys_property ON property_keys(property_id);
