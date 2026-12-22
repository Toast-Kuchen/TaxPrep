"""Rauchtest der Streamlit-Oberfläche (headless, ohne Browser)."""

import pytest

pytest.importorskip("streamlit")
pytest.importorskip("pandas")

from pathlib import Path  # noqa: E402

from streamlit.testing.v1 import AppTest  # noqa: E402

from tests.helpers import PDF_BYTES, build_message, make_tree, mbox_bytes  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "src" / "taxdocs" / "ui" / "app.py")


@pytest.fixture
def app(tmp_path, monkeypatch):
    from taxdocs import jobs

    monkeypatch.setenv("TAXDOCS_DATA_DIR", str(tmp_path / "data"))
    jobs.manager.join(30)
    jobs.manager.dismiss()
    yield AppTest.from_file(APP, default_timeout=30)
    jobs.manager.join(30)
    jobs.manager.dismiss()


def _click(app, label):
    from taxdocs import jobs

    next(b for b in app.button if b.label == label).click().run()
    _no_exception(app)
    assert jobs.manager.join(60)          # Hintergrundauftrag abwarten
    app.run()                             # Ergebnis anzeigen
    _no_exception(app)


def _no_exception(at):
    assert not at.exception, [e.value for e in at.exception]


def test_all_pages_render_on_empty_database(app):
    app.run()
    _no_exception(app)
    for page in ("Dashboard", "Datenquellen", "Dokumente", "Fehlerprotokoll"):
        app.sidebar.radio[0].set_value(page).run()
        _no_exception(app)


def test_scan_and_import_via_ui(app, tmp_path):
    root = tmp_path / "nas"
    make_tree(root)
    mbox = tmp_path / "export.mbox"
    mbox.write_bytes(mbox_bytes([build_message("Rechnung", [("x.pdf", PDF_BYTES, "application", "pdf")])]))

    app.run()
    app.sidebar.radio[0].set_value("Datenquellen").run()
    app.text_input(key="nas_path").set_value(str(root)).run()
    _click(app, "NAS-Scan starten")
    assert any("Fertig: 5 Dateien" in s.value for s in app.success)

    app.text_input(key="mbox_path").set_value(str(mbox)).run()
    _click(app, "MBOX einlesen")
    assert any("1 E-Mails" in s.value for s in app.success)

    app.sidebar.radio[0].set_value("Dashboard").run()
    _no_exception(app)
    values = {m.label: m.value for m in app.metric}
    assert values["Erfasste Dokumente"] == "4"
    assert values["Erkannte Duplikate (mehrere Fundorte)"] == "1"  # PDF: 2x NAS + 1x E-Mail
    assert values["Erfasste E-Mails"] == "1"

    app.sidebar.radio[0].set_value("Dokumente").run()
    _no_exception(app)
    assert len(app.dataframe) == 1


def test_missing_paths_are_rejected_before_starting(app, tmp_path):
    app.run()
    app.sidebar.radio[0].set_value("Datenquellen").run()
    app.text_input(key="nas_path").set_value(str(tmp_path / "gibt_es_nicht")).run()
    next(b for b in app.button if b.label == "NAS-Scan starten").click().run()
    _no_exception(app)
    assert any("existiert nicht" in e.value for e in app.error)


def test_extraction_filters_detail_and_manual_correction(app, tmp_path):
    from tests.helpers import INVOICE_LINES, text_pdf

    root = tmp_path / "nas"
    root.mkdir()
    (root / "23-12-01 Muster Hausverwaltung GmbH – Hausgeldabrechnung.pdf").write_bytes(text_pdf([INVOICE_LINES]))
    app.run()
    app.sidebar.radio[0].set_value("Datenquellen").run()
    app.text_input(key="nas_path").set_value(str(root)).run()
    _click(app, "NAS-Scan starten")
    _click(app, "Offene Dokumente lesen")
    assert any("Fertig: 1 von 1 Dokumenten gelesen" in s.value for s in app.success)

    app.sidebar.radio[0].set_value("Dokumente").run()
    _no_exception(app)
    assert len(app.dataframe) == 1
    row = app.dataframe[0].value.iloc[0]
    assert row["Art"] == "Rechnung" or row["Art"] == "Abrechnung"
    assert row["Dokumentdatum"] == "01.12.2023" and row["Betrag"] == "1.234,56 EUR"
    assert row["Lesestatus"] == "Text erkannt"

    # Filter nach Dokumentdatum: außerhalb des Bereichs → keine Treffer
    app.text_input[1].set_value("01.01.2025").run()
    _no_exception(app)
    assert len(app.dataframe) == 0
    app.text_input[1].set_value("").run()

    # Manuelle Korrektur im Detail
    doc_id = int(app.selectbox[-1].value)
    app.text_input(key=f"meta_{doc_id}_payment_date").set_value("15.04.2024")
    next(b for b in app.button if b.label == "Korrekturen speichern").click().run()
    _no_exception(app)
    assert app.text_input(key=f"meta_{doc_id}_payment_date").value == "15.04.2024"
    assert any("Gespeichert" in s.value for s in app.success)
    app.text_input(key=f"meta_{doc_id}_amount").set_value("keine Zahl")
    next(b for b in app.button if b.label == "Korrekturen speichern").click().run()
    assert any("Betrag" in e.value for e in app.error)
