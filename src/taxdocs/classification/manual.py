"""Manuelle Korrekturen. Jede manuelle Änderung gilt als „geprüft“; automatische Läufe fassen das Dokument dann nie
wieder an. Die Historie behält den vorherigen Stand."""

from __future__ import annotations

import json
import sqlite3
from typing import Any

from . import engine
from . import flags as fl

STATUSES = ("relevant", "potential", "not_relevant", "unclassified")
SOURCE_LABELS = {"auto": "automatisch", "manual": "manuell"}


class ManualError(ValueError):
    """Eingabe nicht zulässig."""


def _categories(conn: sqlite3.Connection) -> dict[int, dict]:
    return engine._categories(conn)


def get_assignments(conn: sqlite3.Connection, document_id: int) -> list[dict[str, Any]]:
    sql = ("SELECT a.id, a.tax_year, a.category_id, a.property_id, a.source, a.note, a.category_confidence, "
           "a.property_confidence, a.year_basis, a.year_confidence, c.code AS category_code, c.name AS category_name, "
           "c.area, c.review_hint, c.always_review, p.name AS property_name FROM document_tax_assignments a "
           "LEFT JOIN tax_categories c ON c.id=a.category_id LEFT JOIN properties p ON p.id=a.property_id "
           "WHERE a.document_id=? ORDER BY a.tax_year IS NULL, a.tax_year, a.id")
    return [dict(r) for r in conn.execute(sql, (document_id,))]


def _validate_rows(rows: list[dict], categories: dict[int, dict]) -> list[dict]:
    out, seen = [], set()
    for r in rows:
        cid = r.get("category_id")
        if cid not in categories:
            raise ManualError("Bitte für jede Zeile eine Kategorie wählen")
        year = r.get("tax_year")
        if year is not None:
            try:
                year = int(year)
            except (TypeError, ValueError):
                raise ManualError("Steuerjahr bitte als vierstellige Zahl angeben") from None
            if not 1980 <= year <= 2060:
                raise ManualError("Steuerjahr außerhalb des zulässigen Bereichs (1980–2060)")
        key = (cid, year, r.get("property_id"))
        if key in seen:
            continue
        seen.add(key)
        out.append({"category_id": cid, "tax_year": year, "property_id": r.get("property_id"),
                    "note": (r.get("note") or None)})
    return out


def _state(conn: sqlite3.Connection, document_id: int) -> dict:
    d = conn.execute("SELECT classification_status, manually_reviewed, internal_comment FROM documents WHERE id=?",
                     (document_id,)).fetchone()
    return {"status": d["classification_status"], "reviewed": bool(d["manually_reviewed"]),
            "rows": [{k: r[k] for k in ("category_code", "tax_year", "property_name", "source")}
                     for r in get_assignments(conn, document_id)]}


def save_manual(conn: sqlite3.Connection, document_id: int, status: str, rows: list[dict],
                comment: str | None = None, reason: str = "Manuell geprüft", commit: bool = True) -> None:
    """Speichert eine manuelle Einstufung. ``commit=False`` nur für Sammelaktionen, die selbst einmal abschließen."""
    if status not in STATUSES:
        raise ManualError("Unbekannte Einstufung")
    categories = _categories(conn)
    if conn.execute("SELECT 1 FROM documents WHERE id=?", (document_id,)).fetchone() is None:
        raise ManualError("Dokument nicht gefunden")
    clean = _validate_rows(rows, categories) if status in ("relevant", "potential") else []
    if status in ("relevant", "potential") and not clean:
        raise ManualError("Für „relevant“ bzw. „potenziell relevant“ wird mindestens eine Kategorie benötigt")
    before = _state(conn, document_id)
    conn.execute("DELETE FROM document_tax_assignments WHERE document_id=?", (document_id,))
    for r in clean:
        if r["tax_year"] is not None:
            conn.execute("INSERT OR IGNORE INTO tax_years(year) VALUES (?)", (r["tax_year"],))
        conn.execute(
            "INSERT INTO document_tax_assignments(document_id, tax_year, category_id, property_id, source, note, "
            "updated_at) VALUES (?,?,?,?, 'manual', ?, datetime('now'))",
            (document_id, r["tax_year"], r["category_id"], r["property_id"], r["note"]))
    ex = conn.execute("SELECT extraction_status FROM documents WHERE id=?", (document_id,)).fetchone()[0]
    flags = fl.compute_flags(status, clean, categories, ex, reviewed=True)
    conn.execute("UPDATE documents SET classification_status=?, manually_reviewed=1, review_flags=?, "
                 "internal_comment=COALESCE(?, internal_comment), classified_at=COALESCE(classified_at, datetime('now')) "
                 "WHERE id=?", (status, fl.join_flags(flags), comment, document_id))
    first = clean[0]["category_id"] if clean else None
    conn.execute(
        "INSERT INTO classification_history(document_id, status, category_id, rule_id, reason, confidence, source, "
        "details_json) VALUES (?,?,?,NULL,?,NULL,'manual',?)",
        (document_id, status, first, reason,
         json.dumps({"sig": [status, first, None, [r["tax_year"] for r in clean], flags], "before": before,
                     "rows": [{"category": categories[r["category_id"]]["code"], "year": r["tax_year"],
                               "property_id": r["property_id"]} for r in clean]}, ensure_ascii=False)))
    if commit:
        conn.commit()


def set_comment(conn: sqlite3.Connection, document_id: int, comment: str) -> None:
    """Ein Kommentar allein ändert Einstufung und Prüfstatus nicht."""
    conn.execute("UPDATE documents SET internal_comment=? WHERE id=?", (comment.strip() or None, document_id))
    conn.commit()


def _current_rows(conn: sqlite3.Connection, document_id: int) -> list[dict]:
    return [{"category_id": a["category_id"], "tax_year": a["tax_year"], "property_id": a["property_id"],
             "note": a["note"]} for a in get_assignments(conn, document_id) if a["category_id"]]


def accept_suggestion(conn: sqlite3.Connection, document_id: int, commit: bool = True) -> None:
    rows = _current_rows(conn, document_id)
    if not rows:
        raise ManualError("Für dieses Dokument gibt es keinen Vorschlag zum Übernehmen")
    save_manual(conn, document_id, "relevant", rows, reason="Vorschlag übernommen und als relevant bestätigt",
                commit=commit)


def mark_not_relevant(conn: sqlite3.Connection, document_id: int, reason: str = "Manuell als nicht relevant markiert",
                      commit: bool = True) -> None:
    save_manual(conn, document_id, "not_relevant", [], reason=reason, commit=commit)


def reset_to_auto(conn: sqlite3.Connection, document_id: int) -> str | None:
    """Verwirft manuelle Zuordnungen und stuft das Dokument neu automatisch ein."""
    before = _state(conn, document_id)
    conn.execute("DELETE FROM document_tax_assignments WHERE document_id=?", (document_id,))
    conn.execute("UPDATE documents SET manually_reviewed=0, classification_status='unclassified', review_flags=NULL "
                 "WHERE id=?", (document_id,))
    conn.execute(
        "INSERT INTO classification_history(document_id, status, reason, source, details_json) VALUES "
        "(?, 'unclassified', 'Zurückgesetzt auf automatische Einstufung', 'manual', ?)",
        (document_id, json.dumps({"sig": ["reset"], "before": before}, ensure_ascii=False)))
    conn.commit()
    return engine.classify_one(conn, document_id)


# ------------------------------------------------------------------ mehrere Dokumente


def _bulk(conn: sqlite3.Connection, ids: list[int], one) -> tuple[int, int]:  # noqa: ANN001
    """Führt ``one(document_id)`` für alle Dokumente in **einer** Transaktion aus (bei Tausenden Dokumenten sonst sehr
    langsam). ``ManualError`` überspringt das Dokument; ein anderer Fehler macht alles rückgängig."""
    ok = skipped = 0
    try:
        for i in ids:
            try:
                one(i)
                ok += 1
            except ManualError:
                skipped += 1
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    return ok, skipped


def bulk_accept(conn: sqlite3.Connection, ids: list[int]) -> tuple[int, int]:
    return _bulk(conn, ids, lambda i: accept_suggestion(conn, i, commit=False))


def bulk_mark_not_relevant(conn: sqlite3.Connection, ids: list[int]) -> int:
    ok, _ = _bulk(conn, ids, lambda i: mark_not_relevant(conn, i, commit=False))
    return ok


def bulk_reset_to_auto(conn: sqlite3.Connection, ids: list[int]) -> int:
    """Macht manuelle Einstufungen rückgängig; die Dokumente werden automatisch neu eingestuft."""
    for i in ids:
        reset_to_auto(conn, i)
    return len(ids)


def bulk_assign(conn: sqlite3.Connection, ids: list[int], status: str, category_id: int | None,
                tax_year: int | str | None = None, property_id: int | None = None,
                mode: str = "replace") -> tuple[int, int]:
    """Ordnet alle Dokumente einer Kategorie (mit Steuerjahr und ggf. Immobilie) zu.

    ``mode='replace'`` ersetzt die bisherigen Zuordnungen, ``'add'`` ergänzt sie. Der Stand vorher bleibt in der
    Historie. Rückgabe: (zugeordnet, übersprungen)."""
    if status not in ("relevant", "potential"):
        raise ManualError("Zuordnen ist nur als „relevant“ oder „potenziell relevant“ möglich")
    if mode not in ("replace", "add"):
        raise ManualError("Unbekannter Modus")
    categories = _categories(conn)
    if category_id not in categories:
        raise ManualError("Bitte eine Kategorie wählen")
    if property_id is not None and categories[category_id]["area"] != "vermietung":
        raise ManualError("Eine Immobilie kann nur bei Vermietungs-Kategorien gesetzt werden")
    year = tax_year if tax_year not in ("", None) else None
    new_row = _validate_rows([{"category_id": category_id, "tax_year": year, "property_id": property_id}],
                             categories)[0]
    reason = f"Sammelaktion: {categories[category_id]['name']}" + (f" {new_row['tax_year']}" if new_row["tax_year"] else "")

    def one(i: int) -> None:
        rows = [new_row] if mode == "replace" else [*_current_rows(conn, i), new_row]
        save_manual(conn, i, status, rows, reason=reason, commit=False)

    return _bulk(conn, ids, one)


def bulk_set_property(conn: sqlite3.Connection, ids: list[int], property_id: int) -> tuple[int, int]:
    """Setzt die Immobilie bei allen Vermietungs-Zuordnungen; Dokumente ohne solche Zeilen werden übersprungen."""
    cats = _categories(conn)

    def one(i: int) -> None:
        rows = _current_rows(conn, i)
        if not any(cats[r["category_id"]]["area"] == "vermietung" for r in rows):
            raise ManualError("keine Vermietungs-Kategorie")
        for r in rows:
            if cats[r["category_id"]]["area"] == "vermietung":
                r["property_id"] = property_id
        status = conn.execute("SELECT classification_status FROM documents WHERE id=?", (i,)).fetchone()[0]
        save_manual(conn, i, status if status in ("relevant", "potential") else "potential", rows,
                    reason="Immobilie manuell zugeordnet", commit=False)

    return _bulk(conn, ids, one)


def bulk_set_year(conn: sqlite3.Connection, ids: list[int], year: int) -> tuple[int, int]:
    def one(i: int) -> None:
        rows = _current_rows(conn, i)
        if not rows:
            raise ManualError("keine Zuordnung")
        merged = {(r["category_id"], r["property_id"]): {**r, "tax_year": year} for r in rows}
        status = conn.execute("SELECT classification_status FROM documents WHERE id=?", (i,)).fetchone()[0]
        save_manual(conn, i, status if status in ("relevant", "potential") else "potential", list(merged.values()),
                    reason=f"Steuerjahr manuell auf {year} gesetzt", commit=False)

    return _bulk(conn, ids, one)


# ------------------------------------------------------------------ Historie


def history(conn: sqlite3.Connection, document_id: int) -> list[dict[str, Any]]:
    sql = ("SELECT h.id, h.created_at, h.status, h.source, h.confidence, h.reason, c.name AS category_name, "
           "r.name AS rule_name, h.details_json FROM classification_history h "
           "LEFT JOIN tax_categories c ON c.id=h.category_id LEFT JOIN classification_rules r ON r.id=h.rule_id "
           "WHERE h.document_id=? ORDER BY h.id DESC")
    return [dict(r) for r in conn.execute(sql, (document_id,))]
