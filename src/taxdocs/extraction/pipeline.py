"""Verarbeitung der erfassten Dokumente: Datei finden, prüfen, Text lesen, Metadaten erkennen, speichern."""

from __future__ import annotations

import json
import os
import sqlite3
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .. import config, mailimages, overrides
from .. import settings as cfg
from ..hashing import sha256_file
from ..scanner import fs_path
from . import ocr
from .metadata import DocumentContext, detect_metadata
from .parsers import ExtractOptions, ExtractResult, extract_file

EXTRACTOR_VERSION = "1"

Progress = Callable[[int, int, str], None]
Cancel = Callable[[], bool]


@dataclass
class ExtractSummary:
    run_id: int
    total: int = 0
    done: int = 0
    ok: int = 0
    empty: int = 0
    failed: int = 0
    unsupported: int = 0
    ocr_unavailable: int = 0
    skipped: int = 0
    status: str = "finished"


def pending_ids(conn: sqlite3.Connection, mode: str = "pending") -> list[int]:
    """``pending``: nur neue; ``retry``: zusätzlich Fehlgeschlagene/OCR fehlte; ``all``: alle neu lesen."""
    if mode == "all":
        sql = "SELECT id FROM documents ORDER BY id"
    elif mode == "retry":
        # Übersprungene Logos und Mailbilder nur dann, wenn das Überspringen inzwischen ausgeschaltet ist.
        states = "'pending','failed','ocr_unavailable'" + ("" if mailimages.Policy.from_db(conn).skip_ocr else ",'skipped'")
        sql = f"SELECT id FROM documents WHERE extraction_status IN ({states}) OR extractor_version IS NOT ? ORDER BY id"
        return [r[0] for r in conn.execute(sql, (EXTRACTOR_VERSION,))]
    else:
        sql = "SELECT id FROM documents WHERE extraction_status='pending' ORDER BY id"
    return [r[0] for r in conn.execute(sql)]


def resolve_file(conn: sqlite3.Connection, document_id: int, sha256: str) -> tuple[Path | None, str | None]:
    """Findet eine erreichbare Datei, deren Hash zum erfassten Dokument passt. Rückgabe (Pfad, Fehlertext)."""
    rows = conn.execute(
        "SELECT location_type, path, stored_path FROM document_locations WHERE document_id=? "
        "ORDER BY CASE location_type WHEN 'email_attachment' THEN 0 ELSE 1 END, id", (document_id,)).fetchall()
    reachable = mismatch = False
    for r in rows:
        cand = r["stored_path"] if r["location_type"] == "email_attachment" else r["path"]
        if not cand:
            continue
        p = fs_path(cand)
        if not os.path.isfile(p):
            continue
        reachable = True
        try:
            if sha256_file(p) == sha256:
                return Path(p), None
            mismatch = True
        except OSError:
            continue
    if mismatch:
        return None, "Datei wurde seit der Erfassung verändert (Hash weicht ab); bitte Ordner neu einlesen"
    if not reachable:
        return None, "Originaldatei nicht erreichbar (z. B. NAS getrennt oder Datei verschoben)"
    return None, "Originaldatei nicht lesbar"


def _context(conn: sqlite3.Connection, document_id: int, own_name: str) -> DocumentContext:
    names = [own_name]
    ctx = DocumentContext()
    for r in conn.execute(
            "SELECT l.file_name, e.sender, e.sender_name, e.subject, e.date_iso FROM document_locations l "
            "LEFT JOIN emails e ON e.id=l.email_id WHERE l.document_id=? ORDER BY l.id", (document_id,)):
        if r["file_name"] and r["file_name"] not in names:
            names.append(r["file_name"])
        if r["sender"] and not ctx.email_sender:
            ctx.email_sender, ctx.email_subject, ctx.email_date = r["sender"], r["subject"], r["date_iso"]
            ctx.email_sender_name = r["sender_name"]
    ctx.file_names = names
    return ctx


def _log_problem(conn: sqlite3.Connection, run_id: int | None, document_id: int, stage: str,
                 error_type: str, message: str) -> None:
    conn.execute("INSERT INTO processing_errors(run_id, document_id, stage, error_type, message) VALUES (?,?,?,?,?)",
                 (run_id, document_id, stage, error_type, message[:500]))


def _options(conn: sqlite3.Connection) -> ExtractOptions:
    return ExtractOptions(languages=cfg.get(conn, "ocr.languages"), dpi=cfg.get_int(conn, "ocr.dpi"),
                          max_pages=cfg.get_int(conn, "ocr.max_pages"), tmp_dir=config.tmp_dir())


def process_document(conn: sqlite3.Connection, document_id: int, opts: ExtractOptions | None = None,
                     run_id: int | None = None, mail_policy: mailimages.Policy | None = None) -> str:
    """Liest ein Dokument und speichert Text und Metadaten. Gibt den Extraktionsstatus zurück."""
    doc = conn.execute("SELECT id, sha256, file_name, size_bytes FROM documents WHERE id=?", (document_id,)).fetchone()
    if doc is None:
        raise KeyError(document_id)
    opts = opts or _options(conn)
    limit = cfg.get_int(conn, "extract.max_file_mb") * 1024 * 1024

    mail_policy = mail_policy or mailimages.Policy.from_db(conn)
    if mail_policy.skip_ocr and mailimages.is_mail_image(conn, document_id, mail_policy):
        # Logo/Signaturbild aus einer E-Mail: spart die Texterkennung, die Datei wird nicht einmal geöffnet.
        res = ExtractResult(status="skipped", notes=["Logo/Mailbild: Texterkennung übersprungen"])
    else:
        path, problem = resolve_file(conn, document_id, doc["sha256"])
        if path is None:
            res = ExtractResult(status="failed", error=problem)
        elif doc["size_bytes"] > limit:
            res = ExtractResult(status="failed", error="Datei größer als das eingestellte Limit")
        else:
            res = extract_file(path, opts, hint_name=doc["file_name"])

    ctx = _context(conn, document_id, doc["file_name"])
    md = detect_metadata(res.text, ctx)
    prov = dict(md.provenance)
    if res.notes:
        prov["_hinweise"] = "; ".join(res.notes)[:500]

    conn.execute(
        "UPDATE documents SET extracted_text=?, text_source=?, extraction_status=?, extraction_error=?, "
        "extracted_at=datetime('now'), page_count=?, document_date=?, invoice_date=?, service_period_start=?, "
        "service_period_end=?, payment_date=?, issuer=?, recipient=?, invoice_number=?, amount=?, currency=?, "
        "document_kind=?, metadata_json=?, extractor_version=? WHERE id=?",
        (res.text or None, res.source, res.status, res.error, res.page_count, md.document_date, md.invoice_date,
         md.service_period_start, md.service_period_end, md.payment_date, md.issuer, md.recipient,
         md.invoice_number, md.amount, md.currency, md.document_kind, json.dumps(prov, ensure_ascii=False),
         EXTRACTOR_VERSION, document_id))
    overrides.apply_overrides(conn, document_id)
    if res.status in ("failed", "ocr_unavailable", "unsupported") and res.error:
        _log_problem(conn, run_id, document_id, "extraction", res.status, res.error)
    conn.commit()
    return res.status


def run_extraction(conn: sqlite3.Connection, mode: str = "pending", ids: list[int] | None = None,
                   progress: Progress | None = None, cancel: Cancel | None = None) -> ExtractSummary:
    todo = ids if ids is not None else pending_ids(conn, mode)
    cur = conn.execute("INSERT INTO processing_runs(kind, total) VALUES ('extract', ?)", (len(todo),))
    conn.commit()
    s = ExtractSummary(run_id=int(cur.lastrowid), total=len(todo))
    opts = _options(conn)
    mail_policy = mailimages.Policy.from_db(conn)
    ocr.clean_tmp(opts.tmp_dir)
    try:
        for doc_id in todo:
            if cancel and cancel():
                s.status = "cancelled"
                break
            try:
                status = process_document(conn, doc_id, opts, s.run_id, mail_policy)
            except Exception as exc:  # noqa: BLE001 - ein Dokument darf den Lauf nicht beenden
                conn.rollback()
                _log_problem(conn, s.run_id, doc_id, "extraction", type(exc).__name__, str(exc))
                conn.execute("UPDATE documents SET extraction_status='failed', extraction_error=? WHERE id=?",
                             (f"{type(exc).__name__}: {str(exc)[:200]}", doc_id))
                conn.commit()
                status = "failed"
            s.done += 1
            if status == "done":
                s.ok += 1
            elif status in ("empty", "unsupported", "ocr_unavailable", "skipped"):
                setattr(s, status, getattr(s, status) + 1)
            else:
                s.failed += 1
            if progress:
                progress(s.done, s.total, "Texterkennung")
    except BaseException as exc:
        s.status = "failed" if isinstance(exc, Exception) else "cancelled"
        _finish(conn, s)
        raise
    finally:
        ocr.clean_tmp(opts.tmp_dir)
    _finish(conn, s)
    return s


def _finish(conn: sqlite3.Connection, s: ExtractSummary) -> None:
    conn.execute("UPDATE processing_runs SET finished_at=datetime('now'), status=?, done=?, errors=? WHERE id=?",
                 (s.status, s.done, s.failed + s.ocr_unavailable, s.run_id))
    conn.commit()
