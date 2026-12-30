"""Lesende Abfragen und Einstellungen für die Oberfläche."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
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


_IN_SCOPE = " IN (SELECT document_id FROM temp.scope_documents)"


def _scope_clause(conn: sqlite3.Connection, in_scope: bool, column: str = "d.id") -> str:
    """Zusatzbedingung „nur Arbeitsbereich“ (beginnt mit AND) oder leer; füllt dafür die temporäre Tabelle."""
    if not in_scope:
        return ""
    from . import nasfolders  # erst hier, weil nasfolders selbst dieses Modul benutzt

    nasfolders.refresh_scope_table(conn)
    return f" AND {column}{_IN_SCOPE}"


def dashboard_stats(conn: sqlite3.Connection, in_scope: bool = False) -> dict[str, int]:
    """Kennzahlen. ``in_scope``: Dokumentzahlen nur für den Arbeitsbereich (E-Mails und Scanfehler zählen immer alle)."""
    doc = _scope_clause(conn, in_scope, "id")
    did = f" AND d.id{_IN_SCOPE}" if in_scope else ""
    loc = f" AND document_id{_IN_SCOPE}" if in_scope else ""

    def one(sql: str) -> int:
        return int(conn.execute(sql).fetchone()[0])

    return {
        "documents": one(f"SELECT COUNT(*) FROM documents WHERE 1{doc}"),
        "relevant": one(f"SELECT COUNT(*) FROM documents WHERE classification_status='relevant'{doc}"),
        "to_review": one("SELECT COUNT(*) FROM documents WHERE classification_status IN ('potential','unclassified')"
                         + doc),
        "not_relevant": one(f"SELECT COUNT(*) FROM documents WHERE classification_status='not_relevant'{doc}"),
        "duplicates": one(
            f"SELECT COUNT(*) FROM (SELECT document_id FROM document_locations WHERE 1{loc} "
            "GROUP BY document_id HAVING COUNT(*) > 1)"),
        "no_property": one(
            "SELECT COUNT(*) FROM documents d JOIN document_tax_assignments a ON a.document_id=d.id "
            "JOIN tax_categories c ON c.id=a.category_id "
            f"WHERE c.area='vermietung' AND a.property_id IS NULL{did}"),
        "emails": one("SELECT COUNT(*) FROM emails"),
        "duplicate_emails": one("SELECT COUNT(*) FROM emails WHERE duplicate_of_email_id IS NOT NULL"),
        "errors": one("SELECT COUNT(*) FROM scan_errors"),
    }


@dataclass
class DocumentFilter:
    search: str = ""
    file_type: str = ""
    status: str = ""                 # classification_status
    only_duplicates: bool = False
    extraction_status: str = ""
    document_kind: str = ""
    date_from: str = ""              # Dokumentdatum (ISO)
    date_to: str = ""
    payment_from: str = ""
    payment_to: str = ""
    reviewed: bool | None = None     # True = geprüft, False = ungeprüft
    tax_year: int | None = None
    category_id: int | None = None
    property_id: int | None = None
    only_without_year: bool = False
    only_without_property: bool = False
    # Mögliche Logos und Mailbilder: Bilddatei, kommt nur aus E-Mails, höchstens so groß (KB); None = Filter aus
    mail_images_max_kb: int | None = None
    only_inline: bool = False        # zusätzlich: im Mailtext eingebettet (Content-ID oder inline)
    source: str = ""                 # Herkunft, Schlüssel aus SOURCE_LABELS; leer = alle
    in_scope: bool = False           # nur Dokumente aus den ausgewählten NAS-Ordnern (und E-Mail-Anhänge)


# Herkunft eines Dokuments: Fundorte im NAS und/oder als E-Mail-Anhang (dasselbe Dokument kann an beiden liegen).
# Die Beschriftungen enthalten bewusst keine Zahlen (sonst setzt der Browser die Auswahl zurück).
SOURCE_LABELS = {
    "": "alle",
    "nas": "NAS (auch wenn zusätzlich in E-Mail)",
    "email": "E-Mail (auch wenn zusätzlich im NAS)",
    "only_nas": "nur NAS",
    "only_email": "nur E-Mail",
    "both": "in beiden: NAS und E-Mail",
}
_ON_NAS = "EXISTS (SELECT 1 FROM document_locations sn WHERE sn.document_id=d.id AND sn.location_type='nas')"
_ON_MAIL = ("EXISTS (SELECT 1 FROM document_locations sm WHERE sm.document_id=d.id "
            "AND sm.location_type='email_attachment')")
_SOURCE_SQL = {
    "nas": _ON_NAS,
    "email": _ON_MAIL,
    "only_nas": f"{_ON_NAS} AND NOT {_ON_MAIL}",
    "only_email": f"{_ON_MAIL} AND NOT {_ON_NAS}",
    "both": f"{_ON_NAS} AND {_ON_MAIL}",
}

IMAGE_TYPES = ("png", "jpg", "jpeg", "gif", "bmp", "webp", "tif", "tiff", "svg", "ico")

EXTRACTION_LABELS = {
    "pending": "noch nicht gelesen",
    "done": "Text erkannt",
    "empty": "kein Text erkannt",
    "ocr_unavailable": "OCR nicht verfügbar",
    "unsupported": "Dateityp nicht unterstützt",
    "failed": "Fehler",
    "skipped": "übersprungen (Logo/Mailbild)",
}

KIND_LABELS = {
    "rechnung": "Rechnung", "kontoauszug": "Kontoauszug", "bescheid": "Bescheid", "bescheinigung": "Bescheinigung",
    "abrechnung": "Abrechnung", "mahnung": "Mahnung", "vertrag": "Vertrag", "quittung": "Quittung/Beleg",
    "angebot": "Angebot", "kuendigung": "Kündigung",
}


def _where(f: DocumentFilter) -> tuple[list[str], list[Any]]:
    where, params = ["1=1"], []
    if f.search:
        where.append("(d.file_name LIKE ? OR EXISTS (SELECT 1 FROM document_locations l2 "
                     "WHERE l2.document_id=d.id AND (l2.file_name LIKE ? OR l2.path LIKE ?)))")
        params += [f"%{f.search}%"] * 3
    for col, val in (("d.file_type", f.file_type), ("d.classification_status", f.status),
                     ("d.extraction_status", f.extraction_status), ("d.document_kind", f.document_kind)):
        if val:
            where.append(f"{col}=?")
            params.append(val)
    for col, op, val in (("d.document_date", ">=", f.date_from), ("d.document_date", "<=", f.date_to),
                         ("d.payment_date", ">=", f.payment_from), ("d.payment_date", "<=", f.payment_to)):
        if val:
            where.append(f"{col} {op} ?")
            params.append(val)
    if f.source:
        if f.source not in _SOURCE_SQL:
            raise ValueError(f"Unbekannte Quelle: {f.source!r}")
        where.append(f"({_SOURCE_SQL[f.source]})")
    if f.in_scope:
        where.append("d.id" + _IN_SCOPE)
    if f.reviewed is not None:
        where.append("d.manually_reviewed=?")
        params.append(1 if f.reviewed else 0)
    for col, val in (("tax_year", f.tax_year), ("category_id", f.category_id), ("property_id", f.property_id)):
        if val is not None:
            where.append(f"EXISTS (SELECT 1 FROM document_tax_assignments a WHERE a.document_id=d.id AND a.{col}=?)")
            params.append(val)
    if f.only_without_year:
        where.append("NOT EXISTS (SELECT 1 FROM document_tax_assignments a WHERE a.document_id=d.id "
                     "AND a.tax_year IS NOT NULL)")
    if f.only_without_property:
        where.append("EXISTS (SELECT 1 FROM document_tax_assignments a JOIN tax_categories c ON c.id=a.category_id "
                     "WHERE a.document_id=d.id AND c.area='vermietung' AND a.property_id IS NULL)")
    if f.mail_images_max_kb is not None:
        where.append(f"d.file_type IN ({','.join('?' * len(IMAGE_TYPES))})")
        params += list(IMAGE_TYPES)
        where.append("d.size_bytes <= ?")
        params.append(int(f.mail_images_max_kb) * 1024)
        where.append("EXISTS (SELECT 1 FROM document_locations m WHERE m.document_id=d.id "
                     "AND m.location_type='email_attachment')")
        where.append("NOT EXISTS (SELECT 1 FROM document_locations n WHERE n.document_id=d.id "
                     "AND n.location_type='nas')")
        if f.only_inline:
            where.append("EXISTS (SELECT 1 FROM email_attachments ea WHERE ea.document_id=d.id AND ea.is_inline=1)")
    return where, params


def list_documents(conn: sqlite3.Connection, flt: DocumentFilter | None = None,
                   limit: int | None = None) -> list[dict[str, Any]]:
    """Alle passenden Dokumente, neueste zuerst. Ohne ``limit`` gibt es keine Obergrenze."""
    flt = flt or DocumentFilter()
    if flt.in_scope:
        from . import nasfolders  # erst hier, weil nasfolders selbst dieses Modul benutzt

        nasfolders.refresh_scope_table(conn)
    where, params = _where(flt)
    having = "HAVING COUNT(l.id) > 1" if flt.only_duplicates else ""
    sql = (
        "SELECT d.id, d.file_name, d.file_type, d.size_bytes, d.classification_status, d.extraction_status, "
        "d.document_kind, d.document_date, d.payment_date, d.issuer, d.amount, d.currency, d.manually_reviewed, "
        "COUNT(l.id) AS locations, GROUP_CONCAT(DISTINCT l.location_type) AS sources, d.first_seen_at, "
        "(SELECT MAX(ea.is_inline) FROM email_attachments ea WHERE ea.document_id=d.id) AS inline "
        f"FROM documents d LEFT JOIN document_locations l ON l.document_id=d.id WHERE {' AND '.join(where)} "
        f"GROUP BY d.id {having} ORDER BY d.id DESC")
    if limit is not None:
        return [dict(r) for r in conn.execute(sql + " LIMIT ?", [*params, limit])]
    return [dict(r) for r in conn.execute(sql, params)]


def source_counts(conn: sqlite3.Connection) -> dict[str, int]:
    """Wie viele Dokumente im gesamten Bestand nur im NAS, nur als E-Mail-Anhang oder an beiden Orten liegen."""
    row = conn.execute(
        f"SELECT COALESCE(SUM(n AND NOT m), 0), COALESCE(SUM(m AND NOT n), 0), COALESCE(SUM(n AND m), 0) FROM "
        f"(SELECT {_ON_NAS} AS n, {_ON_MAIL} AS m FROM documents d)").fetchone()
    return {"only_nas": int(row[0]), "only_email": int(row[1]), "both": int(row[2])}


def get_document(conn: sqlite3.Connection, document_id: int) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
    return dict(row) if row else None


def document_kinds(conn: sqlite3.Connection) -> list[str]:
    return [r[0] for r in conn.execute(
        "SELECT DISTINCT document_kind FROM documents WHERE document_kind IS NOT NULL ORDER BY 1")]


def extraction_stats(conn: sqlite3.Connection, in_scope: bool = False) -> dict[str, int]:
    out = {k: 0 for k in EXTRACTION_LABELS}
    clause = _scope_clause(conn, in_scope, "id")
    for r in conn.execute(f"SELECT extraction_status, COUNT(*) AS n FROM documents WHERE 1{clause} GROUP BY 1"):
        out[r["extraction_status"]] = r["n"]
    return out


def list_processing_errors(conn: sqlite3.Connection, limit: int = 500) -> list[dict[str, Any]]:
    sql = ("SELECT e.id, e.run_id, e.document_id, d.file_name, e.stage, e.error_type, e.message, e.created_at "
           "FROM processing_errors e LEFT JOIN documents d ON d.id=e.document_id ORDER BY e.id DESC LIMIT ?")
    return [dict(r) for r in conn.execute(sql, (limit,))]


def list_processing_runs(conn: sqlite3.Connection, limit: int = 20) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT * FROM processing_runs ORDER BY id DESC LIMIT ?", (limit,))]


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


# ------------------------------------------------------------------ Kategorien und Prüfwarteschlange

QUEUE_KINDS = {
    "potential": "Potenziell relevant",
    "abgrenzung": "Steuerliche Behandlung prüfen (Anschaffung, AfA)",
    "open_property": "Immobilie offen",
    "open_year": "Steuerjahr offen",
    "no_text": "Kein Text erkannt",
    "unclassified": "Nicht klassifiziert",
    "not_relevant": "Vermutlich nicht relevant (Stichprobe)",
}

_QUEUE_SQL = {
    "potential": "d.classification_status='potential'",
    "abgrenzung": "d.review_flags LIKE '%abgrenzung%'",
    "open_property": ("EXISTS (SELECT 1 FROM document_tax_assignments a JOIN tax_categories c ON c.id=a.category_id "
                      "WHERE a.document_id=d.id AND c.area='vermietung' AND a.property_id IS NULL)"),
    "open_year": ("d.classification_status IN ('relevant','potential') AND EXISTS (SELECT 1 FROM "
                  "document_tax_assignments a WHERE a.document_id=d.id AND a.tax_year IS NULL)"),
    "no_text": "d.review_flags LIKE '%kein_text%'",
    "unclassified": "d.classification_status='unclassified' AND d.classified_at IS NOT NULL AND d.review_flags IS NULL",
    "not_relevant": "d.classification_status='not_relevant'",
}


def list_categories(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(
        "SELECT id, code, name, area, review_hint, always_review FROM tax_categories ORDER BY area DESC, sort_order, id")]


def queue_counts(conn: sqlite3.Connection, in_scope: bool = False) -> dict[str, int]:
    clause = _scope_clause(conn, in_scope)
    return {k: int(conn.execute(
        f"SELECT COUNT(*) FROM documents d WHERE d.manually_reviewed=0 AND {w}{clause}").fetchone()[0])
            for k, w in _QUEUE_SQL.items()}


def review_queue(conn: sqlite3.Connection, kind: str, limit: int = 200,
                 in_scope: bool = False) -> list[dict[str, Any]]:
    """Noch nicht manuell geprüfte Dokumente der gewählten Warteschlange, die ältesten zuerst."""
    if kind not in _QUEUE_SQL:
        return []
    sql = ("SELECT d.id, d.file_name, d.classification_status, d.review_flags, d.document_date, d.issuer, "
           "d.document_kind FROM documents d "
           f"WHERE d.manually_reviewed=0 AND {_QUEUE_SQL[kind]}{_scope_clause(conn, in_scope)} ORDER BY d.id LIMIT ?")
    return [dict(r) for r in conn.execute(sql, (limit,))]


def tax_year_options(conn: sqlite3.Connection) -> list[int]:
    return [r[0] for r in conn.execute("SELECT year FROM tax_years ORDER BY year DESC")]
