"""Lesende Abfragen und Einstellungen für die Oberfläche."""

from __future__ import annotations

import sqlite3
from typing import Any

STATUS_LABELS = {
    "relevant": "Steuerlich relevant",
    "potential": "Potenziell relevant – Prüfung erforderlich",
    "not_relevant": "Vermutlich nicht relevant",
    "unclassified": "Noch nicht klassifiziert",
}


def get_setting(conn: sqlite3.Connection, key: str, default: str = "") -> str:
    row = conn.execute("SELECT value FROM application_settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row and row["value"] is not None else default


def set_setting(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO application_settings(key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))
    conn.commit()


def dashboard_stats(conn: sqlite3.Connection) -> dict[str, int]:
    def one(sql: str) -> int:
        return int(conn.execute(sql).fetchone()[0])

    return {
        "documents": one("SELECT COUNT(*) FROM documents"),
        "relevant": one("SELECT COUNT(*) FROM documents WHERE classification_status='relevant'"),
        "to_review": one("SELECT COUNT(*) FROM documents WHERE classification_status IN ('potential','unclassified')"),
        "not_relevant": one("SELECT COUNT(*) FROM documents WHERE classification_status='not_relevant'"),
        "duplicates": one(
            "SELECT COUNT(*) FROM (SELECT document_id FROM document_locations GROUP BY document_id "
            "HAVING COUNT(*) > 1)"),
        "no_property": one(
            "SELECT COUNT(*) FROM documents d JOIN document_tax_assignments a ON a.document_id=d.id "
            "JOIN tax_categories c ON c.id=a.category_id "
            "WHERE c.area='vermietung' AND a.property_id IS NULL"),
        "emails": one("SELECT COUNT(*) FROM emails"),
        "duplicate_emails": one("SELECT COUNT(*) FROM emails WHERE duplicate_of_email_id IS NOT NULL"),
        "errors": one("SELECT COUNT(*) FROM scan_errors"),
    }


def list_documents(conn: sqlite3.Connection, search: str = "", file_type: str = "", status: str = "",
                   only_duplicates: bool = False, limit: int = 500) -> list[dict[str, Any]]:
    where, params = ["1=1"], []
    if search:
        where.append("(d.file_name LIKE ? OR EXISTS (SELECT 1 FROM document_locations l2 "
                     "WHERE l2.document_id=d.id AND l2.file_name LIKE ?))")
        params += [f"%{search}%", f"%{search}%"]
    if file_type:
        where.append("d.file_type=?")
        params.append(file_type)
    if status:
        where.append("d.classification_status=?")
        params.append(status)
    having = "HAVING COUNT(l.id) > 1" if only_duplicates else ""
    sql = (
        "SELECT d.id, d.file_name, d.file_type, d.size_bytes, d.classification_status, "
        "COUNT(l.id) AS locations, GROUP_CONCAT(DISTINCT l.location_type) AS sources, d.first_seen_at "
        f"FROM documents d LEFT JOIN document_locations l ON l.document_id=d.id WHERE {' AND '.join(where)} "
        f"GROUP BY d.id {having} ORDER BY d.id DESC LIMIT ?")
    return [dict(r) for r in conn.execute(sql, [*params, limit])]


def file_types(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute("SELECT DISTINCT file_type FROM documents ORDER BY 1")]


def document_locations(conn: sqlite3.Connection, document_id: int) -> list[dict[str, Any]]:
    sql = (
        "SELECT l.id, l.location_type, l.path, l.stored_path, l.file_name, l.last_seen_at, "
        "e.subject AS email_subject, e.sender AS email_sender, e.date_header AS email_date "
        "FROM document_locations l LEFT JOIN emails e ON e.id=l.email_id WHERE l.document_id=? ORDER BY l.id")
    return [dict(r) for r in conn.execute(sql, (document_id,))]


def list_scan_runs(conn: sqlite3.Connection, limit: int = 20) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM scan_runs ORDER BY id DESC LIMIT ?", (limit,))]


def list_scan_errors(conn: sqlite3.Connection, limit: int = 500) -> list[dict[str, Any]]:
    sql = ("SELECT id, scan_run_id, location, error_type, message, created_at FROM scan_errors "
           "ORDER BY id DESC LIMIT ?")
    return [dict(r) for r in conn.execute(sql, (limit,))]
