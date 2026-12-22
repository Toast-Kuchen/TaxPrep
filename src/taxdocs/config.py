"""Pfade und Laufzeitkonfiguration. Alle Daten bleiben lokal."""

from __future__ import annotations

import os
from pathlib import Path


def data_dir() -> Path:
    """Datenverzeichnis. Portable Version: ``data/`` neben der Anwendung (TAXDOCS_DATA_DIR)."""
    env = os.environ.get("TAXDOCS_DATA_DIR")
    if env:
        base = Path(env)
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home())) / "LocalTaxDocumentManager"
    else:
        base = Path.home() / ".local-tax-document-manager"
    base.mkdir(parents=True, exist_ok=True)
    return base


def db_path() -> Path:
    return data_dir() / "taxdocs.db"


def attachments_dir() -> Path:
    d = data_dir() / "attachments"
    d.mkdir(parents=True, exist_ok=True)
    return d


def logs_dir() -> Path:
    d = data_dir() / "logs"
    d.mkdir(parents=True, exist_ok=True)
    return d


def tmp_dir() -> Path:
    """Kontrolliertes Temporärverzeichnis (OCR-Zwischenbilder); wird nach Gebrauch geleert."""
    d = data_dir() / "tmp"
    d.mkdir(parents=True, exist_ok=True)
    return d
