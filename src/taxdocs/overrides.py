"""Manuelle Korrekturen an erkannten Metadaten. Sie haben Vorrang und überstehen jede erneute Extraktion."""

from __future__ import annotations

import json
import sqlite3
from datetime import date

EDITABLE_FIELDS = (
    "document_date", "invoice_date", "service_period_start", "service_period_end", "payment_date",
    "issuer", "recipient", "invoice_number", "amount", "currency", "document_kind",
)
DATE_FIELDS = {"document_date", "invoice_date", "service_period_start", "service_period_end", "payment_date"}


class InvalidValue(ValueError):
    """Eingabe passt nicht zum Feld."""


def normalize(field: str, value: str | float | None) -> str | float | None:
    if field not in EDITABLE_FIELDS:
        raise InvalidValue(f"Feld „{field}“ ist nicht korrigierbar")
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if field in DATE_FIELDS:
        s = str(value).strip()
        try:
            return date.fromisoformat(s).isoformat()
        except ValueError:
            from .extraction.metadata import parse_date

            d = parse_date(s)
            if not d:
                raise InvalidValue("Datum bitte als TT.MM.JJJJ oder JJJJ-MM-TT eingeben") from None
            return d.isoformat()
    if field == "amount":
        from .extraction.metadata import parse_amount

        v = float(value) if isinstance(value, int | float) else parse_amount(str(value))
        if v is None:
            raise InvalidValue("Betrag bitte als Zahl eingeben, z. B. 1.234,56")
        return round(v, 2)
    if field == "currency":
        return str(value).strip().upper()[:3]
    return str(value).strip()


def _provenance(conn: sqlite3.Connection, document_id: int) -> dict[str, str]:
    row = conn.execute("SELECT metadata_json FROM documents WHERE id=?", (document_id,)).fetchone()
    try:
        return json.loads(row["metadata_json"]) if row and row["metadata_json"] else {}
    except json.JSONDecodeError:
        return {}


def set_override(conn: sqlite3.Connection, document_id: int, field: str, value: str | float | None) -> None:
    """Speichert eine manuelle Eingabe. ``None`` bedeutet: Feld bewusst leer (auch das ist manuell)."""
    norm = normalize(field, value)
    conn.execute(
        "INSERT INTO document_overrides(document_id, field, value) VALUES (?,?,?) "
        "ON CONFLICT(document_id, field) DO UPDATE SET value=excluded.value, created_at=datetime('now')",
        (document_id, field, None if norm is None else str(norm)))
    conn.execute(f"UPDATE documents SET {field}=? WHERE id=?", (norm, document_id))
    prov = _provenance(conn, document_id)
    prov[field] = "manuell"
    conn.execute("UPDATE documents SET metadata_json=? WHERE id=?", (json.dumps(prov, ensure_ascii=False), document_id))
    conn.commit()


def clear_override(conn: sqlite3.Connection, document_id: int, field: str) -> None:
    """Hebt die manuelle Eingabe auf; der erkannte Wert kehrt mit der nächsten Extraktion zurück."""
    conn.execute("DELETE FROM document_overrides WHERE document_id=? AND field=?", (document_id, field))
    prov = _provenance(conn, document_id)
    if prov.get(field) == "manuell":
        prov.pop(field)
    conn.execute("UPDATE documents SET metadata_json=? WHERE id=?", (json.dumps(prov, ensure_ascii=False), document_id))
    conn.commit()


def get_overrides(conn: sqlite3.Connection, document_id: int) -> dict[str, str | None]:
    return {r["field"]: r["value"] for r in conn.execute(
        "SELECT field, value FROM document_overrides WHERE document_id=?", (document_id,))}


def apply_overrides(conn: sqlite3.Connection, document_id: int) -> None:
    """Legt gespeicherte Korrekturen über die frisch erkannten Werte (ohne zu committen)."""
    ov = get_overrides(conn, document_id)
    if not ov:
        return
    prov = _provenance(conn, document_id)
    for field, raw in ov.items():
        if field not in EDITABLE_FIELDS:
            continue
        val: str | float | None = raw
        if field == "amount" and raw is not None:
            val = float(raw)
        conn.execute(f"UPDATE documents SET {field}=? WHERE id=?", (val, document_id))
        prov[field] = "manuell"
    conn.execute("UPDATE documents SET metadata_json=? WHERE id=?", (json.dumps(prov, ensure_ascii=False), document_id))
