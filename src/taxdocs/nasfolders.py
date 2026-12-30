"""Ordnerstruktur eines NAS-Verzeichnisses: einlesen, auswählen, Jahresvorschlag, Arbeitsbereich.

Es werden ausschließlich Ordnernamen und Dateizahlen gelesen (reines Verzeichnislisting, keine Dateiinhalte) und in der
lokalen Datenbank gespeichert. Welche Ordner gescannt werden, entscheidet allein die Auswahl in ``nas_folders``;
Neues ist zunächst nicht ausgewählt. Originale werden nie verändert.
"""

from __future__ import annotations

import os
import re
import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime

from . import repository as repo
from . import settings
from .scanner import fs_path, is_system_dir, join_rel

Progress = Callable[[int, int, str], None]
Cancel = Callable[[], bool]

SCOPE_SETTING = "nas.scope_limit"
_YEAR_RE = re.compile(r"(?<!\d)(19\d{2}|20\d{2})(?!\d)")


def normalize_root(path: str) -> str:
    """Einheitliche Schreibweise des Startordners, damit dieselbe Auswahl wiedergefunden wird."""
    p = (path or "").strip()
    return os.path.normpath(p) if p else ""


def years_in(text: str) -> list[int]:
    """Alle vierstelligen Jahreszahlen (1900–2099), die als eigene Zahl im Text stehen."""
    return [int(m) for m in _YEAR_RE.findall(text)]


def folder_years(rel_path: str) -> list[int]:
    """Jahreszahlen im Pfad (alle Ordnernamen), aufsteigend und ohne Doppelte."""
    return sorted(set(years_in(rel_path.replace("/", " "))))


def folder_name(rel_path: str) -> str:
    return rel_path.rsplit("/", 1)[-1] if rel_path else "(Startordner)"


# ------------------------------------------------------------------ Einlesen


@dataclass
class ReadResult:
    folders: int = 0
    files: int = 0
    errors: int = 0
    new_folders: int = 0
    removed_folders: int = 0
    status: str = "finished"


def read_structure(conn: sqlite3.Connection, root: str, progress: Progress | None = None,
                   cancel: Cancel | None = None) -> ReadResult:
    """Liest alle Ordner unterhalb von ``root`` samt Anzahl der Dateien direkt im Ordner.

    Vorhandene Auswahl bleibt erhalten, neue Ordner sind nicht ausgewählt, verschwundene Ordner werden entfernt.
    Bei Abbruch wird nichts gespeichert.
    """
    root = normalize_root(root)
    res = ReadResult()
    found: dict[str, tuple[int, int]] = {}
    base = fs_path(root)

    def on_error(exc: OSError) -> None:
        res.errors += 1

    for dirpath, dirs, files in os.walk(base, onerror=on_error, followlinks=False):
        if cancel and cancel():
            res.status = "cancelled"
            return res
        dirs[:] = sorted(d for d in dirs if not is_system_dir(d))
        rel = os.path.relpath(dirpath, base)
        rel = "" if rel == "." else rel.replace(os.sep, "/")
        depth = rel.count("/") + 1 if rel else 0
        found[rel] = (depth, len(files))
        res.files += len(files)
        if progress and len(found) % 50 == 0:
            progress(len(found), 0, f"{len(found)} Ordner gelesen")

    old = {r["rel_path"] for r in conn.execute("SELECT rel_path FROM nas_folders WHERE root=?", (root,))}
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with conn:
        for rel, (depth, count) in found.items():
            conn.execute(
                "INSERT INTO nas_folders(root, rel_path, depth, file_count, selected, read_at) VALUES (?,?,?,?,0,?) "
                "ON CONFLICT(root, rel_path) DO UPDATE SET depth=excluded.depth, file_count=excluded.file_count, "
                "read_at=excluded.read_at", (root, rel, depth, count, stamp))
        gone = old - set(found)
        for rel in gone:
            conn.execute("DELETE FROM nas_folders WHERE root=? AND rel_path=?", (root, rel))
    res.folders = len(found)
    res.new_folders = len(set(found) - old)
    res.removed_folders = len(gone)
    if progress:
        progress(res.folders, res.folders, f"{res.folders} Ordner gelesen")
    return res


# ------------------------------------------------------------------ Abfragen


def has_structure(conn: sqlite3.Connection, root: str) -> bool:
    root = normalize_root(root)
    return bool(root) and conn.execute("SELECT 1 FROM nas_folders WHERE root=? LIMIT 1", (root,)).fetchone() is not None


def read_at(conn: sqlite3.Connection, root: str) -> str:
    row = conn.execute("SELECT MAX(read_at) FROM nas_folders WHERE root=?", (normalize_root(root),)).fetchone()
    return row[0] or ""


def _sort_key(rel: str) -> list[str]:
    return [p.casefold() for p in rel.split("/")] if rel else []


def list_folders(conn: sqlite3.Connection, root: str) -> list[dict]:
    """Alle Ordner in Baumreihenfolge, jeweils mit Dateien direkt im Ordner und samt Unterordnern."""
    root = normalize_root(root)
    rows = [dict(r) for r in conn.execute(
        "SELECT rel_path, depth, file_count, selected FROM nas_folders WHERE root=?", (root,))]
    rows.sort(key=lambda r: _sort_key(r["rel_path"]))
    # Summe samt Unterordnern: in Baumreihenfolge stehen Unterordner direkt hinter ihrem Ordner.
    total = {r["rel_path"]: r["file_count"] for r in rows}
    for r in sorted(rows, key=lambda r: -r["depth"]):
        if r["rel_path"]:
            parent = r["rel_path"].rsplit("/", 1)[0] if "/" in r["rel_path"] else ""
            if parent in total:
                total[parent] += total[r["rel_path"]]
    for r in rows:
        r["total_files"] = total[r["rel_path"]]
        r["selected"] = bool(r["selected"])
        r["years"] = folder_years(r["rel_path"])
    return rows


def selected_folders(conn: sqlite3.Connection, root: str) -> list[str]:
    root = normalize_root(root)
    rows = conn.execute("SELECT rel_path FROM nas_folders WHERE root=? AND selected=1", (root,)).fetchall()
    return sorted((r[0] for r in rows), key=_sort_key)


def selection_counts(conn: sqlite3.Connection, root: str) -> dict[str, int]:
    root = normalize_root(root)
    r = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(selected),0), COALESCE(SUM(file_count),0), "
        "COALESCE(SUM(CASE WHEN selected=1 THEN file_count ELSE 0 END),0) FROM nas_folders WHERE root=?",
        (root,)).fetchone()
    return {"folders": r[0], "selected": r[1], "files": r[2], "selected_files": r[3]}


def available_years(conn: sqlite3.Connection, root: str) -> list[int]:
    """Jahreszahlen, die in Ordnerpfaden vorkommen, neueste zuerst."""
    years: set[int] = set()
    for (rel,) in conn.execute("SELECT rel_path FROM nas_folders WHERE root=?", (normalize_root(root),)):
        years.update(folder_years(rel))
    return sorted(years, reverse=True)


# ------------------------------------------------------------------ Auswahl ändern


def _descendants(conn: sqlite3.Connection, root: str, rel: str) -> list[str]:
    if not rel:
        return [r[0] for r in conn.execute("SELECT rel_path FROM nas_folders WHERE root=?", (root,))]
    like = rel.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "/%"
    return [r[0] for r in conn.execute(
        "SELECT rel_path FROM nas_folders WHERE root=? AND (rel_path=? OR rel_path LIKE ? ESCAPE '\\')",
        (root, rel, like))]


def set_selected(conn: sqlite3.Connection, root: str, rel_paths: Iterable[str], selected: bool,
                 with_subfolders: bool = False) -> int:
    """Setzt die Auswahl für die genannten Ordner (optional samt allen Unterordnern). Gibt die Zahl geänderter Ordner zurück."""
    root = normalize_root(root)
    targets: set[str] = set()
    for rel in rel_paths:
        targets.update(_descendants(conn, root, rel) if with_subfolders else [rel])
    changed = 0
    with conn:
        for rel in targets:
            cur = conn.execute("UPDATE nas_folders SET selected=? WHERE root=? AND rel_path=? AND selected<>?",
                               (int(selected), root, rel, int(selected)))
            changed += cur.rowcount
    return changed


def set_all(conn: sqlite3.Connection, root: str, selected: bool) -> int:
    root = normalize_root(root)
    with conn:
        cur = conn.execute("UPDATE nas_folders SET selected=? WHERE root=? AND selected<>?",
                           (int(selected), root, int(selected)))
    return cur.rowcount


def year_folders(conn: sqlite3.Connection, root: str, year: int) -> list[str]:
    """Ordner, in deren Pfad (Ordnername oder übergeordneter Ordner) das Jahr als eigene Zahl vorkommt."""
    root = normalize_root(root)
    return [r[0] for r in conn.execute("SELECT rel_path FROM nas_folders WHERE root=?", (root,))
            if year in folder_years(r[0])]


def suggest_year(conn: sqlite3.Connection, root: str, year: int, replace: bool = True) -> int:
    """Wählt alle Ordner des Jahres aus. ``replace``: vorher alles abwählen (sonst wird nur ergänzt)."""
    root = normalize_root(root)
    targets = year_folders(conn, root, year)
    with conn:
        if replace:
            conn.execute("UPDATE nas_folders SET selected=0 WHERE root=?", (root,))
        for rel in targets:
            conn.execute("UPDATE nas_folders SET selected=1 WHERE root=? AND rel_path=?", (root, rel))
    return len(targets)


def default_year(conn: sqlite3.Connection, root: str, today: datetime | None = None) -> int | None:
    """Das laufende Jahr, falls es in den Ordnern vorkommt, sonst das neueste frühere, sonst das nächstliegende spätere."""
    this_year = (today or datetime.now()).year
    years = available_years(conn, root)
    if this_year in years:
        return this_year
    past = [y for y in years if y <= this_year]
    return past[0] if past else (years[-1] if years else None)


# ------------------------------------------------------------------ Arbeitsbereich (Lesen und Einstufen)


def scope_enabled(conn: sqlite3.Connection) -> bool:
    return settings.get_bool(conn, SCOPE_SETTING)


def scope_root(conn: sqlite3.Connection) -> str | None:
    """Startordner, auf den sich der Arbeitsbereich bezieht; ``None``, wenn nichts eingeschränkt wird."""
    if not scope_enabled(conn):
        return None
    root = normalize_root(repo.get_setting(conn, "nas_path"))
    return root if root and has_structure(conn, root) else None


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path))


def scope_document_ids(conn: sqlite3.Connection) -> set[int] | None:
    """IDs der Dokumente im Arbeitsbereich: alle E-Mail-Anhänge und alle Dateien in ausgewählten NAS-Ordnern.

    ``None`` bedeutet: keine Einschränkung (keine Ordnerstruktur eingelesen oder Einschränkung ausgeschaltet).
    """
    root = scope_root(conn)
    if root is None:
        return None
    allowed = {_norm(join_rel(root, rel)) for rel in selected_folders(conn, root)}
    ids: set[int] = set()
    for doc_id, ltype, path in conn.execute("SELECT document_id, location_type, path FROM document_locations"):
        if ltype != "nas":
            ids.add(doc_id)
        elif _norm(os.path.dirname(path)) in allowed:
            ids.add(doc_id)
    return ids


def restrict_to_scope(conn: sqlite3.Connection, ids: list[int]) -> list[int]:
    """Filtert eine ID-Liste auf den Arbeitsbereich (Reihenfolge bleibt erhalten)."""
    scope = scope_document_ids(conn)
    return ids if scope is None else [i for i in ids if i in scope]


def refresh_scope_table(conn: sqlite3.Connection) -> int:
    """Füllt die (nur für diese Verbindung gültige) temporäre Tabelle ``scope_documents`` mit dem Arbeitsbereich.

    Ohne Einschränkung enthält sie alle Dokumente. Gibt die Zahl der Dokumente im Arbeitsbereich zurück.
    """
    ids = scope_document_ids(conn)
    conn.execute("CREATE TEMP TABLE IF NOT EXISTS scope_documents (document_id INTEGER PRIMARY KEY)")
    conn.execute("DELETE FROM temp.scope_documents")
    if ids is None:
        conn.execute("INSERT INTO temp.scope_documents SELECT id FROM documents")
    else:
        conn.executemany("INSERT INTO temp.scope_documents VALUES (?)", ((i,) for i in ids))
    conn.commit()                       # keine offene Transaktion zurücklassen (sonst veraltet der Lesestand)
    return conn.execute("SELECT COUNT(*) FROM temp.scope_documents").fetchone()[0]
