"""Textnormalisierung für den Regelvergleich (Groß-/Kleinschreibung, Umlaute, Leerraum)."""

from __future__ import annotations

import re

_FOLD = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
_WS = re.compile(r"\s+")


def fold(text: str | None) -> str:
    """Kleinschreibung, ä→ae usw., Leerraum zusammengefasst – gilt für Text und Muster gleichermaßen."""
    if not text:
        return ""
    return _WS.sub(" ", text.casefold().translate(_FOLD)).strip()


def normalize_street(text: str) -> str:
    """Vereinheitlicht Straßenschreibweisen (Straße/Strasse/Str.) für den Adressvergleich."""
    t = fold(text)
    t = re.sub(r"stra(?:ss|ß)e\b|str\.", "str", t)
    t = re.sub(r"(?<=[a-z])str\b", "str", t)
    t = re.sub(r"[.,;:]", " ", t)
    return _WS.sub(" ", t).strip()


def compact_id(text: str) -> str:
    """Kunden-/Vertrags-/IBAN-Nummern ohne Leerzeichen und Trennzeichen, Großschreibung."""
    return re.sub(r"[\s\-./_]", "", text).upper()
