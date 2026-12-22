"""Immobilien: Stammdaten, Erkennungsmerkmale und regelbasierte Zuordnung mit Mehrdeutigkeitsprüfung."""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field

from .text import compact_id, fold, normalize_street

KEY_TYPES = {
    "address": ("Adresse (Straße und Hausnummer)", 0.85),
    "plz_ort": ("PLZ und Ort", 0.4),
    "customer_no": ("Kundennummer", 0.9),
    "contract_no": ("Vertrags-/Objektnummer", 0.9),
    "iban": ("Kontoverbindung (IBAN)", 0.75),
    "issuer": ("Rechnungsaussteller / Hausverwaltung", 0.35),
    "keyword": ("Stichwort (z. B. Objektname)", 0.6),
    "path": ("Ordnername im Ablagepfad", 0.5),
}
STRONG = 0.8              # ab dieser Stärke gilt ein Merkmal als belastbar
WEAK_CAP = 0.75           # ohne belastbares Merkmal wird die Sicherheit hierauf gedeckelt
MAX_CONF = 0.95
ISSUER_CAP = 0.45


@dataclass
class PropertyKey:
    id: int
    property_id: int
    key_type: str
    value: str
    strength: float


@dataclass
class PropertyMatch:
    property_id: int
    confidence: float
    evidence: list[str] = field(default_factory=list)
    strong: bool = False


@dataclass
class PropertyDecision:
    property_id: int | None = None
    confidence: float = 0.0
    ambiguous: bool = False
    candidates: list[PropertyMatch] = field(default_factory=list)


@dataclass
class PropertyHaystack:
    """Gefaltete Textbereiche eines Dokuments, in denen Merkmale gesucht werden."""
    text: str = ""
    names: str = ""
    paths: str = ""
    sender: str = ""
    subject: str = ""
    issuer: str = ""
    text_compact: str = ""

    @property
    def free(self) -> str:
        return " ".join(x for x in (self.text, self.names, self.subject) if x)


# ------------------------------------------------------------------ Verwaltung


def create_property(conn: sqlite3.Connection, name: str, address: str = "", notes: str = "") -> int:
    name = name.strip()
    if not name:
        raise ValueError("Bitte eine interne Bezeichnung angeben")
    cur = conn.execute("INSERT INTO properties(name, address, notes) VALUES (?,?,?)",
                       (name, address.strip() or None, notes.strip() or None))
    conn.commit()
    return int(cur.lastrowid)


def update_property(conn: sqlite3.Connection, pid: int, name: str, address: str, notes: str, active: bool) -> None:
    if not name.strip():
        raise ValueError("Bitte eine interne Bezeichnung angeben")
    conn.execute("UPDATE properties SET name=?, address=?, notes=?, active=? WHERE id=?",
                 (name.strip(), address.strip() or None, notes.strip() or None, int(active), pid))
    conn.commit()


def delete_property(conn: sqlite3.Connection, pid: int) -> bool:
    """Löschen nur, wenn nichts zugeordnet ist (sonst deaktivieren)."""
    used = conn.execute("SELECT COUNT(*) FROM document_tax_assignments WHERE property_id=?", (pid,)).fetchone()[0]
    if used:
        return False
    conn.execute("DELETE FROM properties WHERE id=?", (pid,))
    conn.commit()
    return True


def list_properties(conn: sqlite3.Connection, only_active: bool = False) -> list[dict]:
    sql = ("SELECT p.id, p.name, p.address, p.notes, p.active, "
           "(SELECT COUNT(*) FROM property_keys k WHERE k.property_id=p.id) AS keys, "
           "(SELECT COUNT(DISTINCT document_id) FROM document_tax_assignments a WHERE a.property_id=p.id) AS documents "
           "FROM properties p" + (" WHERE p.active=1" if only_active else "") + " ORDER BY p.name")
    return [dict(r) for r in conn.execute(sql)]


def add_key(conn: sqlite3.Connection, pid: int, key_type: str, value: str, strength: float | None = None) -> None:
    if key_type not in KEY_TYPES:
        raise ValueError("Unbekannte Merkmalsart")
    value = value.strip()
    if not value:
        raise ValueError("Der Wert darf nicht leer sein")
    if key_type in ("customer_no", "contract_no", "iban") and len(compact_id(value)) < 4:
        raise ValueError("Nummern müssen mindestens 4 Zeichen haben (sonst Fehltreffer)")
    if key_type == "address" and not re.search(r"\d", value):
        raise ValueError("Bitte Straße mit Hausnummer angeben (z. B. „Beispielweg 12“)")
    s = KEY_TYPES[key_type][1] if strength is None else strength
    conn.execute("INSERT OR REPLACE INTO property_keys(property_id, key_type, value, strength, enabled) "
                 "VALUES (?,?,?,?,1)", (pid, key_type, value, max(0.05, min(s, 0.95))))
    conn.commit()


def remove_key(conn: sqlite3.Connection, key_id: int) -> None:
    conn.execute("DELETE FROM property_keys WHERE id=?", (key_id,))
    conn.commit()


def list_keys(conn: sqlite3.Connection, pid: int | None = None, only_enabled: bool = False) -> list[PropertyKey]:
    where, params = [], []
    if pid is not None:
        where.append("property_id=?")
        params.append(pid)
    if only_enabled:
        where.append("enabled=1 AND property_id IN (SELECT id FROM properties WHERE active=1)")
    sql = "SELECT id, property_id, key_type, value, strength FROM property_keys" \
          + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id"
    return [PropertyKey(r["id"], r["property_id"], r["key_type"], r["value"], float(r["strength"]))
            for r in conn.execute(sql, params)]


# ------------------------------------------------------------------ Zuordnung


def _address_regex(value: str) -> re.Pattern[str] | None:
    """Straße + Hausnummer, tolerant gegenüber Schreibweise (Str./Straße, Leerzeichen, Zusatz a/b)."""
    norm = normalize_street(value)
    m = re.match(r"^(?P<street>.+?)\s*(?P<no>\d+\s?[a-z]?)(?:\s|$)", norm)
    if not m:
        return None
    street = re.escape(m["street"].strip()).replace(r"\ ", r"\s?")
    number = re.escape(re.sub(r"\s", "", m["no"]))
    return re.compile(r"(?<![a-z0-9])" + street + r"\s?" + number + r"(?![0-9])")


def _norm_for_address(hay: PropertyHaystack) -> str:
    return normalize_street(" ".join((hay.text, hay.names, hay.subject)))


def key_matches(key: PropertyKey, hay: PropertyHaystack, street_text: str) -> str | None:
    """Gibt eine kurze Begründung zurück, wenn das Merkmal im Dokument vorkommt."""
    v = key.value
    t = key.key_type
    if t == "address":
        rx = _address_regex(v)
        return f"Adresse „{v}“" if rx and rx.search(street_text) else None
    if t == "plz_ort":
        needle = normalize_street(v)
        return f"PLZ/Ort „{v}“" if needle and needle in street_text else None
    if t in ("customer_no", "contract_no", "iban"):
        needle = compact_id(v)
        if len(needle) < 4:
            return None
        label = {"customer_no": "Kundennummer", "contract_no": "Vertragsnummer", "iban": "IBAN"}[t]
        return f"{label} {v}" if needle in hay.text_compact.replace(" ", "") else None
    if t == "issuer":
        needle = fold(v)
        if needle and (needle in hay.issuer or needle in hay.sender or needle in hay.names
                       or needle in hay.text[:1500]):
            return f"Aussteller „{v}“"
        return None
    if t == "keyword":
        needle = fold(v)
        return f"Stichwort „{v}“" if needle and needle in hay.free else None
    if t == "path":
        needle = fold(v)
        return f"Ordner „{v}“" if needle and needle in hay.paths else None
    return None


def match_properties(keys: list[PropertyKey], hay: PropertyHaystack) -> list[PropertyMatch]:
    street_text = _norm_for_address(hay)
    by_prop: dict[int, PropertyMatch] = {}
    parts: dict[int, list[tuple[str, float]]] = {}
    for k in keys:
        why = key_matches(k, hay, street_text)
        if why:
            parts.setdefault(k.property_id, []).append((why, k.strength))
    for pid, hits in parts.items():
        m = PropertyMatch(pid, 0.0)
        issuer_prod = 1.0
        prod = 1.0
        for why, strength in hits:
            m.evidence.append(why)
            if why.startswith("Aussteller"):
                issuer_prod *= (1 - strength)
            else:
                prod *= (1 - strength)
            if strength >= STRONG:
                m.strong = True
        issuer_part = min(1 - issuer_prod, ISSUER_CAP)     # Aussteller allein sagt wenig (verwaltet oft mehrere Objekte)
        conf = 1 - prod * (1 - issuer_part)
        conf = min(conf, MAX_CONF)
        if not m.strong:
            conf = min(conf, WEAK_CAP)
        m.confidence = round(conf, 3)
        by_prop[pid] = m
    return sorted(by_prop.values(), key=lambda m: m.confidence, reverse=True)


def decide_property(matches: list[PropertyMatch], minimum: float, margin: float) -> PropertyDecision:
    """Eine Immobilie wird nur gesetzt, wenn die Sicherheit reicht und kein zweiter Kandidat gleich nah liegt."""
    d = PropertyDecision(candidates=matches[:4])
    if not matches:
        return d
    best = matches[0]
    second = matches[1] if len(matches) > 1 else None
    if second and second.confidence >= minimum and best.confidence - second.confidence < margin:
        d.ambiguous = True
        d.confidence = round(best.confidence * 0.5, 3)
        return d
    if best.confidence >= minimum:
        d.property_id, d.confidence = best.property_id, best.confidence
    else:
        d.confidence = best.confidence
    return d
