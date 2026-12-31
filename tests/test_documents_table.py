"""Dokumententabelle: alle Einträge, Zeilenauswahl, Details, Sammelaktionen, Filter für Logos und Mailbilder."""

import hashlib
from email.message import EmailMessage
from pathlib import Path

import pandas as pd
import pytest

pytest.importorskip("streamlit")
pytest.importorskip("pandas")

from streamlit.testing.v1 import AppTest  # noqa: E402

from taxdocs import config, db, ingest, jobs  # noqa: E402
from taxdocs import repository as repo  # noqa: E402
from taxdocs.classification import manual as man  # noqa: E402
from tests.helpers import PDF_BYTES, PNG_BYTES, add_document, mbox_bytes  # noqa: E402

APP = str(Path(__file__).resolve().parents[1] / "src" / "taxdocs" / "ui" / "app.py")


@pytest.fixture
def app(tmp_path, monkeypatch):
    monkeypatch.setenv("TAXDOCS_DATA_DIR", str(tmp_path / "data"))
    jobs.manager.join(30)
    jobs.manager.dismiss()
    yield AppTest.from_file(APP, default_timeout=60)
    jobs.manager.join(30)
    jobs.manager.dismiss()


def _db():
    return db.open_database(config.db_path())


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _no_exception(at):
    assert not at.exception, [e.value for e in at.exception]


def _open_documents(app):
    app.run()
    app.sidebar.radio[0].set_value("Dokumente").run()
    _no_exception(app)


def _select(app, rows=(), cell=None):
    """Setzt die Auswahl der Tabelle wie im Browser: ``rows`` = Kästchen links (nur für Sammelaktionen),
    ``cell`` = Zeile, in die geklickt wurde (zeigt die Details). Zeilennummern ab 0."""
    key = app.session_state["doc_table_key"]
    cells = [[cell, "Dateiname"]] if cell is not None else []
    app.session_state[key] = {"selection": {"rows": list(rows), "columns": [], "cells": cells}}
    app.run()
    _no_exception(app)


def _select_rows(app, *positions):
    _select(app, rows=positions)


def _click_row(app, position, rows=()):
    _select(app, rows=rows, cell=position)


def _bulk_label(app):
    return next(e.label for e in app.expander if e.label.startswith("Sammelaktionen"))


def _button(app, label):
    return next(b for b in app.button if b.label == label)


def _seed(conn, n, prefix="beleg"):
    return [add_document(conn, f"{prefix}_{i:04d}.pdf", nas_path=f"/nas/{prefix}_{i:04d}.pdf") for i in range(n)]


def _est_category(conn):
    cats = repo.list_categories(conn)
    return next(c for c in cats if c["area"] == "einkommensteuer")


# ---------------------------------------------------------------- Repository


def test_list_documents_has_no_limit_by_default(conn):
    _seed(conn, 650)
    assert len(repo.list_documents(conn)) == 650
    assert len(repo.list_documents(conn, limit=7)) == 7
    assert repo.list_documents(conn)[0]["file_name"] == "beleg_0649.pdf"       # neueste zuerst


def test_mail_image_filter(conn, tmp_path):
    small_inline = _mail("Logo", "image001.png", PNG_BYTES, inline=True)
    same_logo_again = _mail("Noch ein Logo", "image001.png", PNG_BYTES, inline=True)
    small_attached = _mail("Foto", "foto.png", PNG_BYTES + b"2", inline=False)
    big_image = _mail("Scan", "scan.png", PNG_BYTES + b"x" * 80_000, inline=False)
    pdf = _mail("Rechnung", "rechnung.pdf", PDF_BYTES, inline=False)
    mbox = tmp_path / "m.mbox"
    mbox.write_bytes(mbox_bytes([small_inline, same_logo_again, small_attached, big_image, pdf]))
    nas = tmp_path / "nas"
    nas.mkdir()
    (nas / "nas_bild.png").write_bytes(PNG_BYTES + b"nas")
    ingest.scan_nas(conn, nas)
    ingest.import_mbox(conn, mbox, tmp_path / "att")

    def names(**kw):
        return sorted(r["file_name"] for r in repo.list_documents(conn, repo.DocumentFilter(**kw)))

    assert len(repo.list_documents(conn)) == 5                       # gleiches Logo = ein Dokument
    assert names(mail_images_max_kb=50) == ["foto.png", "image001.png"]
    assert names(mail_images_max_kb=50, only_inline=True) == ["image001.png"]
    assert names(mail_images_max_kb=100) == ["foto.png", "image001.png", "scan.png"]
    assert names(mail_images_max_kb=None) == ["foto.png", "image001.png", "nas_bild.png", "rechnung.pdf", "scan.png"]
    # Bild, das auch auf dem NAS liegt, ist kein Mailbild
    (nas / "kopie.png").write_bytes(PNG_BYTES + b"2")
    ingest.scan_nas(conn, nas)
    assert names(mail_images_max_kb=50) == ["image001.png"]


def _source_fixture(conn, tmp_path):
    """Je ein Dokument nur im NAS, nur als E-Mail-Anhang und an beiden Orten (gleicher Inhalt = ein Dokument)."""
    nas = tmp_path / "nas"
    nas.mkdir()
    (nas / "nur_nas.pdf").write_bytes(PDF_BYTES + b"nas")
    (nas / "beides.pdf").write_bytes(PDF_BYTES + b"beide")
    mbox = tmp_path / "m.mbox"
    mbox.write_bytes(mbox_bytes([
        _mail("Erste", "beides_aus_mail.pdf", PDF_BYTES + b"beide", inline=False),
        _mail("Zweite", "nur_mail.pdf", PDF_BYTES + b"mail", inline=False)]))
    ingest.scan_nas(conn, nas)
    ingest.import_mbox(conn, mbox, tmp_path / "att")
    return nas, mbox


def test_source_filter_and_counts(conn, tmp_path):
    _source_fixture(conn, tmp_path)

    def names(**kw):
        return sorted(r["file_name"] for r in repo.list_documents(conn, repo.DocumentFilter(**kw)))

    assert len(repo.list_documents(conn)) == 3                       # gleicher Inhalt in NAS und Mail = ein Dokument
    assert names(source="") == ["beides.pdf", "nur_mail.pdf", "nur_nas.pdf"]
    assert names(source="nas") == ["beides.pdf", "nur_nas.pdf"]       # alles, was im NAS liegt
    assert names(source="email") == ["beides.pdf", "nur_mail.pdf"]     # alles, was als Mail-Anhang vorkam
    assert names(source="only_nas") == ["nur_nas.pdf"]
    assert names(source="only_email") == ["nur_mail.pdf"]
    assert names(source="both") == ["beides.pdf"]
    assert names(source="nas", search="nur") == ["nur_nas.pdf"]       # lässt sich mit anderen Filtern verbinden
    assert repo.source_counts(conn) == {"only_nas": 1, "only_email": 1, "both": 1}
    assert set(repo.SOURCE_LABELS) - {""} == {"nas", "email", "only_nas", "only_email", "both"}
    with pytest.raises(ValueError):
        repo.list_documents(conn, repo.DocumentFilter(source="kaputt"))


def test_source_counts_of_an_empty_database(conn):
    assert repo.source_counts(conn) == {"only_nas": 0, "only_email": 0, "both": 0}


def _mail(subject, filename, data, inline):
    m = EmailMessage()
    m["From"] = "Absender <a@example.org>"
    m["To"] = "ich@example.org"
    m["Subject"] = subject
    m["Date"] = "Tue, 05 Mar 2024 10:00:00 +0100"
    m["Message-ID"] = f"<{subject.replace(' ', '')}@example>"
    m.set_content("Text")
    maintype, subtype = ("image", "png") if filename.endswith(".png") else ("application", "pdf")
    if inline:
        m.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename, disposition="inline",
                         cid="<c1@example>")
    else:
        m.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    return m


# ---------------------------------------------------------------- Sammelzuordnung (ohne Oberfläche)


def test_bulk_assign_replace_and_add_keep_history(conn):
    ids = _seed(conn, 3)
    cat = _est_category(conn)
    other = next(c for c in repo.list_categories(conn) if c["area"] == "einkommensteuer" and c["id"] != cat["id"])
    assert man.bulk_assign(conn, ids[:2], "relevant", cat["id"], 2023) == (2, 0)
    for i in ids[:2]:
        row = conn.execute("SELECT status, manually_reviewed FROM (SELECT classification_status AS status, "
                           "manually_reviewed FROM documents WHERE id=?)", (i,)).fetchone()
        assert (row["status"], row["manually_reviewed"]) == ("relevant", 1)
        assert [(a["category_id"], a["tax_year"], a["source"]) for a in man.get_assignments(conn, i)] == \
            [(cat["id"], 2023, "manual")]
    assert conn.execute("SELECT classification_status, manually_reviewed FROM documents WHERE id=?",
                        (ids[2],)).fetchone()[:] == ("unclassified", 0)

    man.bulk_assign(conn, ids[:1], "potential", other["id"], None, mode="add")          # ergänzen, Jahr offen
    got = sorted((a["category_id"], a["tax_year"]) for a in man.get_assignments(conn, ids[0]))
    assert got == sorted([(cat["id"], 2023), (other["id"], None)])
    man.bulk_assign(conn, ids[:1], "relevant", other["id"], "2024", mode="replace")     # Jahr als Text, ersetzen
    assert [(a["category_id"], a["tax_year"]) for a in man.get_assignments(conn, ids[0])] == [(other["id"], 2024)]
    hist = man.history(conn, ids[0])
    assert hist[0]["reason"].startswith("Sammelaktion: ") and "2024" in hist[0]["reason"]
    assert len(hist) == 3                                          # jede Änderung steht in der Historie


def test_bulk_assign_rejects_bad_input_and_changes_nothing(conn):
    ids = _seed(conn, 2)
    cat = _est_category(conn)
    rental = next(c for c in repo.list_categories(conn) if c["area"] == "vermietung")
    for kwargs in (dict(status="relevant", category_id=None), dict(status="relevant", category_id=9999),
                   dict(status="not_relevant", category_id=cat["id"]),
                   dict(status="relevant", category_id=cat["id"], tax_year="abc"),
                   dict(status="relevant", category_id=cat["id"], tax_year=1800),
                   dict(status="relevant", category_id=cat["id"], mode="zusammen"),
                   dict(status="relevant", category_id=cat["id"], property_id=1)):     # Immobilie bei ESt-Kategorie
        with pytest.raises(man.ManualError):
            man.bulk_assign(conn, ids, **kwargs)
    assert conn.execute("SELECT COUNT(*) FROM document_tax_assignments").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM documents WHERE manually_reviewed=1").fetchone()[0] == 0
    # Vermietungs-Kategorie ohne Immobilie ist erlaubt (wird als „Immobilie offen“ zur Prüfung gestellt)
    assert man.bulk_assign(conn, ids, "relevant", rental["id"], 2023) == (2, 0)
    assert "immobilie_unklar" in conn.execute("SELECT review_flags FROM documents WHERE id=?", (ids[0],)).fetchone()[0]
    # unbekannte Dokumente werden übersprungen
    assert man.bulk_assign(conn, [ids[0], 424242], "relevant", cat["id"], 2023) == (1, 1)


def test_bulk_is_one_transaction_and_rolls_back_on_unexpected_error(conn, monkeypatch):
    ids = _seed(conn, 4)
    cat = _est_category(conn)
    real = man.save_manual
    calls = []

    def flaky(*a, **k):
        calls.append(1)
        if len(calls) == 3:
            raise RuntimeError("Festplatte voll")
        return real(*a, **k)

    monkeypatch.setattr(man, "save_manual", flaky)
    with pytest.raises(RuntimeError):
        man.bulk_assign(conn, ids, "relevant", cat["id"], 2023)
    assert conn.execute("SELECT COUNT(*) FROM documents WHERE manually_reviewed=1").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM document_tax_assignments").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM classification_history").fetchone()[0] == 0


def test_bulk_not_relevant_and_reset(conn):
    ids = _seed(conn, 3)
    assert man.bulk_mark_not_relevant(conn, ids) == 3
    assert {r[0] for r in conn.execute("SELECT classification_status FROM documents")} == {"not_relevant"}
    assert man.bulk_reset_to_auto(conn, ids) == 3
    assert conn.execute("SELECT COUNT(*) FROM documents WHERE manually_reviewed=1").fetchone()[0] == 0


# ---------------------------------------------------------------- Oberfläche


def test_table_shows_all_documents_and_a_row_click_opens_details_below(app):
    conn = _db()
    _seed(conn, 520)
    conn.close()
    _open_documents(app)
    assert any(c.value == "520 Dokumente" for c in app.caption)
    assert not any("max. 500" in c.value for c in app.caption)
    table = app.dataframe[0].value
    assert len(table) == 520 and table.iloc[0]["Dateiname"] == "beleg_0519.pdf"
    assert not any(sb.label == "Dokument-Details" for sb in app.selectbox)          # kein Auswahlfeld mehr
    assert not app.subheader                                                       # ohne Auswahl keine Details

    assert any("Klicke in eine Zeile" in i.value for i in app.info)
    assert _bulk_label(app) == "Sammelaktionen (0 angehakt, 520 in der Liste)"

    _click_row(app, 3)                                                             # Klick irgendwo in die Zeile genügt
    assert [s.value for s in app.subheader] == ["beleg_0516.pdf"]                   # Zeile 3 = viertneuestes Dokument
    assert not any("Klicke in eine Zeile" in i.value for i in app.info)
    assert _bulk_label(app) == "Sammelaktionen (0 angehakt, 520 in der Liste)"      # ohne Kästchen keine Sammelaktion
    assert not next(e for e in app.expander if e.label.startswith("Sammelaktionen")).proto.expanded

    _click_row(app, 3, rows=(0, 1))                                                # Kästchen und Klick sind unabhängig
    assert [s.value for s in app.subheader] == ["beleg_0516.pdf"]
    assert _bulk_label(app) == "Sammelaktionen (2 angehakt, 520 in der Liste)"
    assert next(e for e in app.expander if e.label.startswith("Sammelaktionen")).proto.expanded

    _select_rows(app, 0, 1)                                                        # nur Kästchen: keine Detailansicht
    assert not app.subheader
    assert _bulk_label(app) == "Sammelaktionen (2 angehakt, 520 in der Liste)"
    _select_rows(app, 5)                                                           # auch ein einzelnes Kästchen ist Sammelaktion
    assert not app.subheader and _bulk_label(app).startswith("Sammelaktionen (1 angehakt")
    _select(app)
    assert not app.subheader


def test_selection_resets_when_the_filter_changes(app):
    conn = _db()
    _seed(conn, 30)
    conn.close()
    _open_documents(app)
    _click_row(app, 2)
    assert app.subheader
    app.text_input[0].set_value("beleg_0001").run()                 # Suchfilter → andere Liste
    _no_exception(app)
    assert len(app.dataframe[0].value) == 1
    assert not app.subheader                                       # alte Zeilennummer zeigt nicht auf ein falsches Dokument


def test_bulk_assign_selected_rows_via_form(app, tmp_path):
    conn = _db()
    ids = _seed(conn, 3)
    cat = _est_category(conn)
    conn.close()
    _open_documents(app)
    _select_rows(app, 0, 1)                                         # die beiden neuesten
    _button(app, "2 Dokumente zuordnen").click().run()               # ohne Kategorie: Fehlermeldung, nichts geändert
    assert any("Kategorie" in e.value for e in app.error)
    assert _db().execute("SELECT COUNT(*) FROM documents WHERE manually_reviewed=1").fetchone()[0] == 0
    app.selectbox(key="bulk_cat").select(cat["id"])
    app.text_input(key="bulk_year").set_value("2024")
    _button(app, "2 Dokumente zuordnen").click().run()
    _no_exception(app)
    assert any("2 Dokumente zugeordnet" in s.value for s in app.success)
    conn = _db()
    for i in (ids[2], ids[1]):
        assert conn.execute("SELECT classification_status, manually_reviewed FROM documents WHERE id=?",
                            (i,)).fetchone()[:] == ("relevant", 1)
        assert [(a["category_id"], a["tax_year"]) for a in man.get_assignments(conn, i)] == [(cat["id"], 2024)]
    assert conn.execute("SELECT classification_status, manually_reviewed FROM documents WHERE id=?",
                        (ids[0],)).fetchone()[:] == ("unclassified", 0)         # nicht ausgewählt
    conn.close()
    assert not app.subheader and _bulk_label(app).startswith("Sammelaktionen (0 angehakt")  # Auswahl ist zurückgesetzt


def test_confirmation_is_required_for_all_in_list_and_for_large_selections(app):
    conn = _db()
    _seed(conn, 40)
    conn.close()
    _open_documents(app)

    # „alle in der Liste“ → ohne Bestätigung gesperrt
    app.radio(key="bulk_scope_a").set_value("alle Dokumente der Liste").run()
    assert _button(app, "Als nicht relevant markieren").disabled
    assert _button(app, "40 Dokumente zuordnen").disabled
    app.checkbox(key="bulk_confirm_all_40").check().run()
    assert not _button(app, "Als nicht relevant markieren").disabled
    _button(app, "Als nicht relevant markieren").click().run()
    _no_exception(app)
    assert any("40 Dokumente als nicht relevant markiert" in s.value for s in app.success)
    conn = _db()
    assert conn.execute("SELECT COUNT(*) FROM documents WHERE classification_status='not_relevant' "
                        "AND manually_reviewed=1").fetchone()[0] == 40
    conn.close()

    # große Auswahl (mehr als 25) braucht ebenfalls eine Bestätigung, kleine nicht
    _select_rows(app, *range(26))
    assert _button(app, "Als nicht relevant markieren").disabled
    _select_rows(app, *range(25))
    assert not _button(app, "Als nicht relevant markieren").disabled

    # Sammelaktion zurücknehmen
    _button(app, "Auf automatische Einstufung zurücksetzen").click().run()
    _no_exception(app)
    conn = _db()
    assert conn.execute("SELECT COUNT(*) FROM documents WHERE manually_reviewed=1").fetchone()[0] == 15
    conn.close()


def test_sort_out_logos_and_mail_images_and_originals_stay_unchanged(app, tmp_path):
    nas = tmp_path / "nas"
    nas.mkdir()
    (nas / "nas_bild.png").write_bytes(PNG_BYTES + b"nas")
    mbox = tmp_path / "m.mbox"
    mbox.write_bytes(mbox_bytes([
        _mail("Logo", "image001.png", PNG_BYTES, inline=True),
        _mail("Noch ein Logo", "image001.png", PNG_BYTES, inline=True),
        _mail("Scan", "scan.png", PNG_BYTES + b"x" * 80_000, inline=False),
        _mail("Rechnung", "rechnung.pdf", PDF_BYTES, inline=False)]))
    before = {p: _sha(p) for p in (nas / "nas_bild.png", mbox)}
    conn = _db()
    ingest.scan_nas(conn, nas)
    ingest.import_mbox(conn, mbox, tmp_path / "att")
    conn.close()

    _open_documents(app)
    assert any(c.value == "4 Dokumente" for c in app.caption)
    assert set(app.dataframe[0].value["Quelle"]) == {"NAS", "E-Mail (eingebettet)", "E-Mail"}
    app.checkbox(key="mail_images").check().run()
    _no_exception(app)
    shown = app.dataframe[0].value
    assert list(shown["Dateiname"]) == ["image001.png"]            # zwei Mails, ein Dokument; Scan zu groß, PDF kein Bild
    assert shown.iloc[0]["Fundorte"] == 2

    app.radio(key="bulk_scope_a").set_value("alle Dokumente der Liste").run()
    app.checkbox(key="bulk_confirm_all_1").check().run()
    _button(app, "Als nicht relevant markieren").click().run()
    _no_exception(app)

    conn = _db()
    status = {r["file_name"]: (r["classification_status"], r["manually_reviewed"])
              for r in conn.execute("SELECT file_name, classification_status, manually_reviewed FROM documents")}
    assert status == {"image001.png": ("not_relevant", 1), "nas_bild.png": ("unclassified", 0),
                      "scan.png": ("unclassified", 0), "rechnung.pdf": ("unclassified", 0)}
    conn.close()
    assert {p: _sha(p) for p in before} == before                  # Originale unverändert


def test_originals_unchanged_by_bulk_actions(app, tmp_path):
    nas = tmp_path / "nas"
    nas.mkdir()
    files = []
    for i in range(3):
        f = nas / f"beleg_{i}.pdf"
        f.write_bytes(PDF_BYTES + str(i).encode())
        files.append(f)
    before = {f: (_sha(f), f.stat().st_mtime_ns) for f in files}
    conn = _db()
    ingest.scan_nas(conn, nas)
    cat = _est_category(conn)
    conn.close()
    _open_documents(app)
    _select_rows(app, 0, 1, 2)
    app.selectbox(key="bulk_cat").select(cat["id"])
    _button(app, "3 Dokumente zuordnen").click().run()
    _no_exception(app)
    assert any("3 Dokumente zugeordnet" in s.value for s in app.success)
    assert {f: (_sha(f), f.stat().st_mtime_ns) for f in files} == before


def test_clicked_row_is_read_from_the_cell_selection_and_highlighted():
    from taxdocs.ui.page_documents import _clicked_row, _highlight

    sel = {"selection": {"rows": [4], "columns": [], "cells": [[2, "ID"]]}}
    assert _clicked_row(sel, 5) == 2
    assert _clicked_row({"selection": {"rows": [4], "columns": [], "cells": []}}, 5) is None     # Kästchen allein: keine Zeile
    assert _clicked_row(sel, 2) is None                                                          # Liste inzwischen kürzer
    assert _clicked_row({"selection": {"cells": [[-1, "ID"]]}}, 5) is None
    assert _clicked_row({"selection": {"cells": [["x", "ID"], [3, "ID"]]}}, 5) == 3             # Unbrauchbares wird übergangen
    for junk in (None, {}, {"selection": None}, "kaputt"):
        assert _clicked_row(junk, 5) is None

    view = pd.DataFrame({"ID": range(6), "Dateiname": list("abcdef")})
    assert _highlight(view, None) is view
    styler = _highlight(view, 4)
    styler._compute()
    assert {row for row, _col in styler.ctx} == {4}                       # nur die angeklickte Zeile ist formatiert
    assert styler.data is view or styler.data.equals(view)


def test_source_filter_on_the_documents_page_and_originals_unchanged(app, tmp_path):
    conn = _db()
    nas, mbox = _source_fixture(conn, tmp_path)
    conn.close()
    before = {p: _sha(p) for p in (nas / "nur_nas.pdf", nas / "beides.pdf", mbox)}

    _open_documents(app)
    box = app.selectbox(key="doc_source")
    assert box.label == "Quelle" and box.value == ""
    assert any("1 nur im NAS, 1 nur als E-Mail-Anhang, 1 an beiden Orten" in c.value for c in app.caption)
    assert set(app.dataframe[0].value["Quelle"]) == {"NAS", "E-Mail", "NAS + E-Mail"}

    for key, expected in (("only_nas", {"NAS"}), ("only_email", {"E-Mail"}), ("both", {"NAS + E-Mail"}),
                          ("nas", {"NAS", "NAS + E-Mail"}), ("email", {"E-Mail", "NAS + E-Mail"})):
        app.selectbox(key="doc_source").select(key).run()
        _no_exception(app)
        assert set(app.dataframe[0].value["Quelle"]) == expected, key
        assert any(c.value == f"{len(app.dataframe[0].value)} Dokumente" for c in app.caption)
    app.selectbox(key="doc_source").select("").run()
    assert len(app.dataframe[0].value) == 3

    # Die Auswahl gehört zur Liste: Quellenwechsel setzt Klick und Häkchen zurück
    _click_row(app, 1)
    assert app.subheader
    app.selectbox(key="doc_source").select("only_nas").run()
    _no_exception(app)
    assert not app.subheader
    assert {p: _sha(p) for p in before} == before                  # Originale unverändert


# ---------------------------------------------------------------- Dokument ohne Fundort


def test_source_label_copes_with_missing_values():
    from taxdocs.ui.page_documents import NO_LOCATION_LABEL, _source_label

    nan = float("nan")                                   # so liefert pandas fehlende Werte (pandas 3)
    assert _source_label(None, None) == NO_LOCATION_LABEL
    assert _source_label(nan, nan) == NO_LOCATION_LABEL
    assert _source_label("", 0) == NO_LOCATION_LABEL
    assert _source_label("nas", nan) == "NAS"            # kein Mail-Anhang: inline ist NULL
    assert _source_label("nas,email_attachment", 0) == "NAS + E-Mail"
    assert _source_label("email_attachment", 1) == "E-Mail (eingebettet)"
    assert _source_label("email_attachment", nan) == "E-Mail"


def test_document_without_location_is_listed_and_the_page_does_not_crash(app, tmp_path):
    """Ändert sich der Inhalt einer Datei im NAS, hängt der Fundort am neuen Dokument; das alte hat dann keinen
    Fundort mehr. Die Dokumentenseite darf daran nicht scheitern (Fehler „'float' object has no attribute 'split'“)."""
    nas = tmp_path / "nas"
    nas.mkdir()
    changing = nas / "bescheid.pdf"
    (nas / "bleibt.pdf").write_bytes(PDF_BYTES + b"bleibt")
    changing.write_bytes(PDF_BYTES + b"erste Fassung")
    conn = _db()
    ingest.scan_nas(conn, nas)
    changing.write_bytes(PDF_BYTES + b"zweite Fassung mit anderer Groesse")
    ingest.scan_nas(conn, nas)
    orphans = [r for r in repo.list_documents(conn) if r["locations"] == 0]
    assert len(orphans) == 1 and orphans[0]["sources"] is None      # das alte Dokument ist übrig geblieben
    assert len(repo.list_documents(conn)) == 3
    conn.close()
    before = {p: _sha(p) for p in nas.iterdir()}

    _open_documents(app)
    view = app.dataframe[0].value
    assert len(view) == 3
    assert sorted(view["Quelle"]) == ["NAS", "NAS", "kein Fundort"]
    assert sorted(view["Fundorte"]) == [0, 1, 1]
    for key in ("nas", "only_nas", "email", "only_email", "both", ""):      # alle Quellenfilter ohne Fehler
        app.selectbox(key="doc_source").select(key).run()
        _no_exception(app)
    assert {p: _sha(p) for p in nas.iterdir()} == before                    # Originale unverändert
