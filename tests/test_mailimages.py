"""Logos und Mailbilder: Erkennung, Texterkennung überspringen, vorläufige Einstufung (nur erfundene Daten)."""

import hashlib
import io
import random
from email.message import EmailMessage
from pathlib import Path

import pytest
from PIL import Image

from taxdocs import config, db, ingest, mailimages
from taxdocs import repository as repo
from taxdocs import settings as cfg
from taxdocs.classification import engine
from taxdocs.classification import manual as man
from taxdocs.extraction import pipeline
from tests.helpers import PDF_BYTES, PNG_BYTES, mbox_bytes

KB = 1024


def _mail(subject, filename, data, inline=False, mid=None):
    m = EmailMessage()
    m["From"] = "Absender <a@example.org>"
    m["To"] = "ich@example.org"
    m["Subject"] = subject
    m["Date"] = "Tue, 05 Mar 2024 10:00:00 +0100"
    m["Message-ID"] = f"<{mid or filename + subject}@example>".replace(" ", "")
    m.set_content("Text")
    maintype, subtype = ("image", "png") if filename.endswith(".png") else ("application", "pdf")
    if inline:
        m.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename, disposition="inline",
                         cid="<c1@example>")
    else:
        m.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    return m


def _png(side: int, seed: int) -> bytes:
    """Echtes PNG aus Zufallspixeln (lässt sich kaum komprimieren): side*side*3 Bytes, je Startwert verschieden."""
    rnd = random.Random(seed)
    img = Image.frombytes("RGB", (side, side), rnd.randbytes(side * side * 3))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def world(tmp_path, monkeypatch):
    """Eine NAS-Ordner und eine MBOX mit erfundenen Bildern in allen Größen und Rollen."""
    monkeypatch.setenv("TAXDOCS_DATA_DIR", str(tmp_path / "data"))
    nas = tmp_path / "nas"
    nas.mkdir()
    shared = _png(8, 1)
    (nas / "auch_im_nas.png").write_bytes(shared)                       # gleiches Bild kommt auch per Mail
    mbox = tmp_path / "m.mbox"
    mbox.write_bytes(mbox_bytes([
        _mail("Grundsteuerbescheid 2024", "image001.png", PNG_BYTES + b"logo", inline=True),    # Logo in einer Steuermail
        _mail("Hallo", "foto.png", PNG_BYTES + b"foto" + b"x" * 20 * KB),                       # klein, angehängt
        _mail("Hallo", "eingebettet.png", PNG_BYTES + b"emb" + b"x" * 200 * KB, inline=True),  # eingebettet, mittel
        _mail("Hallo", "eingebettet_gross.png", _png(400, 2), inline=True),
        _mail("Hallo", "gross.png", _png(190, 3)),                                              # angehängt, über 50 KB
        _mail("Hallo", "grundsteuerbescheid.png", PNG_BYTES + b"gsb"),                          # eigener Hinweis im Namen
        _mail("Hallo", "auch_im_nas.png", shared),
        _mail("Rechnung", "rechnung.pdf", PDF_BYTES)]))
    conn = db.open_database(config.db_path())
    ingest.scan_nas(conn, nas)
    ingest.import_mbox(conn, mbox, tmp_path / "att")
    yield conn, nas, mbox
    conn.close()


def _ids(conn):
    return {r["file_name"]: r["id"] for r in conn.execute("SELECT id, file_name FROM documents")}


def _states(conn):
    return {r["file_name"]: (r["extraction_status"], r["classification_status"])
            for r in conn.execute("SELECT file_name, extraction_status, classification_status FROM documents")}


def test_recognition_rules(world):
    conn, _, _ = world
    ids, pol = _ids(conn), mailimages.Policy.from_db(conn)
    assert (pol.skip_ocr, pol.auto, pol.small_kb, pol.inline_kb) == (True, True, 50, 300)
    got = {n: mailimages.is_mail_image(conn, i, pol) for n, i in ids.items()}
    assert got == {
        "image001.png": True,            # klein und eingebettet
        "foto.png": True,                # klein
        "eingebettet.png": True,         # eingebettet bis 300 KB
        "eingebettet_gross.png": False,  # eingebettet, aber über der Grenze: könnte ein echter Scan sein
        "gross.png": False,              # angehängt und größer als 50 KB
        "grundsteuerbescheid.png": True,
        "auch_im_nas.png": False,        # liegt auch auf dem NAS
        "rechnung.pdf": False,           # kein Bild
    }
    assert mailimages.is_mail_image(conn, 99999, pol) is False
    small = mailimages.Policy(small_kb=500, inline_kb=500)
    assert mailimages.is_mail_image(conn, ids["gross.png"], small) is True


def test_extraction_skips_mail_images_without_opening_them(world, monkeypatch):
    conn, _, _ = world
    opened: list[str] = []
    real = pipeline.extract_file
    monkeypatch.setattr(pipeline, "extract_file", lambda path, opts, hint_name=None: (
        opened.append(hint_name), real(path, opts, hint_name=hint_name))[1])
    summary = pipeline.run_extraction(conn)
    assert summary.skipped == 4 and summary.failed == 0
    assert sorted(opened) == ["auch_im_nas.png", "eingebettet_gross.png", "gross.png", "rechnung.pdf"]
    ex = {n: s[0] for n, s in _states(conn).items()}
    assert {n: ex[n] for n in ("image001.png", "foto.png", "eingebettet.png", "grundsteuerbescheid.png")} == {
        "image001.png": "skipped", "foto.png": "skipped", "eingebettet.png": "skipped",
        "grundsteuerbescheid.png": "skipped"}
    assert ex["rechnung.pdf"] != "skipped"
    assert repo.EXTRACTION_LABELS["skipped"] in repo.EXTRACTION_LABELS.values()
    row = conn.execute("SELECT extracted_text, text_source FROM documents WHERE file_name='image001.png'").fetchone()
    assert (row["extracted_text"], row["text_source"]) == (None, None)
    # Übersprungene Bilder erzeugen nie einen Fehlereintrag (auch dort nicht, wo Tesseract fehlt und die anderen
    # Bilder als „OCR fehlte“ im Fehlerprotokoll landen)
    assert conn.execute("SELECT COUNT(*) FROM processing_errors e JOIN documents d ON d.id=e.document_id "
                        "WHERE d.extraction_status='skipped'").fetchone()[0] == 0


def test_switching_skip_off_reads_the_images_again_on_retry(world):
    conn, _, _ = world
    pipeline.run_extraction(conn)
    assert _ids(conn)["image001.png"] not in pipeline.pending_ids(conn, "retry")        # Überspringen ist an
    cfg.set_value(conn, "mailimg.skip_ocr", "0")
    retry = pipeline.pending_ids(conn, "retry")
    assert _ids(conn)["image001.png"] in retry and _ids(conn)["foto.png"] in retry
    pipeline.run_extraction(conn, "retry")
    assert conn.execute("SELECT extraction_status FROM documents WHERE file_name='image001.png'").fetchone()[0] != "skipped"


def test_classification_logo_is_provisionally_not_relevant_with_reason(world):
    conn, _, _ = world
    pipeline.run_extraction(conn)
    engine.run_classification(conn, "all")
    st = _states(conn)
    # Das Logo hängt an einer „Grundsteuerbescheid“-Mail, zählt aber nicht als Grundsteuerbescheid
    assert st["image001.png"][1] == "not_relevant"
    assert st["foto.png"][1] == "not_relevant"
    assert st["eingebettet.png"][1] == "not_relevant"
    # eigener Hinweis im Dateinamen: bleibt in der Prüfung
    assert st["grundsteuerbescheid.png"][1] in ("relevant", "potential")
    # große Bilder und Nicht-Bilder werden von dieser Regel nicht berührt
    assert st["gross.png"][1] == "unclassified" and st["eingebettet_gross.png"][1] == "unclassified"
    assert st["rechnung.pdf"][1] != "not_relevant"

    h = conn.execute("SELECT * FROM classification_history WHERE document_id=? ORDER BY id DESC LIMIT 1",
                     (_ids(conn)["image001.png"],)).fetchone()
    assert h["status"] == "not_relevant" and h["source"] == "auto" and h["confidence"] >= 0.6
    assert "nur aus E-Mails" in h["reason"] and "Betreff und Absender" in h["reason"]
    assert "Grundsteuer" not in h["reason"]
    assert conn.execute("SELECT COUNT(*) FROM document_tax_assignments WHERE document_id=?",
                        (_ids(conn)["image001.png"],)).fetchone()[0] == 0


def test_auto_classification_can_be_switched_off(world):
    conn, _, _ = world
    pipeline.run_extraction(conn)
    cfg.set_value(conn, "mailimg.auto", "0")
    engine.run_classification(conn, "all")
    # ohne die Erkennung gilt wieder das alte Verhalten: Betreff der Mail färbt auf das Logo ab
    assert _states(conn)["image001.png"][1] in ("potential", "relevant")
    cfg.set_value(conn, "mailimg.auto", "1")
    engine.run_classification(conn, "all")
    assert _states(conn)["image001.png"][1] == "not_relevant"


def test_manual_decision_is_never_overwritten(world):
    conn, _, _ = world
    pipeline.run_extraction(conn)
    engine.run_classification(conn, "all")
    logo = _ids(conn)["image001.png"]
    cat = next(c for c in repo.list_categories(conn) if c["area"] == "einkommensteuer")
    man.bulk_assign(conn, [logo], "relevant", cat["id"], tax_year=2024)         # Martim rettet das Bild
    engine.run_classification(conn, "all")
    row = conn.execute("SELECT classification_status, manually_reviewed FROM documents WHERE id=?", (logo,)).fetchone()
    assert (row[0], row[1]) == ("relevant", 1)
    assert conn.execute("SELECT COUNT(*) FROM document_tax_assignments WHERE document_id=? AND source='manual'",
                        (logo,)).fetchone()[0] == 1


def test_settings_validation_and_defaults(world):
    conn, _, _ = world
    cfg.set_value(conn, "mailimg.small_kb", "kaputt")
    assert mailimages.Policy.from_db(conn).small_kb == 50          # ungültiger Wert fällt auf den Standard zurück
    cfg.set_value(conn, "mailimg.small_kb", "0")
    assert mailimages.Policy.from_db(conn).small_kb == 1           # nie 0


def test_originals_unchanged_by_extraction_and_classification(world):
    conn, nas, mbox = world
    files = [nas / "auch_im_nas.png", mbox]
    before = {p: _sha(p) for p in files}
    pipeline.run_extraction(conn)
    engine.run_classification(conn, "all")
    cfg.set_value(conn, "mailimg.skip_ocr", "0")
    pipeline.run_extraction(conn, "retry")
    engine.run_classification(conn, "all")
    assert {p: _sha(p) for p in files} == before


def test_settings_page_saves_values_and_documents_page_uses_them(world, tmp_path):
    pytest.importorskip("streamlit")
    pytest.importorskip("pandas")
    from streamlit.testing.v1 import AppTest

    from taxdocs import jobs

    conn, _, _ = world
    pipeline.run_extraction(conn)
    conn.close()
    app_file = str(Path(__file__).resolve().parents[1] / "src" / "taxdocs" / "ui" / "app.py")
    jobs.manager.join(30)
    jobs.manager.dismiss()
    app = AppTest.from_file(app_file, default_timeout=60)
    app.run()
    app.sidebar.radio[0].set_value("Regeln").run()
    assert not app.exception
    assert app.checkbox(key="mailimg_skip").value is True and app.number_input(key="mailimg_small").value == 50
    app.checkbox(key="mailimg_skip").uncheck()
    app.number_input(key="mailimg_small").set_value(80)
    next(b for b in app.button if b.label == "Mailbild-Einstellungen speichern").click().run()
    assert not app.exception
    check = db.open_database(config.db_path())
    pol = mailimages.Policy.from_db(check)
    check.close()
    assert (pol.skip_ocr, pol.auto, pol.small_kb) == (False, True, 80)

    app.sidebar.radio[0].set_value("Dokumente").run()
    assert not app.exception
    assert app.number_input(key="mail_images_kb").value == 80                  # Filter übernimmt die eingestellte Grenze
    labels = set(app.dataframe[0].value["Lesestatus"])
    assert repo.EXTRACTION_LABELS["skipped"] in labels
    jobs.manager.join(30)
    jobs.manager.dismiss()
