"""Einstellungen mit Standardwerten (Tabelle ``application_settings``)."""

from __future__ import annotations

import sqlite3

from . import repository as repo

DEFAULTS: dict[str, str] = {
    # Textextraktion
    "ocr.languages": "deu+eng",
    "ocr.dpi": "300",
    "ocr.max_pages": "60",
    "extract.max_file_mb": "300",
    # Logos und Mailbilder: Bild, das nur aus E-Mails stammt und klein (oder im Mailtext eingebettet) ist
    "mailimg.skip_ocr": "1",         # Texterkennung für solche Bilder überspringen
    "mailimg.auto": "1",             # ohne eigenen steuerlichen Hinweis vorläufig „vermutlich nicht relevant“
    "mailimg.small_kb": "50",        # kleine Bilder bis zu dieser Größe
    "mailimg.inline_kb": "300",      # im Mailtext eingebettete Bilder bis zu dieser Größe
    # NAS-Ordnerauswahl: Lesen und Einstufen nur für Dokumente aus ausgewählten Ordnern (E-Mail-Anhänge zählen immer)
    "nas.scope_limit": "1",
    # Klassifizierung (Phase 3)
    "cls.threshold_relevant": "0.75",
    "cls.threshold_potential": "0.35",
    "cls.margin": "0.15",
    "cls.threshold_not_relevant": "0.7",
    "cls.property_min": "0.5",
    "cls.property_high": "0.8",
    "cls.property_margin": "0.15",
    "cls.year_min": "0.4",
}


def get(conn: sqlite3.Connection, key: str) -> str:
    return repo.get_setting(conn, key, DEFAULTS.get(key, ""))


def get_float(conn: sqlite3.Connection, key: str) -> float:
    try:
        return float(get(conn, key).replace(",", "."))
    except ValueError:
        return float(DEFAULTS[key])


def get_int(conn: sqlite3.Connection, key: str) -> int:
    try:
        return int(float(get(conn, key)))
    except ValueError:
        return int(DEFAULTS[key])


def get_bool(conn: sqlite3.Connection, key: str) -> bool:
    return get(conn, key).strip().lower() in ("1", "true", "ja", "yes")


def set_value(conn: sqlite3.Connection, key: str, value: str | float | int) -> None:
    repo.set_setting(conn, key, str(value))
