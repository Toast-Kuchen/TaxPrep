"""Rauchtest für das fertige Windows-Paket (läuft in der CI mit der mitgelieferten Python-Laufzeit).

Prüft: Abhängigkeiten importierbar, Tesseract mit Sprache „deu“ auffindbar, PDF-Text, OCR und Datenbank-Migration
funktionieren – mit ausschließlich erfundenem Testinhalt.
"""

from __future__ import annotations

import io
import os
import sys
import tempfile
from pathlib import Path

with tempfile.TemporaryDirectory() as tmp:
    os.environ["TAXDOCS_DATA_DIR"] = tmp

    import pymupdf
    from PIL import Image, ImageDraw, ImageFont

    from taxdocs import config, db
    from taxdocs.extraction import ocr
    from taxdocs.extraction.metadata import detect_metadata
    from taxdocs.extraction.parsers import ExtractOptions, extract_file

    st = ocr.status()
    print("Tesseract:", st)
    assert st["exe"], "Tesseract nicht gefunden"
    assert "deu" in st["languages"], "Sprache deu fehlt"

    opts = ExtractOptions(tmp_dir=config.tmp_dir())

    pdf = Path(tmp) / "t.pdf"
    doc = pymupdf.open()
    doc.new_page().insert_text((60, 72), "Rechnungsnummer: RE-2024-0042 Gesamtbetrag: 12,50 EUR", fontsize=11)
    doc.save(str(pdf))
    r = extract_file(pdf, opts)
    assert r.status == "done" and "RE-2024-0042" in r.text, r

    img = Image.new("RGB", (1700, 200), "white")
    ImageDraw.Draw(img).text((60, 60), "Rechnungsdatum: 05.03.2024", fill="black", font=ImageFont.load_default(size=48))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    png = Path(tmp) / "scan.png"
    png.write_bytes(buf.getvalue())
    r = extract_file(png, opts)
    assert r.status == "done" and "05.03.2024" in r.text, r
    assert detect_metadata(r.text).invoice_date == "2024-03-05"

    conn = db.open_database(config.db_path())
    assert conn.execute("SELECT COUNT(*) FROM tax_categories").fetchone()[0] == 19
    from taxdocs import diagnostics
    from taxdocs.classification import engine, rules

    assert diagnostics.missing(deep=True) == [], diagnostics.missing(deep=True)

    rules.sync_default_rules(conn)            # prüft, dass default_rules.json im Paket enthalten ist
    assert conn.execute("SELECT COUNT(*) FROM classification_rules").fetchone()[0] >= 80
    conn.execute("INSERT INTO documents(sha256, file_name, file_type, size_bytes, extracted_text, extraction_status) "
                 "VALUES ('x', 'a.pdf', 'pdf', 1, 'Zuwendungsbestätigung Spendenbescheinigung', 'done')")
    conn.commit()
    assert engine.run_classification(conn, mode="all").relevant == 1
    conn.close()
    print("Rauchtest bestanden")
    sys.exit(0)
