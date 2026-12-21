"""Rekursive, rein lesende Dateierfassung."""

from __future__ import annotations

import os
from collections.abc import Callable, Iterator
from pathlib import Path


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

    for dirpath, _dirs, files in os.walk(fs_path(root), onerror=_onerror, followlinks=False):
        for name in files:
            full = os.path.join(dirpath, name)
            yield _display_path(full)
