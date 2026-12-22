"""Regelbasierte Erkennung von Datumsangaben, Beträgen, Rechnungsnummer, Absender und Dokumentart.

Alle Funktionen sind rein (kein Dateizugriff, keine Datenbank) und deterministisch. Jedes erkannte Feld
trägt eine Herkunftsangabe (Dateiname, Text-Label, Kopfzeile, E-Mail), damit die Prüfung nachvollziehbar bleibt.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

MONTHS = {
    "januar": 1, "jan": 1, "februar": 2, "feb": 2, "märz": 3, "maerz": 3, "mär": 3, "mrz": 3, "april": 4,
    "apr": 4, "mai": 5, "juni": 6, "jun": 6, "juli": 7, "jul": 7, "august": 8, "aug": 8, "september": 9,
    "sep": 9, "sept": 9, "oktober": 10, "okt": 10, "november": 11, "nov": 11, "dezember": 12, "dez": 12,
}
_MONTH_RE = "|".join(sorted(MONTHS, key=len, reverse=True))

YEAR_MIN, YEAR_MAX = 1980, 2060

DATE_TOKEN = (
    r"(?:\d{1,2}\.\s?\d{1,2}\.\s?(?:\d{4}|\d{2})(?!\d)"                    # 05.03.2024 / 5.3.24
    r"|\d{1,2}\.?\s+(?:" + _MONTH_RE + r")\.?\s+\d{4}"                      # 5. März 2024
    r"|\d{4}-\d{2}-\d{2}"                                                   # 2024-03-05
    r"|\d{1,2}/\d{1,2}/\d{4})"                                              # 05/03/2024
)
_DATE_RE = re.compile(DATE_TOKEN, re.IGNORECASE)


def _mk(y: int, m: int, d: int) -> date | None:
    if not (YEAR_MIN <= y <= YEAR_MAX):
        return None
    try:
        return date(y, m, d)
    except ValueError:
        return None


def parse_date(token: str) -> date | None:
    t = token.strip().lower()
    m = re.fullmatch(r"(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4}|\d{2})", t)
    if m:
        d_, mo, y = int(m[1]), int(m[2]), int(m[3])
        if y < 100:
            y += 2000
        return _mk(y, mo, d_)
    m = re.fullmatch(r"(\d{1,2})\.?\s+(" + _MONTH_RE + r")\.?\s+(\d{4})", t)
    if m:
        return _mk(int(m[3]), MONTHS[m[2]], int(m[1]))
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", t)
    if m:
        return _mk(int(m[1]), int(m[2]), int(m[3]))
    m = re.fullmatch(r"(\d{1,2})/(\d{1,2})/(\d{4})", t)
    if m:
        return _mk(int(m[3]), int(m[2]), int(m[1]))
    return None


def find_dates(text: str) -> list[tuple[int, date]]:
    out: list[tuple[int, date]] = []
    for m in _DATE_RE.finditer(text):
        d = parse_date(m.group(0))
        if d:
            out.append((m.start(), d))
    return out


# ------------------------------------------------------------------ Dateinamen

_NAME_SEP = r"\s*[–—-]\s+"
_RE_ARCHIVER = re.compile(
    r"^(?P<d>\d{2}-\d{2}-\d{2}|\d{4}-\d{2}-\d{2})[ _]+(?P<issuer>.+?)(?:" + _NAME_SEP + r"(?P<subject>.+))?$")
_RE_COMPACT = re.compile(r"^(?P<y>20\d{2}|19\d{2})(?P<m>\d{2})(?P<d>\d{2})(?!\d)[ _.-]*(?P<rest>.*)$")


@dataclass
class FilenameInfo:
    doc_date: date | None = None
    issuer: str | None = None
    subject: str | None = None
    pattern: str | None = None


def parse_filename(file_name: str) -> FilenameInfo:
    """Erkennt das Archiv-Muster ``JJ-MM-TT Absender – Betreff`` (auch vierstelliges Jahr, ``JJJJMMTT``)."""
    stem = re.sub(r"\.[A-Za-z0-9]{1,5}$", "", file_name).strip()
    m = _RE_ARCHIVER.match(stem)
    if m:
        parts = m["d"].split("-")
        if len(parts[0]) == 2:
            d = _mk(2000 + int(parts[0]), int(parts[1]), int(parts[2]))
        else:
            d = _mk(int(parts[0]), int(parts[1]), int(parts[2]))
        if d:
            return FilenameInfo(d, m["issuer"].strip() or None, (m["subject"] or "").strip() or None, "archiv")
    m = _RE_COMPACT.match(stem)
    if m:
        d = _mk(int(m["y"]), int(m["m"]), int(m["d"]))
        if d:
            rest = m["rest"].strip()
            return FilenameInfo(d, None, rest or None, "kompakt")
    return FilenameInfo()


# ------------------------------------------------------------------ Beträge

_NUM = r"-?\d{1,3}(?:[.\s]\d{3})*,\d{2}|-?\d+,\d{2}|-?\d{1,3}(?:,\d{3})+\.\d{2}|-?\d+\.\d{2}"
_CUR = r"(?:€|EUR|Euro|CHF|USD|\$|GBP|£)"
_AMOUNT = (r"(?P<pre>" + _CUR + r")?\s*(?P<num>" + _NUM + r")(?!\d)\s*(?P<post>" + _CUR + r")?")
_RE_AMOUNT = re.compile(_AMOUNT, re.IGNORECASE)

_TIER1 = re.compile(
    r"(gesamtbetrag|rechnungsbetrag|endbetrag|zahlbetrag|gesamtsumme|bruttobetrag|brutto-?gesamt|"
    r"zu\s+zahlen(?:der)?(?:\s+betrag)?|überweisungsbetrag|rechnungssumme|gesamt\s*brutto|"
    r"summe\s+brutto|total|gesamtpreis|endsumme|auszahlungsbetrag|forderung)", re.IGNORECASE)
_TIER2 = re.compile(r"(?<![A-Za-zÄÖÜäöüß])(summe|betrag|gesamt|brutto|zahlung)(?![A-Za-zäöüß])", re.IGNORECASE)


def parse_amount(num: str) -> float | None:
    s = num.strip().replace(" ", "")
    neg = s.startswith("-")
    s = s.lstrip("-")
    if re.fullmatch(r"\d{1,3}(?:,\d{3})+\.\d{2}", s):      # englisch: 1,234.56
        s = s.replace(",", "")
    elif re.fullmatch(r"\d+\.\d{2}", s):                   # 1234.56
        pass
    else:                                                  # deutsch: 1.234,56
        s = s.replace(".", "").replace(",", ".")
    try:
        v = float(s)
    except ValueError:
        return None
    return -v if neg else v


def _norm_cur(sym: str | None) -> str | None:
    if not sym:
        return None
    s = sym.strip().lower()
    return {"€": "EUR", "eur": "EUR", "euro": "EUR", "chf": "CHF", "usd": "USD", "$": "USD", "gbp": "GBP",
            "£": "GBP"}.get(s)


def find_amount(text: str) -> tuple[float | None, str | None, str | None]:
    """Betrag nur mit Bezeichnung (Gesamtbetrag, Summe …). Ohne Bezeichnung wird nichts geraten.

    Rückgabe: (Betrag, Währung, Herkunft)
    """
    best: dict[int, tuple[float, str | None, str]] = {}
    for line in text.splitlines():
        line_s = line.strip()
        if not line_s or len(line_s) > 200:
            continue
        for tier, rx in ((1, _TIER1), (2, _TIER2)):
            lab = rx.search(line_s)
            if not lab:
                continue
            tail = line_s[lab.end():]
            m = _RE_AMOUNT.search(tail)
            if not m:
                continue
            val = parse_amount(m["num"])
            if val is None:
                continue
            cur = _norm_cur(m["pre"]) or _norm_cur(m["post"])
            best[tier] = (val, cur, f"Label „{lab.group(0).strip()}“")   # letzter Treffer je Stufe zählt
            break
    for tier in (1, 2):
        if tier in best:
            val, cur, src = best[tier]
            return val, cur or default_currency(text), src
    return None, None, None


def default_currency(text: str) -> str | None:
    counts: dict[str, int] = {}
    for sym in re.findall(r"€|\bEUR\b|\bCHF\b|\bUSD\b|\$|\bGBP\b|£", text):
        cur = _norm_cur(sym)
        if cur:
            counts[cur] = counts.get(cur, 0) + 1
    return max(counts, key=lambda k: counts[k]) if counts else None


# ------------------------------------------------------------------ Datumsfelder mit Label

_P = r"[\s:.]*"  # Trennzeichen zwischen Label und Wert
_LABELS = {
    "invoice_date": r"(?:rechnungsdatum|datum\s+der\s+rechnung|rechnung\s+vom|belegdatum|ausstellungsdatum|"
                    r"rechnungsdat\.)",
    "payment_date": r"(?:zahlungsdatum|zahlungseingang|bezahlt\s+am|zahlung\s+am|abgebucht\s+am|"
                    r"buchungsdatum|wertstellung|valuta|zahlungsdatum|eingezahlt\s+am|überwiesen\s+am|"
                    r"betrag\s+dankend\s+erhalten\s+am)",
    "document_date": r"(?:datum|schreiben\s+vom|ausgestellt\s+am|erstellt\s+am|ausfertigung|bescheid\s+vom)",
}
_RE_LABELED = {k: re.compile(r"(?<![A-Za-zäöüß])" + v + _P + r"(?P<d>" + DATE_TOKEN + r")", re.IGNORECASE)
               for k, v in _LABELS.items()}
_RE_PLACE_DATE = re.compile(r"^[A-ZÄÖÜ][\w\säöüß.-]{1,30},\s*(?:den\s+)?(?P<d>" + DATE_TOKEN + r")\s*$", re.IGNORECASE | re.MULTILINE)

_PERIOD_LABEL = (r"(?:leistungszeitraum|abrechnungszeitraum|abrechnungsperiode|abrechnungsjahr|zeitraum|"
                 r"leistung\s+(?:vom|von)|lieferzeitraum|versicherungszeitraum|versicherungsperiode|"
                 r"für\s+den\s+zeitraum|zeitraum\s+von|berechnungszeitraum|abrechnung\s+für\s+den\s+zeitraum)")
_RE_PERIOD_FULL = re.compile(
    r"(?P<a>" + DATE_TOKEN + r")\s*(?:-|–|—|bis|\bbis\s+zum)\s*(?P<b>" + DATE_TOKEN + r")", re.IGNORECASE)
_RE_PERIOD_SHORT = re.compile(
    r"(?P<d1>\d{1,2})\.\s?(?P<m1>\d{1,2})\.\s*(?:-|–|—|bis)\s*(?P<d2>\d{1,2})\.\s?(?P<m2>\d{1,2})\.\s?(?P<y>\d{4})")
_RE_YEAR_LABEL = re.compile(
    r"(?:für\s+(?:das\s+)?(?:jahr|kalenderjahr|steuerjahr|veranlagungszeitraum)|abrechnungsjahr|kalenderjahr|"
    r"steuerjahr|veranlagungszeitraum|wirtschaftsjahr|jahresabrechnung|jahresbescheinigung|jahresabschluss)"
    r"[\s:]*(?P<y>(?:19|20)\d{2})(?!\d)", re.IGNORECASE)
_RE_SERVICE_DATE = re.compile(
    r"(?:leistungsdatum|lieferdatum|leistung\s+erbracht\s+am|ausführungsdatum|leistungstag)" + _P +
    r"(?P<d>" + DATE_TOKEN + r")", re.IGNORECASE)


def _first_labeled(rx: re.Pattern[str], text: str) -> date | None:
    m = rx.search(text)
    return parse_date(m["d"]) if m else None


def find_service_period(text: str) -> tuple[date | None, date | None, str | None]:
    """Leistungs-/Abrechnungszeitraum. Ein einzelnes Leistungsdatum ergibt Anfang = Ende."""
    for m in re.finditer(_PERIOD_LABEL, text, re.IGNORECASE):
        window = text[m.end(): m.end() + 120]
        s = _RE_PERIOD_SHORT.search(window)
        if s:
            end = _mk(int(s["y"]), int(s["m2"]), int(s["d2"]))
            start = _mk(int(s["y"]), int(s["m1"]), int(s["d1"]))
            if start and end and start > end:       # z. B. 01.12. - 31.01.2024: Start im Vorjahr
                start = _mk(int(s["y"]) - 1, int(s["m1"]), int(s["d1"]))
            if start and end:
                return start, end, f"Label „{m.group(0)}“"
        f = _RE_PERIOD_FULL.search(window)
        if f:
            a, b = parse_date(f["a"]), parse_date(f["b"])
            if a and b and a <= b:
                return a, b, f"Label „{m.group(0)}“"
    y = _RE_YEAR_LABEL.search(text)
    if y:
        yy = int(y["y"])
        if YEAR_MIN <= yy <= YEAR_MAX:
            return date(yy, 1, 1), date(yy, 12, 31), "Jahresangabe"
    sd = _first_labeled(_RE_SERVICE_DATE, text)
    if sd:
        return sd, sd, "Leistungsdatum"
    return None, None, None


# ------------------------------------------------------------------ Nummern, Absender, Empfänger

_RE_INVNO = re.compile(
    r"(?:rechnungs-?\s?(?:nummer|nr\.?)|rechnung\s+nr\.?|beleg-?\s?(?:nummer|nr\.?)|invoice\s+(?:no\.?|number)|"
    r"rechnung-?nr\.?|rg\.?-?\s?nr\.?)[\s:#.]*(?P<n>[A-Za-z0-9][A-Za-z0-9\-/_.]{2,30})", re.IGNORECASE)

_LEGAL = re.compile(
    r"\b(gmbh|ag|kg|ohg|gbr|ug|mbh|se|eg|e\.\s?v\.|gmbh\s*&\s*co\.?\s*kg|stadtwerke|hausverwaltung|"
    r"versicherung|sparkasse|bank|finanzamt|gemeinde|stadt|landkreis|genossenschaft|kanzlei|steuerberat\w*|"
    r"verwaltung|energie|wasserwerke|netz|telekom|krankenkasse|apotheke)\b", re.IGNORECASE)
_RE_RECIPIENT = re.compile(
    r"(?:rechnungsempfänger|empfänger|kunde|kundin|mieter|mieterin|auftraggeber|versicherungsnehmer|"
    r"versicherungsnehmerin|eigentümer|zahlungspflichtiger)[\s:]+(?P<n>[^\n]{3,60})", re.IGNORECASE)


def find_invoice_number(text: str) -> str | None:
    for m in _RE_INVNO.finditer(text):
        n = m["n"].strip(".-/_")
        if re.search(r"\d", n) and not _DATE_RE.fullmatch(n):
            return n
    return None


def _clean_issuer(line: str) -> str:
    # Fensterbrief-Absenderzeile „Firma · Straße · PLZ Ort“ → nur Firmenname
    line = re.split(r"\s+[·|•]\s+|\s{3,}", line.strip())[0]
    line = re.sub(r"\s+", " ", line).strip(" -–,;:")
    return line[:80]


def find_issuer(text: str, max_lines: int = 20) -> str | None:
    lines = [ln.strip() for ln in text.splitlines()[:80] if ln.strip()][:max_lines]
    for ln in lines:
        if len(ln) > 120 or re.search(r"\d{5}\s+\w+", ln) and not _LEGAL.search(ln):
            continue
        if _LEGAL.search(ln):
            cand = _clean_issuer(ln)
            if len(cand) >= 3:
                return cand
    return None


def find_recipient(text: str) -> str | None:
    m = _RE_RECIPIENT.search(text)
    if not m:
        return None
    cand = re.split(r"\s{2,}|\t", m["n"].strip())[0].strip(" :-")
    return cand[:60] if len(cand) >= 3 else None


# ------------------------------------------------------------------ Dokumentart

_KINDS: list[tuple[str, re.Pattern[str]]] = [
    ("kontoauszug", re.compile(r"kontoauszug|depotauszug|jahresdepotauszug|umsatzübersicht", re.I)),
    ("bescheid", re.compile(r"\b\w*bescheid\b|festsetzung|steuerbescheid|grundsteuerbescheid", re.I)),
    ("bescheinigung", re.compile(r"bescheinigung|spendenquittung|zuwendungsbestätigung|"
                                 r"lohnsteuerbescheinigung|zinsbescheinigung|jahressteuerbescheinigung", re.I)),
    ("abrechnung", re.compile(r"nebenkostenabrechnung|betriebskostenabrechnung|hausgeldabrechnung|"
                              r"jahresabrechnung|heizkostenabrechnung|gehaltsabrechnung|abrechnung", re.I)),
    ("mahnung", re.compile(r"\bmahnung\b|zahlungserinnerung|inkasso", re.I)),
    ("vertrag", re.compile(r"\w*vertrag\b|vereinbarung|police\b|versicherungsschein|nachtrag", re.I)),
    ("rechnung", re.compile(r"\brechnung\b|invoice|rechnungsnummer|rechnungsdatum|honorarnote", re.I)),
    ("quittung", re.compile(r"\bquittung\b|\bkassenbon\b|\bbeleg\b|zahlungsbeleg", re.I)),
    ("angebot", re.compile(r"\bangebot\b|kostenvoranschlag", re.I)),
    ("kuendigung", re.compile(r"kündigung|kuendigung", re.I)),
]


def detect_kind(text: str, file_name: str = "", subject: str | None = None) -> str | None:
    """Dokumentart aus Dateiname, Betreff und dem Anfang des Textes (erste Treffer-Stufe nach Priorität)."""
    head = "\n".join(text.splitlines()[:40])
    for source in ((file_name + " " + (subject or "")), head, text[:6000]):
        for kind, rx in _KINDS:
            if rx.search(source):
                return kind
    return None


# ------------------------------------------------------------------ Gesamterkennung


@dataclass
class DocumentContext:
    file_names: list[str] = field(default_factory=list)       # alle bekannten Dateinamen (NAS/Anhang)
    email_sender: str | None = None                           # Adresse
    email_sender_name: str | None = None                      # Anzeigename
    email_subject: str | None = None
    email_date: str | None = None                             # ISO


@dataclass
class DetectedMetadata:
    document_date: str | None = None
    invoice_date: str | None = None
    service_period_start: str | None = None
    service_period_end: str | None = None
    payment_date: str | None = None
    issuer: str | None = None
    recipient: str | None = None
    invoice_number: str | None = None
    amount: float | None = None
    currency: str | None = None
    document_kind: str | None = None
    provenance: dict[str, str] = field(default_factory=dict)

    FIELDS = ("document_date", "invoice_date", "service_period_start", "service_period_end", "payment_date",
              "issuer", "recipient", "invoice_number", "amount", "currency", "document_kind")

    def as_dict(self) -> dict[str, object]:
        return {f: getattr(self, f) for f in self.FIELDS}


def _iso(d: date | None) -> str | None:
    return d.isoformat() if d else None


def _sender_name(name: str | None) -> str | None:
    if name and "@" not in name and len(name.strip()) >= 3:
        return name.strip()[:80]
    return None


def detect_metadata(text: str, ctx: DocumentContext | None = None) -> DetectedMetadata:
    """Priorität Dokumentdatum: Dateiname > Label im Text > erstes Datum im Briefkopf > E-Mail-Datum."""
    ctx = ctx or DocumentContext()
    md = DetectedMetadata()
    prov = md.provenance
    text = text or ""

    fn = next((i for i in map(parse_filename, ctx.file_names) if i.doc_date), FilenameInfo())

    inv = _first_labeled(_RE_LABELED["invoice_date"], text)
    if inv:
        md.invoice_date, prov["invoice_date"] = _iso(inv), "Label Rechnungsdatum"
    pay = _first_labeled(_RE_LABELED["payment_date"], text)
    if pay:
        md.payment_date, prov["payment_date"] = _iso(pay), "Label Zahlungsdatum"
    s, e, src = find_service_period(text)
    if s and e:
        md.service_period_start, md.service_period_end = _iso(s), _iso(e)
        prov["service_period"] = src or "Text"

    if fn.doc_date:
        md.document_date, prov["document_date"] = _iso(fn.doc_date), f"Dateiname ({fn.pattern})"
    else:
        labeled = _first_labeled(_RE_LABELED["document_date"], text)
        place = _RE_PLACE_DATE.search(text)
        if labeled:
            md.document_date, prov["document_date"] = _iso(labeled), "Label Datum"
        elif place and parse_date(place["d"]):
            md.document_date, prov["document_date"] = _iso(parse_date(place["d"])), "Ort, den …"
        elif inv:
            md.document_date, prov["document_date"] = _iso(inv), "Rechnungsdatum"
        else:
            head = "\n".join(text.splitlines()[:25])
            found = find_dates(head)
            if found:
                md.document_date, prov["document_date"] = _iso(found[0][1]), "erstes Datum im Briefkopf"
            elif ctx.email_date:
                md.document_date, prov["document_date"] = ctx.email_date[:10], "E-Mail-Datum"

    num = find_invoice_number(text)
    if num:
        md.invoice_number, prov["invoice_number"] = num, "Label Rechnungsnummer"

    amount, cur, asrc = find_amount(text)
    if amount is not None:
        md.amount, md.currency, prov["amount"] = amount, cur, asrc or "Text"

    if fn.issuer:
        md.issuer, prov["issuer"] = fn.issuer, "Dateiname"
    else:
        iss = find_issuer(text)
        if iss:
            md.issuer, prov["issuer"] = iss, "Briefkopf"
        else:
            name = _sender_name(ctx.email_sender_name)
            if name:
                md.issuer, prov["issuer"] = name, "E-Mail-Absender"

    rec = find_recipient(text)
    if rec:
        md.recipient, prov["recipient"] = rec, "Label Empfänger"

    names = " ".join(ctx.file_names)
    kind_subject = " ".join(x for x in (fn.subject, ctx.email_subject) if x)
    md.document_kind = detect_kind(text, names, kind_subject)
    if md.document_kind:
        prov["document_kind"] = "Schlüsselwort"
    return md
