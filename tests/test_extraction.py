"""Textextraktion: je Dateityp, ohne Tesseract (Fallback) und mit Tesseract (OCR)."""

import pytest

from taxdocs.extraction import ocr
from taxdocs.extraction.parsers import ExtractOptions, extract_file
from tests.helpers import (
    INVOICE_LINES,
    docx_bytes,
    scanned_pdf,
    text_image_png,
    text_pdf,
    xlsx_bytes,
)

needs_tesseract = pytest.mark.skipif(not ocr.find_tesseract(), reason="Tesseract nicht installiert")


@pytest.fixture
def opts(tmp_path):
    return ExtractOptions(languages="deu+eng", dpi=200, max_pages=10, tmp_dir=tmp_path / "tmp")


def _write(tmp_path, name, data):
    p = tmp_path / name
    p.write_bytes(data) if isinstance(data, bytes) else p.write_text(data, encoding="utf-8")
    return p


def test_pdf_with_text_layer_needs_no_ocr(tmp_path, opts, monkeypatch):
    monkeypatch.setattr(ocr, "find_tesseract", lambda: None)  # darf nicht gebraucht werden
    p = _write(tmp_path, "a.pdf", text_pdf([INVOICE_LINES, ["Seite zwei mit genug Text für die Erkennung"]]))
    r = extract_file(p, opts)
    assert r.status == "done" and r.source == "pdf_text" and r.page_count == 2
    assert "RE-2024-0042" in r.text and "Seite zwei" in r.text


def test_scanned_pdf_without_tesseract_is_reported(tmp_path, opts, monkeypatch):
    monkeypatch.setattr(ocr, "find_tesseract", lambda: None)
    r = extract_file(_write(tmp_path, "scan.pdf", scanned_pdf(INVOICE_LINES)), opts)
    assert r.status == "ocr_unavailable" and r.text == "" and any("Tesseract" in n for n in r.notes)


@needs_tesseract
def test_scanned_pdf_is_read_by_ocr_and_tmp_is_clean(tmp_path, opts):
    r = extract_file(_write(tmp_path, "scan.pdf", scanned_pdf(INVOICE_LINES)), opts)
    assert r.status == "done" and r.source == "ocr"
    assert "Rechnungsdatum" in r.text and "05.03.2024" in r.text
    assert not list(opts.tmp_dir.glob("ocr_*"))


@needs_tesseract
def test_image_ocr(tmp_path, opts):
    r = extract_file(_write(tmp_path, "foto.png", text_image_png(INVOICE_LINES)), opts)
    assert r.status == "done" and r.source == "image_ocr" and "Gesamtbetrag" in r.text


def test_image_without_tesseract(tmp_path, opts, monkeypatch):
    monkeypatch.setattr(ocr, "find_tesseract", lambda: None)
    r = extract_file(_write(tmp_path, "foto.png", text_image_png(["Hallo"])), opts)
    assert r.status == "ocr_unavailable"


def test_docx_reads_paragraphs_and_tables(tmp_path, opts):
    data = docx_bytes(["Mietvertrag Beispiel", "Kaltmiete siehe Tabelle"], [["Miete", "500,00"], ["Nebenkosten", "80,00"]])
    r = extract_file(_write(tmp_path, "v.docx", data), opts)
    assert r.status == "done" and r.source == "docx"
    assert "Mietvertrag Beispiel" in r.text and "Nebenkosten\t80,00" in r.text


def test_xlsx_reads_sheet(tmp_path, opts):
    r = extract_file(_write(tmp_path, "t.xlsx", xlsx_bytes([["Posten", "Betrag"], ["Reparatur", 120.5]])), opts)
    assert r.status == "done" and r.source == "xlsx" and "Reparatur\t120.5" in r.text and "[Blatt] Tabelle1" in r.text


def test_text_and_html_with_legacy_encoding(tmp_path, opts):
    r = extract_file(_write(tmp_path, "n.txt", "Größe 5 m²".encode("cp1252")), opts)
    assert r.status == "done" and "Größe" in r.text
    h = extract_file(_write(tmp_path, "m.html", "<html><style>x{}</style><p>Betrag</p><p>12,00</p></html>"), opts)
    assert h.source == "html" and "Betrag" in h.text and "x{}" not in h.text


def test_file_without_extension_is_sniffed(tmp_path, opts):
    r = extract_file(_write(tmp_path, "ohne_endung", text_pdf([INVOICE_LINES])), opts)
    assert r.status == "done" and r.source == "pdf_text"
    d = extract_file(_write(tmp_path, "auch_ohne", docx_bytes(["Nur ein Absatz mit Text"])), opts)
    assert d.source == "docx"


def test_unsupported_empty_and_broken_files(tmp_path, opts):
    assert extract_file(_write(tmp_path, "x.bin", b"\x00\x01\x02"), opts).status == "unsupported"
    assert extract_file(_write(tmp_path, "leer.txt", "   \n"), opts).status == "empty"
    broken = extract_file(_write(tmp_path, "kaputt.pdf", b"%PDF-1.4 kein echtes pdf"), opts)
    assert broken.status in ("failed", "empty") and broken.text == ""
    assert extract_file(_write(tmp_path, "kaputt.docx", b"PK\x03\x04kaputt"), opts).status == "failed"


def test_encrypted_pdf_is_reported(tmp_path, opts):
    import pymupdf as fitz

    doc = fitz.open()
    doc.new_page().insert_text((60, 72), "geheim")
    data = doc.tobytes(encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="o", user_pw="u")
    r = extract_file(_write(tmp_path, "geschuetzt.pdf", data), opts)
    assert r.status == "failed" and "passwort" in r.error.lower()


def test_language_choice():
    assert ocr.pick_language("deu+eng", {"eng", "osd"}) == "eng"
    assert ocr.pick_language("deu+eng", {"deu", "eng"}) == "deu+eng"
    assert ocr.pick_language("deu", {"fra"}) == "fra"
