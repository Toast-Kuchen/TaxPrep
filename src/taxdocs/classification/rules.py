"""Regeln: Standardregeln synchronisieren, laden, verwalten und auf ein Dokument anwenden."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .text import fold

DEFAULTS_FILE = Path(__file__).with_name("default_rules.json")
PATTERN_TYPES = ("keyword", "word", "regex")
SCOPES = ("any", "text", "filename", "path", "sender", "subject", "issuer")
SCOPE_LABELS = {"any": "überall", "text": "Dokumenttext", "filename": "Dateiname", "path": "Ordnerpfad",
                "sender": "E-Mail-Absender", "subject": "E-Mail-Betreff", "issuer": "erkannter Aussteller"}
TYPE_LABELS = {"keyword": "Stichwort (Teilwort)", "word": "Wortanfang", "regex": "Regulärer Ausdruck"}
HEAD_CHARS = 800          # Treffer in den ersten Zeichen des Textes (Titel/Briefkopf) zählen voll
BODY_FACTOR = 0.6         # Treffer nur weiter hinten im Text zählen mit diesem Faktor


class InvalidRule(ValueError):
    """Regeldefinition ist nicht gültig."""


@dataclass
class Rule:
    id: int
    key: str | None
    name: str
    category_id: int | None
    category_code: str | None
    ptype: str
    pattern: str
    scope: str
    weight: float
    effect: str
    enabled: bool
    origin: str
    note: str | None = None


@dataclass
class Hit:
    rule: Rule
    effective: float
    matched: str          # welche Alternative / welcher Treffer
    where: str            # Dateiname, Dokumenttext, …
    in_head: bool = True


# ------------------------------------------------------------------ Standardregeln


def load_default_definitions() -> list[dict]:
    data = json.loads(DEFAULTS_FILE.read_text(encoding="utf-8"))
    return data["rules"]


def sync_default_rules(conn: sqlite3.Connection) -> dict[str, int]:
    """Legt Standardregeln an bzw. aktualisiert unveränderte. Eigene und geänderte Regeln bleiben unberührt."""
    cats = {r["code"]: r["id"] for r in conn.execute("SELECT id, code FROM tax_categories")}
    added = updated = 0
    for d in load_default_definitions():
        cat_id = cats.get(d["category"]) if d.get("category") else None
        row = conn.execute("SELECT id, user_modified, origin FROM classification_rules WHERE rule_key=?",
                           (d["key"],)).fetchone()
        values = (d["name"], cat_id, d["type"], d["pattern"], d["weight"], d.get("scope", "any"),
                  d.get("effect", "category"), d.get("note"))
        if row is None:
            conn.execute(
                "INSERT INTO classification_rules(name, category_id, pattern_type, pattern, weight, scope, effect, "
                "note, rule_key, origin, enabled) VALUES (?,?,?,?,?,?,?,?,?, 'default', 1)", (*values, d["key"]))
            added += 1
        elif not row["user_modified"] and row["origin"] == "default":
            conn.execute(
                "UPDATE classification_rules SET name=?, category_id=?, pattern_type=?, pattern=?, weight=?, scope=?, "
                "effect=?, note=? WHERE id=?", (*values, row["id"]))
            updated += 1
    conn.commit()
    return {"added": added, "updated": updated}


# ------------------------------------------------------------------ Laden und Prüfen


def validate(ptype: str, pattern: str, scope: str, weight: float, effect: str, category_id: int | None) -> None:
    if ptype not in PATTERN_TYPES:
        raise InvalidRule("Unbekannte Musterart")
    if scope not in SCOPES:
        raise InvalidRule("Unbekannter Suchbereich")
    if not pattern.strip():
        raise InvalidRule("Das Muster darf nicht leer sein")
    if not 0 < weight <= 1:
        raise InvalidRule("Das Gewicht muss größer 0 und höchstens 1 sein")
    if effect not in ("category", "not_relevant"):
        raise InvalidRule("Unbekannte Wirkung")
    if effect == "category" and category_id is None:
        raise InvalidRule("Für eine Kategorie-Regel muss eine Kategorie gewählt sein")
    if ptype == "regex":
        try:
            re.compile(pattern, re.IGNORECASE)
        except re.error as exc:
            raise InvalidRule(f"Regulärer Ausdruck ungültig: {exc}") from None
    elif ptype in ("keyword", "word") and not [a for a in pattern.split("|") if a.strip()]:
        raise InvalidRule("Das Muster darf nicht leer sein")


def load_rules(conn: sqlite3.Connection, only_enabled: bool = True) -> list[Rule]:
    sql = ("SELECT r.id, r.rule_key, r.name, r.category_id, c.code AS category_code, r.pattern_type, r.pattern, "
           "r.scope, r.weight, r.effect, r.enabled, r.origin, r.note FROM classification_rules r "
           "LEFT JOIN tax_categories c ON c.id=r.category_id" + (" WHERE r.enabled=1" if only_enabled else "")
           + " ORDER BY r.id")
    return [Rule(r["id"], r["rule_key"], r["name"], r["category_id"], r["category_code"], r["pattern_type"],
                 r["pattern"], r["scope"], float(r["weight"]), r["effect"], bool(r["enabled"]), r["origin"], r["note"])
            for r in conn.execute(sql)]


def save_rule(conn: sqlite3.Connection, *, rule_id: int | None, name: str, category_id: int | None, ptype: str,
              pattern: str, scope: str, weight: float, effect: str, note: str | None = None,
              enabled: bool = True) -> int:
    """Legt eine eigene Regel an oder ändert eine vorhandene (Standardregeln gelten danach als angepasst)."""
    validate(ptype, pattern, scope, weight, effect, category_id)
    cat = category_id if effect == "category" else None
    if rule_id is None:
        cur = conn.execute(
            "INSERT INTO classification_rules(name, category_id, pattern_type, pattern, weight, scope, effect, note, "
            "origin, enabled) VALUES (?,?,?,?,?,?,?,?, 'user', ?)",
            (name.strip() or pattern[:40], cat, ptype, pattern.strip(), weight, scope, effect, note, int(enabled)))
        conn.commit()
        return int(cur.lastrowid)
    conn.execute(
        "UPDATE classification_rules SET name=?, category_id=?, pattern_type=?, pattern=?, weight=?, scope=?, "
        "effect=?, note=?, enabled=?, user_modified=1 WHERE id=?",
        (name.strip() or pattern[:40], cat, ptype, pattern.strip(), weight, scope, effect, note, int(enabled), rule_id))
    conn.commit()
    return rule_id


def set_enabled(conn: sqlite3.Connection, rule_id: int, enabled: bool) -> None:
    conn.execute("UPDATE classification_rules SET enabled=? WHERE id=?", (int(enabled), rule_id))
    conn.commit()


def delete_rule(conn: sqlite3.Connection, rule_id: int) -> bool:
    """Eigene Regeln lassen sich löschen; Standardregeln nur deaktivieren (sie kämen sonst beim Start zurück)."""
    row = conn.execute("SELECT origin FROM classification_rules WHERE id=?", (rule_id,)).fetchone()
    if row is None or row["origin"] == "default":
        return False
    conn.execute("UPDATE classification_history SET rule_id=NULL WHERE rule_id=?", (rule_id,))
    conn.execute("DELETE FROM classification_rules WHERE id=?", (rule_id,))
    conn.commit()
    return True


def reset_default_rule(conn: sqlite3.Connection, rule_id: int) -> None:
    """Setzt eine angepasste Standardregel auf den Auslieferungsstand zurück."""
    conn.execute("UPDATE classification_rules SET user_modified=0 WHERE id=? AND origin='default'", (rule_id,))
    conn.commit()
    sync_default_rules(conn)


# ------------------------------------------------------------------ Anwenden


@lru_cache(maxsize=2048)
def _compiled(ptype: str, pattern: str) -> tuple:
    """Vorbereitete Muster: Alternativen (gefaltet) bzw. kompilierter Regex."""
    if ptype == "regex":
        return (re.compile(pattern, re.IGNORECASE),)
    alts = [fold(a) for a in pattern.split("|") if a.strip()]
    if ptype == "word":
        return tuple(re.compile(r"(?<![a-z0-9])" + re.escape(a)) for a in alts)
    return tuple(alts)


def match_text(rule: Rule, text: str) -> tuple[str, int] | None:
    """Gibt (Treffer, Position) zurück oder ``None``. ``text`` muss gefaltet sein (Regex: Rohtext in Kleinschreibung)."""
    if not text:
        return None
    comp = _compiled(rule.ptype, rule.pattern)
    if rule.ptype == "regex":
        m = comp[0].search(text)
        return (m.group(0)[:60], m.start()) if m else None
    for alt in comp:
        if rule.ptype == "word":
            m = alt.search(text)
            if m:
                return m.group(0), m.start()
        else:
            pos = text.find(alt)
            if pos >= 0:
                return alt, pos
    return None
