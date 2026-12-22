"""Verarbeitungs-Pipeline: Extraktion über NAS und E-Mail-Anhänge, Originale bleiben unverändert."""

import hashlib
import os

import pytest

from taxdocs import ingest, overrides
from taxdocs.extraction import ocr
from taxdocs.extraction.pipeline import EXTRACTOR_VERSION, pending_ids, run_extraction
from tests.helpers import (
    INVOICE_LINES,
    build_message,
    docx_bytes,
    mbox_bytes,
    scanned_pdf,
    text_pdf,
)


@pytest.fixture(autouse=True)
def _data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("TAXDOCS_DATA_DIR", str(tmp_path / "data"))


def _snapshot(root):
    out = {}
    for dirpath, _d, files in os.walk(root):
        for f in files:
            p = os.path.join(dirpath, f)
            st = os.stat(p)
            out[p] = (hashlib.sha256(open(p, "rb").read()).hexdigest(), st.st_mtime_ns, st.st_size)
    return out


def _nas(tmp_path):
    root = tmp_path / "nas" / "2023" / "Rechnungen"
    root.mkdir(parents=True)
    (root / "23-12-01 Muster Hausverwaltung GmbH – Hausgeldabrechnung.pdf").write_bytes(text_pdf([INVOICE_LINES]))
    (root / "scan_ohne_text.pdf").write_bytes(scanned_pdf(INVOICE_LINES))
    (root / "vertrag.docx").write_bytes(docx_bytes(["Mietvertrag über die Wohnung Beispielweg 1"]))
    (root / "daten.bin").write_bytes(b"\x00\x01binary")
    return tmp_path / "nas"


def test_extraction_nas_end_to_end_and_originals_untouched(conn, tmp_path):
    nas = _nas(tmp_path)
    ingest.scan_nas(conn, nas)
    before = _snapshot(nas)
    s = run_extraction(conn)
    assert s.total == 4 and s.done == 4 and s.status == "finished"
    assert _snapshot(nas) == before                       # Originale: Inhalt, Zeitstempel, Größe unverändert

    d = {r["file_name"]: r for r in conn.execute("SELECT * FROM documents")}
    pdf = d["23-12-01 Muster Hausverwaltung GmbH – Hausgeldabrechnung.pdf"]
    assert pdf["extraction_status"] == "done" and pdf["text_source"] == "pdf_text"
    assert pdf["document_date"] == "2023-12-01"            # Dateiname hat Vorrang vor dem Text (05.03.2024)
    assert pdf["invoice_date"] == "2024-03-05" and pdf["amount"] == 1234.56 and pdf["currency"] == "EUR"
    assert pdf["service_period_start"] == "2023-01-01" and pdf["extractor_version"] == EXTRACTOR_VERSION
    assert d["vertrag.docx"]["document_kind"] == "vertrag"
    assert d["daten.bin"]["extraction_status"] == "unsupported"
    scan = d["scan_ohne_text.pdf"]
    if ocr.find_tesseract():
        assert scan["extraction_status"] == "done" and scan["text_source"] == "ocr"
        assert scan["invoice_number"] == "RE-2024-0042"
    else:
        assert scan["extraction_status"] == "ocr_unavailable"
    assert pending_ids(conn) == []


def test_email_attachments_use_context_and_stored_copy(conn, tmp_path):
    mbox = tmp_path / "m.mbox"
    mbox.write_bytes(mbox_bytes([build_message("Hausgeld 2023", [("anhang.pdf", text_pdf([["Hausgeldabrechnung 2023"]]),
                                                                  "application", "pdf")])]))
    ingest.import_mbox(conn, mbox, tmp_path / "att")
    raw_before = mbox.read_bytes()
    run_extraction(conn)
    assert mbox.read_bytes() == raw_before
    r = conn.execute("SELECT * FROM documents").fetchone()
    assert r["extraction_status"] == "done"
    assert r["document_date"] == "2024-03-05"              # E-Mail-Datum, da Dateiname und Text kein Datum nennen
    assert r["issuer"] == "Hausverwaltung"                 # Anzeigename des Absenders


def test_changed_or_missing_original_is_reported_not_guessed(conn, tmp_path):
    nas = _nas(tmp_path)
    ingest.scan_nas(conn, nas)
    target = next(nas.rglob("vertrag.docx"))
    target.write_bytes(docx_bytes(["anderer Inhalt"]))        # nach der Erfassung verändert
    gone = next(nas.rglob("daten.bin"))
    gone.unlink()
    s = run_extraction(conn)
    assert s.failed >= 2
    rows = {r["file_name"]: r for r in conn.execute("SELECT * FROM documents")}
    assert "Hash" in rows["vertrag.docx"]["extraction_error"] and rows["vertrag.docx"]["extracted_text"] is None
    assert "nicht erreichbar" in rows["daten.bin"]["extraction_error"]
    assert conn.execute("SELECT COUNT(*) FROM processing_errors").fetchone()[0] >= 2


def test_manual_overrides_survive_reextraction(conn, tmp_path):
    ingest.scan_nas(conn, _nas(tmp_path))
    run_extraction(conn)
    doc = conn.execute("SELECT id FROM documents WHERE file_name LIKE '23-12-01%'").fetchone()["id"]
    overrides.set_override(conn, doc, "payment_date", "15.04.2024")
    overrides.set_override(conn, doc, "amount", "99,50")
    overrides.set_override(conn, doc, "issuer", "")                 # bewusst leer
    run_extraction(conn, mode="all")
    r = conn.execute("SELECT * FROM documents WHERE id=?", (doc,)).fetchone()
    assert (r["payment_date"], r["amount"], r["issuer"]) == ("2024-04-15", 99.5, None)
    assert '"payment_date": "manuell"' in r["metadata_json"]
    overrides.clear_override(conn, doc, "issuer")
    run_extraction(conn, mode="all")
    assert conn.execute("SELECT issuer FROM documents WHERE id=?", (doc,)).fetchone()[0] == "Muster Hausverwaltung GmbH"
    with pytest.raises(overrides.InvalidValue):
        overrides.set_override(conn, doc, "payment_date", "morgen")


def test_cancel_marks_run_and_keeps_processed_documents(conn, tmp_path):
    ingest.scan_nas(conn, _nas(tmp_path))
    calls = {"n": 0}

    def cancel():
        calls["n"] += 1
        return calls["n"] > 2

    s = run_extraction(conn, cancel=cancel)
    assert s.status == "cancelled" and s.done == 2
    assert conn.execute("SELECT status FROM processing_runs").fetchone()[0] == "cancelled"
    assert len(pending_ids(conn)) == 2
    run_extraction(conn)                                      # Fortsetzung: nur die übrigen
    assert pending_ids(conn) == []


def test_retry_mode_picks_up_documents_without_ocr(conn, tmp_path, monkeypatch):
    ingest.scan_nas(conn, _nas(tmp_path))
    monkeypatch.setattr(ocr, "find_tesseract", lambda: None)
    run_extraction(conn)
    assert conn.execute("SELECT COUNT(*) FROM documents WHERE extraction_status='ocr_unavailable'").fetchone()[0] == 1
    monkeypatch.undo()
    if ocr.find_tesseract():
        s = run_extraction(conn, mode="retry")
        assert conn.execute("SELECT extraction_status FROM documents WHERE file_name='scan_ohne_text.pdf'").fetchone()[0] == "done"
        assert s.total >= 1
