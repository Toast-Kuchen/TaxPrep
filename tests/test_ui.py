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
    monkeypatch.setenv("TAXDOCS_DATA_DIR", str(tmp_path / "data"))
    return AppTest.from_file(APP, default_timeout=30)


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
    next(b for b in app.button if b.label == "NAS-Scan starten").click().run()
    _no_exception(app)
    assert any("Fertig: 5 Dateien" in s.value for s in app.success)

    app.text_input(key="mbox_path").set_value(str(mbox)).run()
    next(b for b in app.button if b.label == "MBOX einlesen").click().run()
    _no_exception(app)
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
