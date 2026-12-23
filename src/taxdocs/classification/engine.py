"""Klassifizierung: Regeln auswerten, Immobilie und Steuerjahr vorschlagen, Ergebnis nachvollziehbar speichern.

Alle Ergebnisse sind vorläufig. Manuell geprüfte Dokumente werden nie verändert. Nichts wird endgültig ausgeschlossen:
„vermutlich nicht relevant“ gilt nur, wenn keinerlei positiver Hinweis vorliegt, und bleibt jederzeit korrigierbar.
"""

from __future__ import annotations

import json
import re
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field

from .. import mailimages
from .. import settings as cfg
from . import flags as fl
from . import properties as props
from .rules import (
    BODY_FACTOR,
    HEAD_CHARS,
    SCOPE_LABELS,
    Hit,
    Rule,
    load_rules,
    match_text,
    sync_default_rules,
)
from .text import compact_id, fold
from .years import BASIS_LABELS, suggest_year

Progress = Callable[[int, int, str], None]
Cancel = Callable[[], bool]
CTX_BOOST = 0.3         # Immobilienbezug stärkt Kategorien der Vermietung, die ohnehin Treffer haben
MAIL_IMAGE_SCORE = 0.6  # Sicherheit „vermutlich nicht relevant“ für ein Mailbild ohne eigenen Hinweis


@dataclass
class Thresholds:
    relevant: float = 0.75
    potential: float = 0.35
    margin: float = 0.15
    not_relevant: float = 0.7
    property_min: float = 0.5
    property_margin: float = 0.15
    year_min: float = 0.4

    @classmethod
    def from_db(cls, conn: sqlite3.Connection) -> Thresholds:
        g = cfg.get_float
        return cls(g(conn, "cls.threshold_relevant"), g(conn, "cls.threshold_potential"), g(conn, "cls.margin"),
                   g(conn, "cls.threshold_not_relevant"), g(conn, "cls.property_min"),
                   g(conn, "cls.property_margin"), g(conn, "cls.year_min"))


@dataclass
class DocInput:
    id: int
    text: str = ""
    names: list[str] = field(default_factory=list)
    paths: list[str] = field(default_factory=list)          # nur Ordneranteile
    sender: str = ""
    subject: str = ""
    issuer: str = ""
    payment_date: str | None = None
    invoice_date: str | None = None
    document_date: str | None = None
    svc_start: str | None = None
    svc_end: str | None = None
    extraction_status: str | None = None
    mail_image: bool = False        # Logo/Mailbild: Betreff und Absender der Mail zählen für das Bild nicht


@dataclass
class Decision:
    status: str = "unclassified"
    category_id: int | None = None
    score: float = 0.0
    second_score: float = 0.0
    hits: list[Hit] = field(default_factory=list)
    negative_hits: list[Hit] = field(default_factory=list)
    weak_candidate: int | None = None
    property_id: int | None = None
    property_confidence: float = 0.0
    property_candidates: list[props.PropertyMatch] = field(default_factory=list)
    years: list[int] = field(default_factory=list)
    year_basis: str | None = None
    year_confidence: float = 0.0
    year_suggestion: int | None = None
    flags: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    context_boost: bool = False
    mail_image: bool = False


# ------------------------------------------------------------------ Eingabe


def _folder_parts(path: str) -> str:
    parts = re.split(r"[\\/]+", path)
    return " / ".join(fold(p) for p in parts[:-1] if p)


def load_doc_input(conn: sqlite3.Connection, document_id: int,
                   mail_policy: mailimages.Policy | None = None) -> DocInput | None:
    d = conn.execute("SELECT * FROM documents WHERE id=?", (document_id,)).fetchone()
    if d is None:
        return None
    doc = DocInput(id=d["id"], text=d["extracted_text"] or "", names=[d["file_name"]], issuer=d["issuer"] or "",
                   payment_date=d["payment_date"], invoice_date=d["invoice_date"], document_date=d["document_date"],
                   svc_start=d["service_period_start"], svc_end=d["service_period_end"],
                   extraction_status=d["extraction_status"])
    senders: list[str] = []
    subjects: list[str] = []
    for r in conn.execute(
            "SELECT l.location_type, l.path, l.file_name, e.sender, e.sender_name, e.subject FROM document_locations l "
            "LEFT JOIN emails e ON e.id=l.email_id WHERE l.document_id=? ORDER BY l.id", (document_id,)):
        if r["file_name"] and r["file_name"] not in doc.names:
            doc.names.append(r["file_name"])
        if r["location_type"] == "nas" and r["path"]:
            doc.paths.append(r["path"])
        if r["sender"]:
            senders.append(f"{r['sender_name'] or ''} {r['sender']}".strip())
        if r["subject"]:
            subjects.append(r["subject"])
    doc.sender = " | ".join(dict.fromkeys(senders))
    doc.subject = " | ".join(dict.fromkeys(subjects))
    mail_policy = mail_policy or mailimages.Policy.from_db(conn)
    doc.mail_image = mail_policy.auto and mailimages.is_mail_image(conn, document_id, mail_policy)
    return doc


def _haystacks(doc: DocInput) -> dict[str, str]:
    # Betreff und Absender gehören der E-Mail, nicht dem Bild: ein Logo im Anhang einer „Rechnung“-Mail ist keine
    # Rechnung. Der Aussteller ist bei Bildern ohne Text nur der Absender und zählt deshalb ebenfalls nicht.
    own = not doc.mail_image
    return {
        "text": fold(doc.text),
        "filename": " | ".join(fold(n) for n in doc.names),
        "path": " | ".join(_folder_parts(p) for p in doc.paths),
        "sender": fold(doc.sender) if own else "",
        "subject": fold(doc.subject) if own else "",
        "issuer": fold(doc.issuer) if own else "",
    }


# ------------------------------------------------------------------ Regeln auswerten


def collect_hits(hay: dict[str, str], rules: list[Rule]) -> tuple[list[Hit], list[Hit]]:
    pos: list[Hit] = []
    neg: list[Hit] = []
    for rule in rules:
        scopes = ["filename", "subject", "path", "sender", "issuer", "text"] if rule.scope == "any" else [rule.scope]
        for scope in scopes:
            m = match_text(rule, hay.get(scope, ""))
            if not m:
                continue
            matched, position = m
            in_head = scope != "text" or position < HEAD_CHARS
            eff = rule.weight * (1.0 if in_head else BODY_FACTOR)
            hit = Hit(rule, round(eff, 4), matched, SCOPE_LABELS[scope], in_head)
            (neg if rule.effect == "not_relevant" else pos).append(hit)
            break
    return pos, neg


def noisy_or(values: list[float]) -> float:
    p = 1.0
    for v in values:
        p *= (1 - v)
    return round(1 - p, 4)


# ------------------------------------------------------------------ Entscheidung (rein)


def decide(doc: DocInput, rules: list[Rule], keys: list[props.PropertyKey], categories: dict[int, dict],
           th: Thresholds) -> Decision:
    out = Decision(mail_image=doc.mail_image)
    hay = _haystacks(doc)
    pos, neg = collect_hits(hay, rules)
    out.hits, out.negative_hits = pos, neg

    by_cat: dict[int, list[Hit]] = {}
    for h in pos:
        if h.rule.category_id is not None and h.rule.category_id in categories:
            by_cat.setdefault(h.rule.category_id, []).append(h)
    scores = {cid: noisy_or([h.effective for h in hits]) for cid, hits in by_cat.items()}

    # Immobilie
    if keys:
        ph = props.PropertyHaystack(
            text=hay["text"], names=hay["filename"], paths=hay["path"], sender=hay["sender"],
            subject=hay["subject"], issuer=hay["issuer"], text_compact=compact_id(doc.text) if doc.text else "")
        matches = props.match_properties(keys, ph)
        pd = props.decide_property(matches, th.property_min, th.property_margin)
        out.property_candidates = pd.candidates
        out.property_confidence = pd.confidence
        if pd.property_id is not None:
            # Belastbar zugeordnetes Objekt: Kategorien der Vermietung mit eigenen Treffern werden gestärkt.
            for cid, s in list(scores.items()):
                if categories[cid]["area"] == "vermietung":
                    scores[cid] = noisy_or([s, CTX_BOOST])
                    out.context_boost = True
        out_prop_id, out_prop_ambiguous = pd.property_id, pd.ambiguous
    else:
        out_prop_id, out_prop_ambiguous = None, False

    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_id, best = ranked[0] if ranked else (None, 0.0)
    second = ranked[1][1] if len(ranked) > 1 else 0.0
    out.score, out.second_score = best, second
    neg_score = noisy_or([h.effective for h in neg])
    no_text = doc.extraction_status in fl.NO_TEXT_STATES or not doc.text.strip()
    engine_flags: set[str] = set()

    if best_id is not None and best >= th.potential:
        out.category_id = best_id
        cat = categories[best_id]
        status = "potential"
        ambiguous = second > 0 and (best - second) < th.margin and second >= th.potential
        if best >= th.relevant and not ambiguous:
            status = "relevant"
        else:
            engine_flags.add("kategorie_unsicher")
            if ambiguous:
                out.notes.append("Zweite Kategorie liegt fast gleichauf")
        if status == "relevant" and cat["always_review"]:
            status = "potential"
            engine_flags.add("abgrenzung")
            out.notes.append("Bei dieser Kategorie ist die steuerliche Behandlung zwingend zu prüfen")
        if status == "relevant" and no_text:
            status = "potential"
            out.notes.append("Es konnte kein Text gelesen werden; Einstufung stützt sich nur auf Dateiname/E-Mail")
        out.status = status
    elif neg_score >= th.not_relevant:
        out.status = "not_relevant"
        out.score = neg_score
    elif doc.mail_image and not pos:
        # Logo/Mailbild ohne jeden eigenen steuerlichen Hinweis: vorläufig nicht relevant, jederzeit korrigierbar.
        out.status = "not_relevant"
        out.score = noisy_or([neg_score, MAIL_IMAGE_SCORE])
    else:
        out.status = "unclassified"
        if best_id is not None and best > 0:
            out.weak_candidate = best_id
            out.notes.append("Nur schwache Hinweise – keine Einstufung")

    if out.status in ("relevant", "potential"):
        cat = categories[out.category_id]            # type: ignore[index]
        if cat["area"] == "vermietung":
            out.property_id = out_prop_id
            if out_prop_ambiguous:
                engine_flags.add("immobilie_mehrdeutig")
        ys = suggest_year(doc.payment_date, doc.svc_start, doc.svc_end, doc.invoice_date, doc.document_date,
                          th.year_min)
        out.years, out.year_basis, out.year_confidence = ys.years, ys.basis, ys.confidence
        out.year_suggestion = ys.suggestion
        engine_flags.update(ys.notes)
        rows = [{"category_id": out.category_id, "tax_year": y, "property_id": out.property_id}
                for y in (out.years or [None])]
    else:
        rows = []
    out.flags = fl.compute_flags(out.status, rows, categories, doc.extraction_status, reviewed=False,
                                 engine_flags=engine_flags)
    return out


# ------------------------------------------------------------------ Begründung


def build_reason(d: Decision, categories: dict[int, dict], prop_names: dict[int, str]) -> str:
    parts: list[str] = []
    if d.status in ("relevant", "potential") and d.category_id:
        parts.append(f"Kategorie „{categories[d.category_id]['name']}“, Sicherheit {round(d.score * 100)} %.")
        own = [h for h in d.hits if h.rule.category_id == d.category_id]
        parts.append("Regeln: " + "; ".join(
            f"{h.rule.name} ({h.where}{'' if h.in_head else ', nur im Textverlauf'}, {h.effective:.2f})"
            for h in sorted(own, key=lambda x: x.effective, reverse=True)[:6]) + ".")
        if d.context_boost:
            parts.append("Immobilienbezug stärkt die Einstufung.")
        if categories[d.category_id]["area"] == "vermietung":
            if d.property_id:
                ev = next((m.evidence for m in d.property_candidates if m.property_id == d.property_id), [])
                parts.append(f"Immobilie „{prop_names.get(d.property_id, '?')}“ ({round(d.property_confidence * 100)} %): "
                             + ", ".join(ev) + ".")
            elif "immobilie_mehrdeutig" in d.flags:
                parts.append("Immobilie nicht gesetzt: mehrere Objekte passen ähnlich gut.")
            else:
                parts.append("Immobilie nicht gesetzt: keine ausreichend sichere Übereinstimmung.")
        if d.years:
            parts.append(f"Steuerjahr {d.years[0]} aus {BASIS_LABELS.get(d.year_basis or '', d.year_basis)}.")
        elif d.year_suggestion:
            parts.append(f"Steuerjahr offen (Vorschlag {d.year_suggestion}, zu unsicher für automatische Zuordnung).")
        else:
            parts.append("Steuerjahr offen.")
    elif d.status == "not_relevant":
        if d.mail_image:
            parts.append("Kleines oder eingebettetes Bild, das nur aus E-Mails stammt (vermutlich Logo oder Signatur), "
                         "ohne eigenen steuerlichen Hinweis in Dateiname oder Text; Betreff und Absender der Mail "
                         "zählen für das Bild nicht.")
            if d.negative_hits:
                parts.append("Zusätzlich: " + "; ".join(f"{h.rule.name} ({h.where})" for h in d.negative_hits) + ".")
        else:
            parts.append("Nur Hinweise auf Werbung/Signatur/Bildanhang, keine steuerlichen Hinweise: "
                         + "; ".join(f"{h.rule.name} ({h.where})" for h in d.negative_hits) + ".")
    else:
        parts.append("Keine ausreichenden Hinweise für eine Einstufung.")
    parts.extend(d.notes)
    return " ".join(parts)


# ------------------------------------------------------------------ Speichern


def _categories(conn: sqlite3.Connection) -> dict[int, dict]:
    return {r["id"]: dict(r) for r in conn.execute(
        "SELECT id, code, name, area, always_review, review_hint FROM tax_categories")}


def _details(d: Decision, doc: DocInput, categories: dict[int, dict], sig: list) -> dict:
    def hit(h: Hit) -> dict:
        return {"rule_id": h.rule.id, "rule": h.rule.name, "category": h.rule.category_code, "scope": h.where,
                "matched": h.matched, "weight": h.rule.weight, "effective": h.effective, "head": h.in_head}

    return {
        "sig": sig, "score": d.score, "second_score": d.second_score,
        "hits": [hit(h) for h in d.hits], "negative": [hit(h) for h in d.negative_hits],
        "weak_candidate": categories[d.weak_candidate]["code"] if d.weak_candidate else None,
        "property": {"id": d.property_id, "confidence": d.property_confidence,
                     "candidates": [{"id": m.property_id, "confidence": m.confidence, "evidence": m.evidence}
                                    for m in d.property_candidates]},
        "year": {"years": d.years, "basis": d.year_basis, "confidence": d.year_confidence,
                 "suggestion": d.year_suggestion},
        "flags": d.flags, "context_boost": d.context_boost, "mail_image": d.mail_image,
    }


def last_signature(conn: sqlite3.Connection, document_id: int) -> list | None:
    row = conn.execute("SELECT details_json FROM classification_history WHERE document_id=? ORDER BY id DESC LIMIT 1",
                       (document_id,)).fetchone()
    if not row or not row["details_json"]:
        return None
    try:
        return json.loads(row["details_json"]).get("sig")
    except json.JSONDecodeError:
        return None


def apply_decision(conn: sqlite3.Connection, doc: DocInput, d: Decision, categories: dict[int, dict],
                   prop_names: dict[int, str]) -> str:
    """Schreibt das Ergebnis. Rückgabe: ``skipped_manual``, ``unchanged`` oder ``changed``."""
    row = conn.execute("SELECT manually_reviewed, classification_status FROM documents WHERE id=?", (doc.id,)).fetchone()
    manual_rows = conn.execute("SELECT COUNT(*) FROM document_tax_assignments WHERE document_id=? AND source='manual'",
                               (doc.id,)).fetchone()[0]
    if row["manually_reviewed"] or manual_rows:
        return "skipped_manual"
    sig = [d.status, d.category_id, d.property_id, d.years, d.flags]
    previous = last_signature(conn, doc.id)
    conn.execute("DELETE FROM document_tax_assignments WHERE document_id=? AND source='auto'", (doc.id,))
    if d.status in ("relevant", "potential") and d.category_id:
        for y in (d.years or [None]):
            if y is not None:
                conn.execute("INSERT OR IGNORE INTO tax_years(year) VALUES (?)", (y,))
            conn.execute(
                "INSERT INTO document_tax_assignments(document_id, tax_year, category_id, property_id, source, "
                "category_confidence, property_confidence, year_basis, year_confidence, updated_at) "
                "VALUES (?,?,?,?, 'auto', ?,?,?,?, datetime('now'))",
                (doc.id, y, d.category_id, d.property_id, d.score,
                 d.property_confidence if d.property_id else None, d.year_basis if y is not None else None,
                 d.year_confidence if y is not None else None))
    conn.execute("UPDATE documents SET classification_status=?, classified_at=datetime('now'), review_flags=? WHERE id=?",
                 (d.status, fl.join_flags(d.flags), doc.id))
    meaningful = d.hits or d.negative_hits or previous is not None or (d.mail_image and d.status == "not_relevant")
    if meaningful and previous != sig:
        top = None
        pool = [h for h in d.hits if h.rule.category_id == d.category_id] if d.category_id else d.negative_hits
        if pool:
            top = max(pool, key=lambda h: h.effective).rule.id
        conn.execute(
            "INSERT INTO classification_history(document_id, status, category_id, rule_id, reason, confidence, source, "
            "details_json) VALUES (?,?,?,?,?,?, 'auto', ?)",
            (doc.id, d.status, d.category_id, top, build_reason(d, categories, prop_names), d.score,
             json.dumps(_details(d, doc, categories, sig), ensure_ascii=False)))
        return "changed"
    return "unchanged"


# ------------------------------------------------------------------ Lauf


@dataclass
class ClassifySummary:
    run_id: int
    total: int = 0
    done: int = 0
    relevant: int = 0
    potential: int = 0
    not_relevant: int = 0
    unclassified: int = 0
    skipped_manual: int = 0
    failed: int = 0
    status: str = "finished"


def pending_ids(conn: sqlite3.Connection, mode: str = "pending", include_unread: bool = False) -> list[int]:
    """``pending``: noch nie eingestuft; ``all``: alle nicht manuell geprüften (nach Regeländerungen)."""
    where = ["manually_reviewed=0"]
    if not include_unread:
        where.append("extraction_status!='pending'")
    if mode == "pending":
        where.append("classified_at IS NULL")
    return [r[0] for r in conn.execute(f"SELECT id FROM documents WHERE {' AND '.join(where)} ORDER BY id")]


def run_classification(conn: sqlite3.Connection, mode: str = "pending", ids: list[int] | None = None,
                       progress: Progress | None = None, cancel: Cancel | None = None,
                       include_unread: bool = False) -> ClassifySummary:
    sync_default_rules(conn)
    todo = ids if ids is not None else pending_ids(conn, mode, include_unread)
    cur = conn.execute("INSERT INTO processing_runs(kind, total) VALUES ('classify', ?)", (len(todo),))
    conn.commit()
    s = ClassifySummary(run_id=int(cur.lastrowid), total=len(todo))
    rules = load_rules(conn)
    keys = props.list_keys(conn, only_enabled=True)
    categories = _categories(conn)
    th = Thresholds.from_db(conn)
    mail_policy = mailimages.Policy.from_db(conn)
    prop_names = {p["id"]: p["name"] for p in props.list_properties(conn)}
    if mode == "all" and ids is None:
        s.skipped_manual = conn.execute("SELECT COUNT(*) FROM documents WHERE manually_reviewed=1").fetchone()[0]
    try:
        for doc_id in todo:
            if cancel and cancel():
                s.status = "cancelled"
                break
            try:
                doc = load_doc_input(conn, doc_id, mail_policy)
                if doc is None:
                    continue
                decision = decide(doc, rules, keys, categories, th)
                result = apply_decision(conn, doc, decision, categories, prop_names)
                if result == "skipped_manual":
                    s.skipped_manual += 1
                else:
                    setattr(s, decision.status, getattr(s, decision.status) + 1)
            except Exception as exc:  # noqa: BLE001 - ein Dokument darf den Lauf nicht beenden
                conn.rollback()
                s.failed += 1
                conn.execute("INSERT INTO processing_errors(run_id, document_id, stage, error_type, message) "
                             "VALUES (?,?, 'classification', ?, ?)", (s.run_id, doc_id, type(exc).__name__, str(exc)[:500]))
            s.done += 1
            if s.done % 50 == 0:
                conn.commit()
            if progress:
                progress(s.done, s.total, "Einstufung")
    except BaseException as exc:
        s.status = "failed" if isinstance(exc, Exception) else "cancelled"
        _finish(conn, s)
        raise
    _finish(conn, s)
    return s


def _finish(conn: sqlite3.Connection, s: ClassifySummary) -> None:
    conn.commit()
    conn.execute("UPDATE processing_runs SET finished_at=datetime('now'), status=?, done=?, errors=? WHERE id=?",
                 (s.status, s.done, s.failed, s.run_id))
    conn.commit()


def classify_one(conn: sqlite3.Connection, document_id: int) -> str | None:
    """Stuft ein einzelnes Dokument neu ein (z. B. nach Korrektur der Metadaten). Rückgabe: Status oder ``None``."""
    sync_default_rules(conn)
    doc = load_doc_input(conn, document_id)
    if doc is None:
        return None
    categories = _categories(conn)
    prop_names = {p["id"]: p["name"] for p in props.list_properties(conn)}
    d = decide(doc, load_rules(conn), props.list_keys(conn, only_enabled=True), categories, Thresholds.from_db(conn))
    apply_decision(conn, doc, d, categories, prop_names)
    conn.commit()
    return d.status


__all__ = ["Decision", "DocInput", "Thresholds", "decide", "run_classification", "classify_one"]
