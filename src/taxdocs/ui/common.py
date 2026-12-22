"""Gemeinsame Hilfen der Oberfläche."""

from __future__ import annotations

from datetime import date


def fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


def fmt_date(iso: str | None) -> str:
    """ISO-Datum → TT.MM.JJJJ (leer bleibt leer; pandas liefert für fehlende Werte auch NaN)."""
    if not isinstance(iso, str) or not iso:
        return ""
    try:
        return date.fromisoformat(iso[:10]).strftime("%d.%m.%Y")
    except ValueError:
        return iso


def fmt_amount(value: float | None, currency: str | None) -> str:
    if value is None or value != value:   # None oder NaN
        return ""
    s = f"{value:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{s} {currency or ''}".strip()


def parse_iso_input(text: str) -> str:
    """Datumsfeld der Filter: leer, TT.MM.JJJJ oder JJJJ-MM-TT → ISO oder ''."""
    from taxdocs.extraction.metadata import parse_date

    t = text.strip()
    if not t:
        return ""
    try:
        return date.fromisoformat(t).isoformat()
    except ValueError:
        d = parse_date(t)
        return d.isoformat() if d else ""
