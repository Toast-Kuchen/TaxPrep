"""Rekursive, rein lesende Dateierfassung."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

# Systemordner von NAS und Windows (Miniaturbilder, Papierkorb, Schnappschüsse): enthalten keine eigenen Dokumente
# und werden weder gezählt noch gescannt.
SYSTEM_DIR_NAMES = frozenset({
    "@eadir", "@recycle", "#recycle", "#snapshot", ".@__thumb", "$recycle.bin", "system volume information",
    ".trashes", ".spotlight-v100", ".fseventsd",
})


def is_system_dir(name: str) -> bool:
    low = name.lower()
    return low in SYSTEM_DIR_NAMES or low.startswith(".trash-")


def join_rel(root: str | Path, rel: str) -> str:
    """Startordner plus relativer Pfad mit ``/`` als Trenner (``''`` = der Startordner selbst)."""
    return os.path.join(str(root), *rel.split("/")) if rel else str(root)


def fs_path(path: str | Path) -> str:
    """Windows: lange Pfade (>260 Zeichen) über das \\\\?\\-Präfix ansprechbar machen."""
    p = str(path)
    if os.name == "nt" and len(p) > 240 and not p.startswith("\\\\?\\"):
        if p.startswith("\\\\"):
            return "\\\\?\\UNC\\" + p[2:]
        return "\\\\?\\" + os.path.abspath(p)
    return p


def _display_path(p: str) -> str:
    if p.startswith("\\\\?\\UNC\\"):
        return "\\\\" + p[8:]
    if p.startswith("\\\\?\\"):
        return p[4:]
    return p


def iter_files(root: str | Path, on_error: Callable[[str, OSError], None] | None = None) -> Iterator[str]:
    """Liefert alle Dateipfade unterhalb von ``root`` (ohne Symlink-Verfolgung, ohne Filter)."""

    def _onerror(exc: OSError) -> None:
        if on_error:
            on_error(str(getattr(exc, "filename", "") or root), exc)

    for dirpath, dirs, files in os.walk(fs_path(root), onerror=_onerror, followlinks=False):
        dirs[:] = [d for d in dirs if not is_system_dir(d)]
        for name in files:
            full = os.path.join(dirpath, name)
            yield _display_path(full)


def iter_files_in(root: str | Path, rel_folders: Iterable[str],
                  on_error: Callable[[str, OSError], None] | None = None) -> Iterator[str]:
    """Liefert die Dateien, die **direkt** in den genannten Ordnern liegen (ohne Unterordner, nur lesend).

    ``rel_folders`` sind Pfade relativ zu ``root`` mit ``/`` als Trenner; ``''`` ist der Startordner selbst. Wie bei
    ``iter_files`` zählen Verknüpfungen auf Ordner nicht als Dateien.
    """
    for rel in rel_folders:
        folder = join_rel(root, rel)
        try:
            with os.scandir(fs_path(folder)) as it:
                entries = sorted(it, key=lambda e: e.name)
        except OSError as exc:
            if on_error:
                on_error(folder, exc)
            continue
        for entry in entries:
            try:
                if entry.is_dir():
                    continue
            except OSError as exc:
                if on_error:
                    on_error(os.path.join(folder, entry.name), exc)
                continue
            yield _display_path(os.path.join(fs_path(folder), entry.name))
