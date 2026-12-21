from taxdocs import db

REQUIRED = {
    "documents", "document_locations", "emails", "email_attachments", "properties", "tax_categories",
    "tax_years", "document_tax_assignments", "classification_rules", "classification_history", "transactions",
    "document_transaction_links", "scan_runs", "application_settings",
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
