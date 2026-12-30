from taxdocs import db

REQUIRED = {
    "documents", "document_locations", "emails", "email_attachments", "properties", "tax_categories",
    "tax_years", "document_tax_assignments", "classification_rules", "classification_history", "transactions",
    "document_transaction_links", "scan_runs", "application_settings", "document_overrides", "processing_runs",
    "processing_errors",
}


def test_all_required_tables_exist(conn):
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert REQUIRED <= names


def test_migration_is_idempotent(conn):
    assert db.migrate(conn) == []


def test_seeded_categories(conn):
    areas = {r["area"] for r in conn.execute("SELECT area FROM tax_categories")}
    assert areas == {"einkommensteuer", "vermietung"}
    n = conn.execute("SELECT COUNT(*) FROM tax_categories").fetchone()[0]
    assert n == 19
    hint = conn.execute("SELECT review_hint FROM tax_categories WHERE code='vv_anschaffung_herstellung'").fetchone()
    assert hint[0]


def test_migrations_are_applied_in_order_and_recorded(conn):
    versions = [r["version"] for r in conn.execute("SELECT version FROM schema_migrations ORDER BY version")]
    assert versions == [f.stem for f in sorted(db.MIGRATIONS_DIR.glob("*.sql"))]
    assert versions[:4] == ["0001_initial", "0002_email_duplicates", "0003_extraction", "0004_classification"]


def test_upgrade_from_version_1_keeps_data(tmp_path):
    """Eine bestehende Datenbank im Stand 0001 wird ohne Datenverlust auf den aktuellen Stand gebracht."""
    c = db.connect(tmp_path / "alt.db")
    c.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (datetime('now')))")
    c.executescript((db.MIGRATIONS_DIR / "0001_initial.sql").read_text(encoding="utf-8"))
    c.execute("INSERT INTO schema_migrations(version) VALUES ('0001_initial')")
    c.execute("INSERT INTO documents(sha256, file_name, file_type, size_bytes) VALUES ('abc', 'a.pdf', 'pdf', 1)")
    c.commit()
    expected = [f.stem for f in sorted(db.MIGRATIONS_DIR.glob("*.sql"))][1:]
    assert db.migrate(c) == expected
    row = c.execute("SELECT extraction_status, document_kind, extractor_version FROM documents").fetchone()
    assert tuple(row) == ("pending", None, None)       # bestehende Dokumente bleiben unberührt und gelten als offen
    c.close()


def test_upgrade_from_version_3_keeps_data_and_adds_classification_schema(tmp_path):
    """Stand 0003 (Phase 2) mit vorhandenen Dokumenten und Zuordnungen wird verlustfrei auf Phase 3 gehoben."""
    c = db.connect(tmp_path / "alt3.db")
    c.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (datetime('now')))")
    for name in ("0001_initial", "0002_email_duplicates", "0003_extraction"):
        c.executescript((db.MIGRATIONS_DIR / f"{name}.sql").read_text(encoding="utf-8"))
        c.execute("INSERT INTO schema_migrations(version) VALUES (?)", (name,))
    c.execute("INSERT INTO documents(sha256, file_name, file_type, size_bytes, classification_status) "
              "VALUES ('abc', 'a.pdf', 'pdf', 1, 'potential')")
    c.execute("INSERT INTO properties(name) VALUES ('Haus')")
    c.execute("INSERT INTO tax_years(year) VALUES (2023)")
    c.execute("INSERT INTO document_tax_assignments(document_id, tax_year, category_id, property_id, source) "
              "VALUES (1, 2023, 1, 1, 'manual')")
    c.commit()
    assert db.migrate(c) == [f.stem for f in sorted(db.MIGRATIONS_DIR.glob("*.sql"))][3:]
    assert db.migrate(c) == []                       # zweiter Lauf ändert nichts
    doc = c.execute("SELECT classification_status, classified_at, review_flags FROM documents").fetchone()
    assert tuple(doc) == ("potential", None, None)
    a = c.execute("SELECT tax_year, source, category_confidence FROM document_tax_assignments").fetchone()
    assert tuple(a) == (2023, "manual", None)
    assert c.execute("SELECT active FROM properties").fetchone()[0] == 1
    review = {r["code"] for r in c.execute("SELECT code FROM tax_categories WHERE always_review=1")}
    assert review == {"vv_anschaffung_herstellung", "vv_abschreibung"}
    c.close()


def test_upgrade_from_version_4_adds_folder_table_and_keeps_data(tmp_path):
    """Stand 0004 mit Dokumenten und Einstellungen wird um die Ordnerauswahl erweitert, ohne etwas zu verändern."""
    c = db.connect(tmp_path / "alt4.db")
    c.execute("CREATE TABLE schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (datetime('now')))")
    for name in ("0001_initial", "0002_email_duplicates", "0003_extraction", "0004_classification"):
        c.executescript((db.MIGRATIONS_DIR / f"{name}.sql").read_text(encoding="utf-8"))
        c.execute("INSERT INTO schema_migrations(version) VALUES (?)", (name,))
    c.execute("INSERT INTO documents(sha256, file_name, file_type, size_bytes) VALUES ('abc', 'a.pdf', 'pdf', 1)")
    c.execute("INSERT INTO application_settings(key, value) VALUES ('nas_path', '/beispiel')")
    c.commit()
    assert db.migrate(c) == ["0005_nas_folders"]
    assert c.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1
    assert c.execute("SELECT value FROM application_settings WHERE key='nas_path'").fetchone()[0] == "/beispiel"
    assert c.execute("SELECT COUNT(*) FROM nas_folders").fetchone()[0] == 0
    c.close()
