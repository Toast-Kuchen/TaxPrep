"""Steuerjahr-Vorschlag: getrennt vom Dokumentdatum, nie erzwungen."""

from __future__ import annotations

from dataclasses import dataclass, field

BASIS_LABELS = {
    "zahlungsdatum": "Zahlungsdatum (Abflussprinzip)",
    "leistungszeitraum": "Leistungs-/Abrechnungszeitraum",
    "rechnungsdatum": "Rechnungsdatum",
    "dokumentdatum": "Dokumentdatum",
}
CONFIDENCE = {"zahlungsdatum": 0.7, "leistungszeitraum": 0.55, "rechnungsdatum": 0.4, "dokumentdatum": 0.3}


@dataclass
class YearSuggestion:
    years: list[int] = field(default_factory=list)        # automatisch zugewiesene Jahre (leer = offen)
    basis: str | None = None
    confidence: float = 0.0
    suggestion: int | None = None                         # schwacher Vorschlag, der nicht automatisch gilt
    suggestion_basis: str | None = None
    notes: list[str] = field(default_factory=list)        # mehrjaehrig, abweichend


def _year(iso: str | None) -> int | None:
    if iso and len(iso) >= 4 and iso[:4].isdigit():
        y = int(iso[:4])
        return y if 1980 <= y <= 2060 else None
    return None


def suggest_year(payment_date: str | None, svc_start: str | None, svc_end: str | None, invoice_date: str | None,
                 document_date: str | None, year_min: float = 0.4) -> YearSuggestion:
    """Priorität: Zahlungsdatum > einjähriger Leistungszeitraum > Rechnungsdatum > Dokumentdatum (nur Vorschlag).

    Ein Zeitraum über mehrere Jahre bleibt offen (Hinweis „mehrjährig“): Aufteilung entscheidet der Anwender.
    """
    out = YearSuggestion()
    s_year, e_year = _year(svc_start), _year(svc_end)
    single_period_year = s_year if s_year and s_year == e_year else None
    multi = bool(s_year and e_year and s_year != e_year)

    candidates: list[tuple[str, int]] = []
    if _year(payment_date):
        candidates.append(("zahlungsdatum", _year(payment_date)))      # type: ignore[arg-type]
    if single_period_year:
        candidates.append(("leistungszeitraum", single_period_year))
    if _year(invoice_date):
        candidates.append(("rechnungsdatum", _year(invoice_date)))     # type: ignore[arg-type]
    if _year(document_date):
        candidates.append(("dokumentdatum", _year(document_date)))     # type: ignore[arg-type]

    if multi:
        out.notes.append("jahr_mehrjaehrig")
        # Auch bei Zahlungsdatum bleibt der Zeitraum sichtbar; die Zahlung selbst ist aber eindeutig.
        if not _year(payment_date):
            out.suggestion, out.suggestion_basis = (e_year, "leistungszeitraum")
            return out
    if not candidates:
        return out
    basis, year = candidates[0]
    conf = CONFIDENCE[basis]
    if conf >= year_min:
        out.years, out.basis, out.confidence = [year], basis, conf
        if basis == "zahlungsdatum" and single_period_year and single_period_year != year:
            out.notes.append("jahr_abweichend")
    else:
        out.suggestion, out.suggestion_basis = year, basis
    return out
