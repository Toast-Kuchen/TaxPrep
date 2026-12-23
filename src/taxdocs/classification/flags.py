"""Prüfhinweise je Dokument. Reine Funktionen, werden nach automatischen und manuellen Änderungen neu berechnet."""

from __future__ import annotations

FLAG_LABELS = {
    "kategorie_unsicher": "Kategorie unsicher oder mehrdeutig",
    "immobilie_unklar": "Immobilie nicht zugeordnet",
    "immobilie_mehrdeutig": "Immobilie mehrdeutig (mehrere ähnlich wahrscheinlich)",
    "jahr_unklar": "Steuerjahr offen",
    "jahr_mehrjaehrig": "Zeitraum über mehrere Jahre – Aufteilung prüfen",
    "jahr_abweichend": "Zahlungsjahr weicht vom Leistungsjahr ab",
    "kein_text": "Kein Text erkannt – nur Dateiname/E-Mail ausgewertet",
    "abgrenzung": "Steuerliche Behandlung zwingend prüfen",
}
# Diese Hinweise stellen ein Dokument in die Prüfwarteschlange; die übrigen sind rein informativ.
QUEUE_FLAGS = ("kategorie_unsicher", "immobilie_unklar", "immobilie_mehrdeutig", "jahr_unklar", "kein_text",
               "abgrenzung")
NO_TEXT_STATES = {"empty", "ocr_unavailable", "failed", "unsupported", "skipped"}


def compute_flags(status: str, rows: list[dict], categories: dict[int, dict], extraction_status: str | None,
                  reviewed: bool, engine_flags: set[str] | None = None) -> list[str]:
    """``rows``: Zuordnungen mit category_id, tax_year, property_id. ``engine_flags``: nur bei automatischer Einstufung."""
    flags: set[str] = set(engine_flags or ())
    if status in ("not_relevant", "unclassified"):
        if not reviewed and extraction_status in NO_TEXT_STATES and status == "unclassified":
            flags.add("kein_text")
        return sorted(flags & {"kein_text"})
    for r in rows:
        cat = categories.get(r["category_id"]) if r.get("category_id") else None
        if cat is None:
            continue
        if cat["area"] == "vermietung" and r.get("property_id") is None:
            flags.add("immobilie_unklar")
        if r.get("tax_year") is None:
            flags.add("jahr_unklar")
        if cat["always_review"] or cat["review_hint"]:
            flags.add("abgrenzung")
    if not rows:
        flags.add("jahr_unklar")
    if reviewed:
        flags -= {"kategorie_unsicher", "kein_text", "immobilie_mehrdeutig", "jahr_mehrjaehrig", "jahr_abweichend"}
    elif extraction_status in NO_TEXT_STATES:
        flags.add("kein_text")
    return sorted(flags)


def parse_flags(value: str | None) -> list[str]:
    return [f for f in (value or "").split(",") if f]


def join_flags(flags: list[str]) -> str | None:
    return ",".join(flags) if flags else None
