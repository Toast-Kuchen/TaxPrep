"""Textgewinnung je Dateityp. Erweiterbar über ``register``; Dateien werden nur gelesen."""

from __future__ import annotations

import io
import os
import zipfile
from collections.abc import Callable
from dataclasses import dataclass, field
from html.parser import HTMLParser
from pathlib import Path

from . import ocr

MAX_TEXT_CHARS = 2_000_000
MIN_PAGE_CHARS = 25          # darunter gilt eine PDF-Seite als „ohne Text“ und wird per OCR gelesen
MAX_SHEET_ROWS = 5000

IMAGE_EXT = {"png", "jpg", "jpeg", "tif", "tiff", "bmp", "gif", "webp"}


@dataclass
class ExtractOptions:
    languages: str = "deu+eng"
    dpi: int = 300
    max_pages: int = 60
    tmp_dir: Path = field(default_factory=lambda: Path("."))


@dataclass
class ExtractResult:
    status: str = "done"              # done | empty | unsupported | failed | ocr_unavailable | skipped
    text: str = ""
    source: str | None = None          # pdf_text | ocr | pdf_text+ocr | docx | xlsx | text | html | image_ocr
    page_count: int | None = None
    error: str | None = None
    notes: list[str] = field(default_factory=list)


Parser = Callable[[Path, ExtractOptions], ExtractResult]
_REGISTRY: dict[str, Parser] = {}


def register(*extensions: str) -> Callable[[Parser], Parser]:
    def deco(fn: Parser) -> Parser:
        for ext in extensions:
            _REGISTRY[ext.lower().lstrip(".")] = fn
        return fn

    return deco


def sniff_type(path: Path) -> str | None:
    """Erkennt den Typ an den ersten Bytes (für Dateien ohne oder mit falscher Endung)."""
    with open(path, "rb") as fh:
        head = fh.read(8)
    if head.startswith(b"%PDF"):
        return "pdf"
    if head.startswith(b"\x89PNG"):
        return "png"
    if head.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if head[:4] in (b"II*\x00", b"MM\x00*"):
        return "tif"
    if head.startswith(b"PK"):
        try:
            with zipfile.ZipFile(path) as z:
                names = z.namelist()
        except zipfile.BadZipFile:
            return None
        if any(n.startswith("word/") for n in names):
            return "docx"
        if any(n.startswith("xl/") for n in names):
            return "xlsx"
    return None


def _clip(text: str, res: ExtractResult) -> str:
    if len(text) > MAX_TEXT_CHARS:
        res.notes.append(f"Text auf {MAX_TEXT_CHARS} Zeichen gekürzt")
        return text[:MAX_TEXT_CHARS]
    return text


def _meaningful(text: str) -> int:
    return sum(1 for ch in text if ch.isalnum())


# ------------------------------------------------------------------ PDF


@register("pdf")
def extract_pdf(path: Path, opts: ExtractOptions) -> ExtractResult:
    import pymupdf as fitz  # PyMuPDF

    res = ExtractResult()
    try:
        doc = fitz.open(str(path))
    except Exception as exc:  # noqa: BLE001
        return ExtractResult(status="failed", error=f"PDF nicht lesbar: {type(exc).__name__}")
    with doc:
        if doc.needs_pass:
            return ExtractResult(status="failed", error="PDF ist passwortgeschützt")
        res.page_count = doc.page_count
        parts: list[str] = []
        ocr_pages = 0
        text_pages = 0
        missing_ocr = 0
        limit = min(doc.page_count, max(1, opts.max_pages))
        if doc.page_count > limit:
            res.notes.append(f"nur die ersten {limit} von {doc.page_count} Seiten gelesen")
        for i in range(limit):
            page = doc[i]
            try:
                txt = page.get_text("text") or ""
            except Exception as exc:  # noqa: BLE001
                txt = ""
                res.notes.append(f"Seite {i + 1}: Text nicht lesbar ({type(exc).__name__})")
            if _meaningful(txt) >= MIN_PAGE_CHARS:
                parts.append(txt)
                text_pages += 1
                continue
            # Seite ohne brauchbaren Text: als Bild rendern und per OCR lesen
            if not ocr.find_tesseract():
                missing_ocr += 1
                if txt.strip():
                    parts.append(txt)
                continue
            try:
                zoom = max(1.0, opts.dpi / 72.0)
                pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), alpha=False)
                lang = ocr.pick_language(opts.languages, ocr.available_languages(ocr.find_tesseract()))
                parts.append((txt + "\n" if txt.strip() else "") + ocr.ocr_png(pix.tobytes("png"), lang, opts.tmp_dir))
                ocr_pages += 1
            except (ocr.OcrError, ocr.OcrUnavailableError) as exc:
                res.notes.append(f"Seite {i + 1}: {exc}")
                if txt.strip():
                    parts.append(txt)
        if ocr_pages and text_pages:
            res.source = "pdf_text+ocr"
        elif ocr_pages:
            res.source = "ocr"
        else:
            res.source = "pdf_text"
        res.text = _clip("\n\f".join(parts).strip(), res)
        if missing_ocr:
            res.notes.append(f"{missing_ocr} Seite(n) ohne Text; Tesseract nicht gefunden")
        if not _meaningful(res.text):
            res.status = "ocr_unavailable" if missing_ocr else "empty"
    return res


# ------------------------------------------------------------------ Bilder


def _prepare_image(img, min_width: int = 1200):  # noqa: ANN001
    from PIL import ImageOps

    img = ImageOps.exif_transpose(img)
    img = img.convert("L")
    if img.width < min_width:
        factor = min(3.0, min_width / max(1, img.width))
        img = img.resize((int(img.width * factor), int(img.height * factor)))
    return img


@register(*IMAGE_EXT)
def extract_image(path: Path, opts: ExtractOptions) -> ExtractResult:
    from PIL import Image, UnidentifiedImageError

    if not ocr.find_tesseract():
        return ExtractResult(status="ocr_unavailable", source="image_ocr",
                             error="Tesseract wurde nicht gefunden (Bild kann nicht gelesen werden)")
    res = ExtractResult(source="image_ocr")
    try:
        img = Image.open(str(path))
        frames = getattr(img, "n_frames", 1)
        res.page_count = frames
        lang = ocr.pick_language(opts.languages, ocr.available_languages(ocr.find_tesseract()))
        parts: list[str] = []
        for idx in range(min(frames, max(1, opts.max_pages))):
            img.seek(idx)
            buf = io.BytesIO()
            _prepare_image(img.copy()).save(buf, format="PNG")
            parts.append(ocr.ocr_png(buf.getvalue(), lang, opts.tmp_dir))
        res.text = _clip("\n\f".join(parts).strip(), res)
    except UnidentifiedImageError:
        return ExtractResult(status="failed", error="Bilddatei nicht lesbar")
    except Image.DecompressionBombError:
        return ExtractResult(status="failed", error="Bild zu groß")
    except (ocr.OcrError, ocr.OcrUnavailableError) as exc:
        return ExtractResult(status="failed", source="image_ocr", error=str(exc))
    if not _meaningful(res.text):
        res.status = "empty"
    return res


# ------------------------------------------------------------------ Office


@register("docx")
def extract_docx(path: Path, opts: ExtractOptions) -> ExtractResult:
    import docx
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    try:
        document = docx.Document(str(path))
    except Exception as exc:  # noqa: BLE001
        return ExtractResult(status="failed", error=f"DOCX nicht lesbar: {type(exc).__name__}")
    lines: list[str] = []
    for block in document.iter_inner_content():
        if isinstance(block, Paragraph):
            lines.append(block.text)
        elif isinstance(block, Table):
            for row in block.rows:
                seen: list[str] = []
                for cell in row.cells:
                    t = cell.text.strip()
                    if t and (not seen or seen[-1] != t):   # verbundene Zellen nicht doppeln
                        seen.append(t)
                lines.append("\t".join(seen))
    for section in document.sections:
        for part in (section.header, section.footer):
            lines.extend(p.text for p in part.paragraphs if p.text.strip())
    res = ExtractResult(source="docx", text="")
    res.text = _clip("\n".join(lines).strip(), res)
    if not _meaningful(res.text):
        res.status = "empty"
    return res


@register("xlsx", "xlsm")
def extract_xlsx(path: Path, opts: ExtractOptions) -> ExtractResult:
    import openpyxl

    try:
        wb = openpyxl.load_workbook(str(path), read_only=True, data_only=True)
    except Exception as exc:  # noqa: BLE001
        return ExtractResult(status="failed", error=f"XLSX nicht lesbar: {type(exc).__name__}")
    res = ExtractResult(source="xlsx", page_count=len(wb.sheetnames))
    lines: list[str] = []
    try:
        for ws in wb.worksheets:
            lines.append(f"[Blatt] {ws.title}")
            for n, row in enumerate(ws.iter_rows(values_only=True), start=1):
                if n > MAX_SHEET_ROWS:
                    res.notes.append(f"Blatt „{ws.title}“ nach {MAX_SHEET_ROWS} Zeilen gekürzt")
                    break
                cells = ["" if v is None else str(v) for v in row]
                if any(c.strip() for c in cells):
                    lines.append("\t".join(cells).rstrip())
    finally:
        wb.close()
    res.text = _clip("\n".join(lines).strip(), res)
    if not _meaningful(res.text.replace("[Blatt]", "")):
        res.status = "empty"
    return res


# ------------------------------------------------------------------ Text


class _Html(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in ("script", "style"):
            self._skip += 1
        elif tag in ("br", "p", "div", "tr", "li", "h1", "h2", "h3", "table"):
            self.parts.append("\n")
        elif tag in ("td", "th"):
            self.parts.append("\t")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style") and self._skip:
            self._skip -= 1

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def decode_text(raw: bytes) -> str:
    if raw.startswith(b"\xef\xbb\xbf"):
        return raw[3:].decode("utf-8", "replace")
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16", "replace")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", "replace")


@register("txt", "csv", "tsv", "md", "log", "json", "xml", "htm", "html", "ini")
def extract_text(path: Path, opts: ExtractOptions) -> ExtractResult:
    raw = path.read_bytes()
    if b"\x00" in raw[:4096] and not raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return ExtractResult(status="unsupported", error="Binärdatei, kein Text")
    text = decode_text(raw)
    res = ExtractResult(source="text")
    if path.suffix.lower() in (".htm", ".html"):
        p = _Html()
        p.feed(text)
        text = "".join(p.parts)
        res.source = "html"
    res.text = _clip(text.strip(), res)
    if not _meaningful(res.text):
        res.status = "empty"
    return res


# ------------------------------------------------------------------ Einstieg


def extract_file(path: Path, opts: ExtractOptions, hint_name: str | None = None) -> ExtractResult:
    """Wählt den Parser nach Endung (``hint_name`` oder Dateiname), sonst nach Dateiinhalt."""
    ext = os.path.splitext(hint_name or path.name)[1].lower().lstrip(".")
    parser = _REGISTRY.get(ext)
    if parser is None:
        sniffed = sniff_type(path)
        parser = _REGISTRY.get(sniffed) if sniffed else None
    if parser is None:
        return ExtractResult(status="unsupported", error=f"Dateityp „{ext or 'ohne Endung'}“ wird nicht gelesen")
    try:
        return parser(path, opts)
    except MemoryError:
        return ExtractResult(status="failed", error="Nicht genug Arbeitsspeicher für diese Datei")
    except Exception as exc:  # noqa: BLE001 - ein defektes Dokument darf den Lauf nicht beenden
        return ExtractResult(status="failed", error=f"{type(exc).__name__}: {str(exc)[:200]}")


def supported_extensions() -> list[str]:
    return sorted(_REGISTRY)
