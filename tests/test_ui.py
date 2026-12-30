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


def _click_row(app, position):
    """Klick in eine Zelle der Dokumententabelle (Zeilennummer ab 0): zeigt das Dokument unter der Tabelle."""
    key = app.session_state["doc_table_key"]
    app.session_state[key] = {"selection": {"rows": [], "columns": [], "cells": [[position, "Dateiname"]]}}
    app.run()
    _no_exception(app)


def _no_exception(at):
    assert not at.exception, [e.value for e in at.exception]


def test_all_pages_render_on_empty_database(app):
    app.run()
    _no_exception(app)
    for page in ("Dashboard", "Datenquellen", "Dokumente", "Manuelle Prüfung", "Immobilien", "Regeln", "Fehlerprotokoll", "Anleitung"):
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
    assert not any(sb.key == "doc_detail" for sb in app.selectbox)      # kein eigenes Auswahlfeld mehr
    assert not any(sub.value == "Dokument-Details" for sub in app.selectbox)
    _click_row(app, 0)
    doc_id = int(app.dataframe[0].value.iloc[0]["ID"])
    assert any(h.value.startswith("23-12-01 Muster") for h in app.subheader)     # Details erscheinen unter der Tabelle
    app.text_input(key=f"meta_{doc_id}_payment_date").set_value("15.04.2024")
    next(b for b in app.button if b.label == "Korrekturen speichern").click().run()
    _no_exception(app)
    assert app.text_input(key=f"meta_{doc_id}_payment_date").value == "15.04.2024"
    assert any("Gespeichert" in s.value for s in app.success)
    app.text_input(key=f"meta_{doc_id}_amount").set_value("keine Zahl")
    next(b for b in app.button if b.label == "Korrekturen speichern").click().run()
    assert any("Betrag" in e.value for e in app.error)


# ---------------------------------------------------------------- Phase 3


def _db():
    from taxdocs import config, db

    return db.open_database(config.db_path())


def _label(app, label):
    return next(b for b in app.button if b.label == label)


def test_classification_review_properties_and_rules_via_ui(app, tmp_path):
    from tests.helpers import text_pdf

    root = tmp_path / "nas"
    root.mkdir()
    (root / "a.pdf").write_bytes(text_pdf([["Zuwendungsbestätigung", "Spendenbescheinigung für Beispiel e. V.",
                                           "Leistungszeitraum: 01.01.2023 - 31.12.2023"]]))
    (root / "b.pdf").write_bytes(text_pdf([["Notarieller Kaufvertrag", "Kaufpreisaufteilung Gebäudeanteil"]]))
    (root / "c.pdf").write_bytes(text_pdf([["Liebe Grüße", "bis Sonntag"]]))
    app.run()
    app.sidebar.radio[0].set_value("Datenquellen").run()
    app.text_input(key="nas_path").set_value(str(root)).run()
    _click(app, "NAS-Scan starten")
    _click(app, "Offene Dokumente lesen")
    _click(app, "Noch nicht eingestufte Dokumente einstufen (3)")
    assert any("Fertig: 3 von 3 Dokumenten eingestuft" in s.value for s in app.success)

    # Dashboard weist auf die Prüfung hin
    app.sidebar.radio[0].set_value("Dashboard").run()
    _no_exception(app)
    assert any("Zu prüfen" in i.value for i in app.info)

    # Dokumentansicht: Einstufung mit Begründung und Historie
    app.sidebar.radio[0].set_value("Dokumente").run()
    _no_exception(app)
    view = app.dataframe[0].value
    assert sorted(view["Einstufung"]) == ["Noch nicht klassifiziert", "Potenziell relevant – Prüfung erforderlich",
                                          "Steuerlich relevant"]
    # Filter „Steuerjahr“ ohne Zuordnung → nichts außer Jahr 2023 vorhanden
    conn = _db()
    rel_id = conn.execute("SELECT id FROM documents WHERE classification_status='relevant'").fetchone()[0]
    assert conn.execute("SELECT tax_year FROM document_tax_assignments WHERE document_id=?", (rel_id,)).fetchone()[0] == 2023

    # Manuelle Prüfung: Abgrenzungsfall (Kaufvertrag) nur manuell bestätigen
    app.sidebar.radio[0].set_value("Manuelle Prüfung").run()
    _no_exception(app)
    app.selectbox(key="queue_kind").set_value("abgrenzung").run()
    _no_exception(app)
    assert any("Steuerliche Behandlung" in c.value for c in app.caption) or any(
        "prüfen" in i.value.lower() for i in app.info)
    queue_doc = conn.execute("SELECT id FROM documents WHERE review_flags LIKE '%abgrenzung%'").fetchone()[0]
    next(b for b in app.button if b.key == f"accept_q{queue_doc}").click().run()
    _no_exception(app)
    row = conn.execute("SELECT manually_reviewed, classification_status FROM documents WHERE id=?", (queue_doc,)).fetchone()
    assert (row[0], row[1]) == (1, "relevant")

    # Immobilie anlegen
    app.sidebar.radio[0].set_value("Immobilien").run()
    _no_exception(app)
    next(t for t in app.text_input if t.label == "Kurzname (z. B. „Haus Beispielweg“)").set_value("Haus Beispielweg")
    next(t for t in app.text_input if t.label == "Anschrift (optional)").set_value("Beispielweg 12, 12345 Beispielstadt")
    _label(app, "Anlegen").click().run()
    _no_exception(app)
    assert conn.execute("SELECT name FROM properties").fetchone()[0] == "Haus Beispielweg"
    assert conn.execute("SELECT value FROM property_keys WHERE key_type='address'").fetchone()[0] == "Beispielweg 12"
    app.run()
    assert any("Haus Beispielweg" in e.label for e in app.expander)

    # Regeln: Seite, Schwellenwerte und eigene Regel
    app.sidebar.radio[0].set_value("Regeln").run()
    _no_exception(app)
    assert any(df.shape[0] >= 80 for df in (d.value for d in app.dataframe))
    next(t for t in app.text_input if t.label == "Name").set_value("Tierheim")
    next(t for t in app.text_input if t.label.startswith("Muster")).set_value("tierheim|tierschutz")
    # ohne Kategorie wird eine Kategorie-Regel abgelehnt (verständliche Meldung, nichts gespeichert)
    _label(app, "Regel speichern").click().run()
    _no_exception(app)
    assert any("Kategorie" in e.value for e in app.error)
    assert conn.execute("SELECT COUNT(*) FROM classification_rules WHERE origin='user'").fetchone()[0] == 0
    # als Gegenindiz (ohne Kategorie) wird sie gespeichert
    next(s for s in app.selectbox if s.label == "Wirkung").set_value("not_relevant")
    _label(app, "Regel speichern").click().run()
    _no_exception(app)
    row = conn.execute("SELECT name, effect, pattern FROM classification_rules WHERE origin='user'").fetchone()
    assert tuple(row) == ("Tierheim", "not_relevant", "tierheim|tierschutz")
    conn.close()


def test_documents_page_einstufung_tab_manual_save(app, tmp_path):
    from tests.helpers import text_pdf

    root = tmp_path / "nas"
    root.mkdir()
    (root / "x.pdf").write_bytes(text_pdf([["Zuwendungsbestätigung", "Spendenbescheinigung"]]))
    app.run()
    app.sidebar.radio[0].set_value("Datenquellen").run()
    app.text_input(key="nas_path").set_value(str(root)).run()
    _click(app, "NAS-Scan starten")
    _click(app, "Offene Dokumente lesen")
    _click(app, "Noch nicht eingestufte Dokumente einstufen (1)")
    app.sidebar.radio[0].set_value("Dokumente").run()
    _no_exception(app)
    _click_row(app, 0)
    doc_id = int(app.dataframe[0].value.iloc[0]["ID"])
    app.text_input(key=f"year_d{doc_id}_0").set_value("2022")
    app.text_area(key=f"comment_d{doc_id}").set_value("Original beim Steuerordner")
    next(b for b in app.button if b.label == "Speichern" and b.proto.form_id.startswith("assign_form")).click().run()
    _no_exception(app)
    conn = _db()
    d = conn.execute("SELECT manually_reviewed, internal_comment FROM documents WHERE id=?", (doc_id,)).fetchone()
    assert (d[0], d[1]) == (1, "Original beim Steuerordner")
    assert conn.execute("SELECT tax_year, source FROM document_tax_assignments WHERE document_id=?",
                        (doc_id,)).fetchone()[:] == (2022, "manual")
    # ungültiges Jahr → Fehlermeldung, nichts verändert
    app.text_input(key=f"year_d{doc_id}_0").set_value("abc")
    next(b for b in app.button if b.label == "Speichern" and b.proto.form_id.startswith("assign_form")).click().run()
    assert any("Steuerjahr" in e.value for e in app.error)
    assert conn.execute("SELECT tax_year FROM document_tax_assignments WHERE document_id=?", (doc_id,)).fetchone()[0] == 2022
    conn.close()


def test_missing_modules_are_reported_and_block_reading(app, tmp_path, monkeypatch):
    """Fehlt z. B. das PDF-Modul, steht das sichtbar oben; das Lesen ist gesperrt statt alles als Fehler zu markieren."""
    from taxdocs import diagnostics
    from tests.helpers import text_pdf

    root = tmp_path / "nas"
    root.mkdir()
    (root / "a.pdf").write_bytes(text_pdf([["Zuwendungsbestätigung"]]))
    app.run()
    app.sidebar.radio[0].set_value("Datenquellen").run()
    app.text_input(key="nas_path").set_value(str(root)).run()
    _click(app, "NAS-Scan starten")

    fake = [{"module": "pymupdf", "package": "pymupdf", "purpose": "PDF lesen", "ok": False,
             "error": "nicht installiert", "version": None}]
    monkeypatch.setattr(diagnostics, "missing", lambda deep=False: fake)
    app.run()
    _no_exception(app)
    assert any("pymupdf" in e.value and "Start_Steuerdokumente.bat" in e.value for e in app.error)
    assert next(b for b in app.button if b.label == "Offene Dokumente lesen").disabled
    assert next(b for b in app.button if b.label == "Fehlgeschlagene erneut versuchen").disabled


def test_dashboard_shows_system_status_and_help_page_renders_guide(app):
    app.run()
    _no_exception(app)
    assert not app.error                                            # in der Testumgebung sind alle Module da
    assert any(e.label.startswith("Systemstatus") for e in app.expander)
    app.sidebar.radio[0].set_value("Anleitung").run()
    _no_exception(app)
    assert any("Muss das Programm" in m.value for m in app.markdown)


def _db():
    from taxdocs import config, db

    return db.open_database(config.db_path())


def _folder_editor_key(app):
    return next(k for k in app.session_state.keys() if k.startswith("nas_folder_editor_"))


def test_folder_selection_flow_via_ui(app, tmp_path):
    from taxdocs import nasfolders
    from tests.helpers import make_year_tree

    root = tmp_path / "nas"
    root.mkdir()
    make_year_tree(root)
    app.run()
    app.sidebar.radio[0].set_value("Datenquellen").run()
    app.text_input(key="nas_path").set_value(str(root)).run()
    assert any("Ohne eingelesene Ordnerstruktur" in i.value for i in app.info)

    _click(app, "Ordnerstruktur einlesen")
    assert any("12 Ordner mit 8 Dateien gelesen" in s.value for s in app.success)
    assert any(b.label == "Ordnerstruktur neu einlesen" for b in app.button)
    # Struktur da, nichts ausgewählt: Scan gesperrt, Hinweis sichtbar
    assert next(b for b in app.button if b.label == "NAS-Scan starten").disabled
    assert any("kein Ordner ausgewählt" in w.value for w in app.warning)

    # Vorschlag: laufendes Jahr (im Test das neueste vorhandene, 2026)
    assert app.selectbox(key="nas_year").value == 2026
    next(b for b in app.button if b.label == "Nur dieses Jahr auswählen").click().run()
    _no_exception(app)
    conn = _db()
    assert nasfolders.selected_folders(conn, str(root)) == [
        "2026", "2026/Rechnungen", "2026/Versand", "2026/Versand/Lieferschein", "Belege 2026"]
    assert any("5 Ordner" in s.value for s in app.success)

    # Haken in der Tabelle: Ordner „2025“ mit Unterordnern dazunehmen (Zeile 3 in der Baumreihenfolge)
    key = _folder_editor_key(app)
    app.session_state[key] = {"edited_rows": {3: {"Auswahl": True}}, "added_rows": [], "deleted_rows": []}
    app.run()
    _no_exception(app)
    assert "2025" in nasfolders.selected_folders(conn, str(root))
    assert "2025/Rechnungen" in nasfolders.selected_folders(conn, str(root))
    assert not any(f.startswith("2024") for f in nasfolders.selected_folders(conn, str(root)))

    next(b for b in app.button if b.label == "Alle abwählen").click().run()
    _no_exception(app)
    assert nasfolders.selected_folders(conn, str(root)) == []
    next(b for b in app.button if b.label == "Alle auswählen").click().run()
    assert len(nasfolders.selected_folders(conn, str(root))) == 12
    next(b for b in app.button if b.label == "Alle abwählen").click().run()

    app.selectbox(key="nas_year").select(2025).run()
    next(b for b in app.button if b.label == "Nur dieses Jahr auswählen").click().run()
    next(b for b in app.button if b.label == "Dieses Jahr dazunehmen").click().run()      # nochmals dasselbe: keine Änderung
    assert nasfolders.selected_folders(conn, str(root)) == ["2025", "2025/Rechnungen"]
    app.selectbox(key="nas_year").select(2026).run()
    next(b for b in app.button if b.label == "Dieses Jahr dazunehmen").click().run()
    assert len(nasfolders.selected_folders(conn, str(root))) == 7

    # Scan: nur Dateien direkt in den ausgewählten Ordnern
    _click(app, "NAS-Scan starten")
    assert any("Fertig: 5 Dateien" in s.value for s in app.success)     # a25, info26, a26, l26, b26
    names = {r[0] for r in conn.execute("SELECT file_name FROM document_locations")}
    assert names == {"a25.txt", "info26.txt", "a26.txt", "l26.txt", "b26.txt"}

    # Lesen betrifft nur den Arbeitsbereich; die Dokumentenliste zeigt standardmäßig nur diesen
    app.sidebar.radio[0].set_value("Dokumente").run()
    _no_exception(app)
    assert app.selectbox(key="doc_scope").value is True
    conn.close()


def test_scope_switch_and_other_root_do_not_hide_documents(app, tmp_path):
    from taxdocs import nasfolders, settings

    root = tmp_path / "nas"
    root.mkdir()
    (root / "2026").mkdir()
    (root / "2026" / "a.txt").write_text("a", encoding="utf-8")
    (root / "Rest").mkdir()
    (root / "Rest" / "b.txt").write_text("b", encoding="utf-8")
    app.run()
    app.sidebar.radio[0].set_value("Datenquellen").run()
    app.text_input(key="nas_path").set_value(str(root)).run()
    _click(app, "NAS-Scan starten")                                   # ohne Struktur: alles
    assert any("Fertig: 2 Dateien" in s.value for s in app.success)
    _click(app, "Ordnerstruktur einlesen")
    next(b for b in app.button if b.label == "Nur dieses Jahr auswählen").click().run()
    app.sidebar.radio[0].set_value("Dokumente").run()
    assert app.selectbox(key="doc_scope").value is True
    conn = _db()
    assert [d["file_name"] for d in __import__("taxdocs.repository", fromlist=["x"]).list_documents(
        conn, __import__("taxdocs.repository", fromlist=["x"]).DocumentFilter(in_scope=True))] == ["a.txt"]
    app.selectbox(key="doc_scope").select(False).run()
    _no_exception(app)
    # Dashboard und manuelle Prüfung zeigen nur die Auswahl (ein Dokument liegt außerhalb)
    conn.execute("UPDATE documents SET classification_status='potential'")
    conn.commit()
    app.sidebar.radio[0].set_value("Dashboard").run()
    _no_exception(app)
    assert next(m for m in app.metric if m.label == "Erfasste Dokumente").value == "1"
    assert any("1 von 2 erfassten Dokumenten" in c.value for c in app.caption)
    app.sidebar.radio[0].set_value("Manuelle Prüfung").run()
    _no_exception(app)
    assert any("Ordnerauswahl aktiv" in c.value for c in app.caption)
    assert app.selectbox(key="queue_kind").options[0] == "Potenziell relevant (1)"
    app.sidebar.radio[0].set_value("Datenquellen").run()
    app.checkbox(key="nas_scope_limit").uncheck().run()
    assert settings.get_bool(conn, nasfolders.SCOPE_SETTING) is False
    app.sidebar.radio[0].set_value("Dokumente").run()
    _no_exception(app)
    assert not [s for s in app.selectbox if s.key == "doc_scope"]      # ohne Beschränkung kein Filter nötig
    conn.close()
