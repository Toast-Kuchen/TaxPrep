"""Prüft, ob die benötigten Python-Module vorhanden sind (z. B. nach einem Update über eine ältere Laufzeit).

Aufruf ohne Oberfläche: ``python -m taxdocs.diagnostics`` (Rückgabewert 1, wenn Module fehlen). Die Startdatei nutzt das,
um fehlende Module vor dem Programmstart nachzuinstallieren.
"""

from __future__ import annotations

import importlib
import importlib.metadata
import importlib.util
import sys
from typing import Any

# (Importname, Paketname in requirements.txt, wofür)
REQUIRED: list[tuple[str, str, str]] = [
    ("streamlit", "streamlit", "Oberfläche"),
    ("pandas", "pandas", "Tabellen"),
    ("PIL", "pillow", "Bilder und Vorschau"),
    ("pymupdf", "pymupdf", "PDF lesen"),
    ("docx", "python-docx", "Word-Dateien lesen"),
    ("openpyxl", "openpyxl", "Excel-Dateien lesen"),
]


# Mindestversionen (Streamlit 1.49 kann Zellklick und Zeilenkästchen in einer Tabelle, die Dokumentenseite braucht beides)
MIN_VERSIONS: dict[str, tuple[int, ...]] = {"streamlit": (1, 49)}


def _too_old(package: str, version: str | None) -> bool:
    need = MIN_VERSIONS.get(package)
    if need is None or version is None:
        return False
    parts: list[int] = []
    for piece in version.split(".")[: len(need)]:
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    return tuple(parts) < need


def _version(package: str) -> str | None:
    try:
        return importlib.metadata.version(package)
    except importlib.metadata.PackageNotFoundError:
        return None


def check_modules(deep: bool = False) -> list[dict[str, Any]]:
    """``deep=False`` prüft nur das Vorhandensein (schnell); ``deep=True`` importiert wirklich (erkennt defekte Installationen)."""
    out = []
    for module, package, purpose in REQUIRED:
        ok, error = True, None
        try:
            if deep:
                importlib.import_module(module)
            elif importlib.util.find_spec(module) is None:
                ok, error = False, "nicht installiert"
        except Exception as exc:  # noqa: BLE001 - jede Importstörung zählt als „fehlt“
            ok, error = False, f"{type(exc).__name__}: {str(exc)[:120]}"
        version = _version(package) if ok else None
        if ok and _too_old(package, version):
            need = ".".join(map(str, MIN_VERSIONS[package]))
            ok, error = False, f"Version {version} ist zu alt (mindestens {need})"
        out.append({"module": module, "package": package, "purpose": purpose, "ok": ok, "error": error,
                    "version": version})
    return out


def missing(deep: bool = False) -> list[dict[str, Any]]:
    return [m for m in check_modules(deep) if not m["ok"]]


def main(argv: list[str] | None = None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    quiet = "--quiet" in args
    bad = missing(deep="--deep" in args)
    if not quiet:
        for m in check_modules("--deep" in args):
            mark = "ok " if m["ok"] else "FEHLT"
            print(f"{mark:6}{m['package']:14}{m['version'] or ''} {m['error'] or ''}".rstrip())
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
