"""Vorschau (rein lesend): PDF-Seiten und Bilder als PNG, Office-/Textdokumente als erkannter Text."""

from __future__ import annotations

import io
import os
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from .extraction.parsers import IMAGE_EXT, sniff_type
from .extraction.pipeline import resolve_file

_PATH_CACHE: dict[tuple[int, str], Path] = {}
MAX_SIDE = 1600


@dataclass
class Preview:
    kind: str                 # pdf | image | text | none
    pages: int = 0
    image: bytes | None = None
    text: str | None = None
    message: str | None = None


def _file_for(conn: sqlite3.Connection, document_id: int, sha256: str) -> tuple[Path | None, str | None]:
    key = (document_id, sha256)
    cached = _PATH_CACHE.get(key)
    if cached and os.path.isfile(cached):
        return cached, None
    path, problem = resolve_file(conn, document_id, sha256)
    if path:
        _PATH_CACHE[key] = path
    return path, problem


def _kind(path: Path, file_type: str) -> str:
    ext = file_type.lower()
    if ext == "pdf":
        return "pdf"
    if ext in IMAGE_EXT:
        return "image"
    sniffed = sniff_type(path)
    if sniffed == "pdf":
        return "pdf"
    if sniffed in IMAGE_EXT:
        return "image"
    return "text"


def build_preview(conn: sqlite3.Connection, document_id: int, page: int = 1, max_text: int = 6000) -> Preview:
    doc = conn.execute("SELECT sha256, file_type, extracted_text FROM documents WHERE id=?", (document_id,)).fetchone()
    if doc is None:
        return Preview("none", message="Dokument nicht gefunden")
    path, problem = _file_for(conn, document_id, doc["sha256"])
    if path is None:
        text = (doc["extracted_text"] or "")[:max_text] or None
        return Preview("text" if text else "none", text=text, message=f"{problem}. Gezeigt wird der gespeicherte Text.")
    kind = _kind(path, doc["file_type"])
    try:
        if kind == "pdf":
            import pymupdf

            with pymupdf.open(str(path)) as pdf:
                if pdf.needs_pass:
                    return Preview("none", message="PDF ist passwortgeschützt")
                n = pdf.page_count
                idx = min(max(page, 1), n) - 1
                zoom = min(2.0, MAX_SIDE / max(pdf[idx].rect.width, pdf[idx].rect.height))
                png = pdf[idx].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False).tobytes("png")
            return Preview("pdf", pages=n, image=png)
        if kind == "image":
            from PIL import Image, ImageOps

            with Image.open(str(path)) as img:
                img = ImageOps.exif_transpose(img).convert("RGB")
                img.thumbnail((MAX_SIDE, MAX_SIDE))
                buf = io.BytesIO()
                img.save(buf, format="PNG")
            return Preview("image", pages=1, image=buf.getvalue())
    except Exception as exc:  # noqa: BLE001 - Vorschau darf die Oberfläche nie zum Absturz bringen
        return Preview("none", message=f"Vorschau nicht möglich ({type(exc).__name__})")
    text = (doc["extracted_text"] or "")[:max_text]
    return Preview("text", text=text or None, message=None if text else "Kein Text erkannt")
