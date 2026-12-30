"""Erfassung von NAS-Dateien und MBOX-Nachrichten in die lokale Datenbank."""

from __future__ import annotations

import email
import mimetypes
import os
import re
import sqlite3
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC
from email import policy
from email.message import EmailMessage
from email.utils import getaddresses, parsedate_to_datetime
from html.parser import HTMLParser
from pathlib import Path

from .hashing import sha256_bytes, sha256_file
from .mbox_reader import iter_mbox
from .scanner import fs_path, iter_files, iter_files_in

Progress = Callable[[str, int], None]
Cancel = Callable[[], bool]


@dataclass
class ScanSummary:
    run_id: int = 0
    files_seen: int = 0
    files_new: int = 0
    files_duplicate: int = 0
    files_unchanged: int = 0
    files_error: int = 0
    mails_seen: int = 0
    mails_new: int = 0
    mails_duplicate: int = 0
    status: str = "finished"
    errors: list[str] = field(default_factory=list)


# ---------------------------------------------------------------- Hilfsfunktionen


def _start_run(conn: sqlite3.Connection, source_type: str, source_path: str) -> int:
    cur = conn.execute("INSERT INTO scan_runs(source_type, source_path) VALUES (?, ?)", (source_type, source_path))
    conn.commit()
    return int(cur.lastrowid)


def _finish_run(conn: sqlite3.Connection, s: ScanSummary) -> None:
    conn.execute(
        "UPDATE scan_runs SET finished_at=datetime('now'), status=?, files_seen=?, files_new=?, "
        "files_duplicate=?, files_unchanged=?, files_error=?, mails_seen=?, mails_new=?, mails_duplicate=? "
        "WHERE id=?",
        (s.status, s.files_seen, s.files_new, s.files_duplicate, s.files_unchanged, s.files_error,
         s.mails_seen, s.mails_new, s.mails_duplicate, s.run_id),
    )
    conn.commit()


def _log_error(conn: sqlite3.Connection, run_id: int, location: str, exc: BaseException) -> None:
    # Bewusst nur Fehlertyp und Systemmeldung, keine Dokumentinhalte.
    conn.execute(
        "INSERT INTO scan_errors(scan_run_id, location, error_type, message) VALUES (?,?,?,?)",
        (run_id, location, type(exc).__name__, str(exc)[:500]),
    )


def _file_type(name: str) -> str:
    ext = os.path.splitext(name)[1].lower().lstrip(".")
    return ext or "unbekannt"


def _upsert_document(conn: sqlite3.Connection, sha: str, name: str, size: int) -> tuple[int, bool]:
    row = conn.execute("SELECT id FROM documents WHERE sha256=?", (sha,)).fetchone()
    if row:
        return int(row["id"]), False
    mime = mimetypes.guess_type(name)[0]
    cur = conn.execute(
        "INSERT INTO documents(sha256, file_name, file_type, mime_type, size_bytes) VALUES (?,?,?,?,?)",
        (sha, name, _file_type(name), mime, size),
    )
    return int(cur.lastrowid), True


# ---------------------------------------------------------------- NAS


def scan_nas(conn: sqlite3.Connection, root: str | Path, progress: Progress | None = None,
             cancel: Cancel | None = None, folders: Sequence[str] | None = None) -> ScanSummary:
    """Erfasst Dateien aus dem NAS. Originale werden ausschließlich gelesen.

    Ohne ``folders`` rekursiv alles unterhalb von ``root``. Mit ``folders`` (relative Pfade, ``''`` = Startordner)
    nur die Dateien, die direkt in diesen Ordnern liegen.
    """
    root = str(root)
    if not os.path.isdir(fs_path(root)):
        raise FileNotFoundError("Der angegebene NAS-Pfad existiert nicht oder ist kein Verzeichnis.")
    s = ScanSummary(run_id=_start_run(conn, "nas", root))

    def walk_error(location: str, exc: OSError) -> None:
        s.files_error += 1
        _log_error(conn, s.run_id, location, exc)

    try:
        files = iter_files(root, walk_error) if folders is None else iter_files_in(root, folders, walk_error)
        for path in files:
            if cancel and cancel():
                s.status = "cancelled"
                break
            s.files_seen += 1
            try:
                _process_nas_file(conn, s, path)
            except Exception as exc:  # noqa: BLE001 - ein Fehler darf den Scan nicht beenden
                s.files_error += 1
                _log_error(conn, s.run_id, path, exc)
            if s.files_seen % 200 == 0:
                conn.commit()
            if progress and s.files_seen % 25 == 0:
                progress("nas", s.files_seen)
    except BaseException as exc:
        # Streamlit bricht ein laufendes Skript per BaseException ab (z. B. bei einem Klick während des Scans).
        s.status = "failed" if isinstance(exc, Exception) else "cancelled"
        _finish_run(conn, s)
        raise
    if progress:
        progress("nas", s.files_seen)
    _finish_run(conn, s)
    return s


def _process_nas_file(conn: sqlite3.Connection, s: ScanSummary, path: str) -> None:
    st = os.stat(fs_path(path))
    loc = conn.execute(
        "SELECT id, document_id, size_bytes, mtime_ns FROM document_locations "
        "WHERE location_type='nas' AND path=?", (path,)
    ).fetchone()
    if loc and loc["size_bytes"] == st.st_size and loc["mtime_ns"] == st.st_mtime_ns:
        conn.execute("UPDATE document_locations SET last_seen_at=datetime('now'), scan_run_id=? WHERE id=?",
                     (s.run_id, loc["id"]))
        s.files_unchanged += 1
        return
    sha = sha256_file(fs_path(path))
    name = os.path.basename(path)
    doc_id, created = _upsert_document(conn, sha, name, st.st_size)
    if loc:
        conn.execute(
            "UPDATE document_locations SET document_id=?, size_bytes=?, mtime_ns=?, last_seen_at=datetime('now'), "
            "scan_run_id=? WHERE id=?", (doc_id, st.st_size, st.st_mtime_ns, s.run_id, loc["id"]))
        if loc["document_id"] == doc_id:
            s.files_unchanged += 1
            return
    else:
        conn.execute(
            "INSERT INTO document_locations(document_id, location_type, path, file_name, size_bytes, mtime_ns, "
            "scan_run_id) VALUES (?, 'nas', ?, ?, ?, ?, ?)",
            (doc_id, path, name, st.st_size, st.st_mtime_ns, s.run_id))
    if created:
        s.files_new += 1
    else:
        s.files_duplicate += 1


# ---------------------------------------------------------------- MBOX


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in ("br", "p", "div", "tr", "li"):
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def _html_to_text(html: str) -> str:
    p = _TextExtractor()
    p.feed(html)
    return re.sub(r"\n{3,}", "\n\n", "".join(p.parts)).strip()


def _body_text(msg: EmailMessage) -> str:
    try:
        part = msg.get_body(preferencelist=("plain", "html"))
    except Exception:  # noqa: BLE001
        part = None
    if part is None:
        return ""
    try:
        content = part.get_content()
    except Exception:  # noqa: BLE001 - z. B. unbekannter Zeichensatz
        content = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
    return _html_to_text(content) if part.get_content_type() == "text/html" else str(content)


def _header(msg: EmailMessage, name: str) -> str | None:
    try:
        value = msg[name]
        return str(value) if value is not None else None
    except Exception:  # noqa: BLE001 - fehlerhafte Header tolerieren
        return None


def _addresses(msg: EmailMessage, *names: str) -> str:
    values = []
    for n in names:
        h = _header(msg, n)
        if h:
            values.append(h)
    return ", ".join(a for _, a in getaddresses(values) if a)


def _sender_name(msg: EmailMessage) -> str | None:
    h = _header(msg, "From")
    if not h:
        return None
    for name, addr in getaddresses([h]):
        if addr and name.strip():
            return name.strip()[:120]
    return None


def _date_iso(value: str | None) -> str | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo:
            dt = dt.astimezone(UTC)
        return dt.isoformat()
    except Exception:  # noqa: BLE001
        return None


def safe_filename(name: str) -> str:
    name = re.sub(r"[\x00-\x1f\\/:*?\"<>|]", "_", name).strip(" .")
    return name[:150] or "unbenannt"


def _store_blob(attachments_dir: Path, sha: str, name: str, payload: bytes) -> Path:
    """Genau eine kontrollierte Kopie je Hash."""
    ext = re.sub(r"[^a-z0-9]", "", os.path.splitext(name)[1].lower())[:8]
    target = attachments_dir / sha[:2] / (sha + (f".{ext}" if ext else ""))
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(target.suffix + ".part")
        tmp.write_bytes(payload)
        os.replace(tmp, target)
    return target


def import_mbox(conn: sqlite3.Connection, mbox_path: str | Path, attachments_dir: str | Path,
                progress: Progress | None = None, cancel: Cancel | None = None) -> ScanSummary:
    """Liest eine MBOX-Datei (nur lesend) und erfasst Nachrichten sowie Anhänge."""
    mbox_path = str(mbox_path)
    if not os.path.isfile(mbox_path):
        raise FileNotFoundError("Die angegebene MBOX-Datei existiert nicht.")
    attachments_dir = Path(attachments_dir)
    s = ScanSummary(run_id=_start_run(conn, "mbox", mbox_path))
    try:
        for offset, raw in iter_mbox(mbox_path):
            if cancel and cancel():
                s.status = "cancelled"
                break
            s.mails_seen += 1
            try:
                with conn:
                    _import_message(conn, s, mbox_path, offset, raw, attachments_dir)
            except Exception as exc:  # noqa: BLE001
                s.files_error += 1
                _log_error(conn, s.run_id, f"mbox@{offset}", exc)
                conn.commit()
            if progress and s.mails_seen % 10 == 0:
                progress("mbox", s.mails_seen)
    except BaseException as exc:
        s.status = "failed" if isinstance(exc, Exception) else "cancelled"
        _finish_run(conn, s)
        raise
    if progress:
        progress("mbox", s.mails_seen)
    _finish_run(conn, s)
    return s


def _import_message(conn: sqlite3.Connection, s: ScanSummary, mbox_path: str, offset: int, raw: bytes,
                    attachments_dir: Path) -> None:
    msg_hash = sha256_bytes(raw)
    if conn.execute("SELECT 1 FROM emails WHERE message_hash=?", (msg_hash,)).fetchone():
        s.mails_duplicate += 1
        return
    msg = email.message_from_bytes(raw, policy=policy.default)
    message_id = (_header(msg, "Message-ID") or "").strip() or None
    # Gleiche Message-ID, aber andere Rohbytes (z. B. andere X-Gmail-Labels): als Dublette markieren,
    # aber trotzdem erfassen, damit keine Information verloren geht.
    first = (conn.execute("SELECT id FROM emails WHERE message_id=? ORDER BY id LIMIT 1", (message_id,)).fetchone()
             if message_id else None)
    cur = conn.execute(
        "INSERT INTO emails(message_hash, message_id, duplicate_of_email_id, mbox_source, mbox_offset, sender, "
        "sender_name, recipients, cc, date_header, date_iso, subject, body_text, scan_run_id) "
        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (msg_hash, message_id, first["id"] if first else None, mbox_path, offset, _addresses(msg, "From"),
         _sender_name(msg),
         _addresses(msg, "To", "Delivered-To"), _addresses(msg, "Cc"), _header(msg, "Date"),
         _date_iso(_header(msg, "Date")), _header(msg, "Subject"), _body_text(msg), s.run_id))
    email_id = int(cur.lastrowid)
    s.mails_new += 1

    for index, part in enumerate(msg.walk()):
        if part.is_multipart():
            continue
        try:
            filename = part.get_filename()
        except Exception:  # noqa: BLE001
            filename = None
        disposition = part.get_content_disposition()
        ctype = part.get_content_type()
        if ctype in ("text/plain", "text/html") and not filename and disposition != "attachment":
            continue
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        if not filename:
            filename = f"anhang_{index}{mimetypes.guess_extension(ctype) or ''}"
        filename = safe_filename(filename)
        sha = sha256_bytes(payload)
        stored = _store_blob(attachments_dir, sha, filename, payload)
        doc_id, created = _upsert_document(conn, sha, filename, len(payload))
        is_inline = int(disposition == "inline" or bool(part["Content-ID"]))
        conn.execute(
            "INSERT INTO email_attachments(email_id, document_id, part_index, file_name, content_type, is_inline, "
            "size_bytes, sha256) VALUES (?,?,?,?,?,?,?,?)",
            (email_id, doc_id, index, filename, ctype, is_inline, len(payload), sha))
        conn.execute(
            "INSERT OR IGNORE INTO document_locations(document_id, location_type, path, stored_path, file_name, "
            "size_bytes, email_id, scan_run_id) VALUES (?, 'email_attachment', ?, ?, ?, ?, ?, ?)",
            (doc_id, f"email:{msg_hash[:16]}/{index}/{filename}", str(stored), filename, len(payload),
             email_id, s.run_id))
        s.files_seen += 1
        if created:
            s.files_new += 1
        else:
            s.files_duplicate += 1
