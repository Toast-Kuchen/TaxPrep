import hashlib
from pathlib import Path

from taxdocs import ingest
from taxdocs import repository as repo
from taxdocs.mbox_reader import iter_mbox
from tests.helpers import PDF_BYTES, PNG_BYTES, build_message, make_tree, mbox_bytes


def _write_mbox(tmp_path, messages):
    p = tmp_path / "export.mbox"
    p.write_bytes(mbox_bytes(messages))
    return p


def test_reader_splits_messages_and_unescapes(tmp_path):
    p = _write_mbox(tmp_path, [build_message("Eins"), build_message("Zwei")])
    msgs = list(iter_mbox(p))
    assert len(msgs) == 2
    assert b"\nFrom nobody" in msgs[0][1]  # ">From" wurde zurückgewandelt


def test_import_emails_and_attachments(conn, tmp_path):
    msgs = [
        build_message("Rechnung März", [("rechnung.pdf", PDF_BYTES, "application", "pdf")]),
        build_message("Logo", [("logo.png", PNG_BYTES, "image", "png")]),
        build_message("Ohne Anhang"),
    ]
    p = _write_mbox(tmp_path, msgs)
    att = tmp_path / "att"
    res = ingest.import_mbox(conn, p, att)
    assert res.mails_seen == 3 and res.mails_new == 3 and res.files_new == 2 and res.files_error == 0
    mail = conn.execute("SELECT * FROM emails WHERE subject='Rechnung März'").fetchone()
    assert mail["sender"] == "info@hv.example" and mail["recipients"] == "ich@example.org"
    assert mail["date_iso"].startswith("2024-03-05T09:00:00")
    assert "Hallo" in mail["body_text"]
    a = conn.execute("SELECT * FROM email_attachments WHERE email_id=?", (mail["id"],)).fetchone()
    assert a["sha256"] == hashlib.sha256(PDF_BYTES).hexdigest() and a["file_name"] == "rechnung.pdf"
    loc = conn.execute("SELECT * FROM document_locations WHERE email_id=?", (mail["id"],)).fetchone()
    assert Path(loc["stored_path"]).read_bytes() == PDF_BYTES


def test_duplicate_messages_and_attachments(conn, tmp_path):
    m = build_message("Rechnung", [("a.pdf", PDF_BYTES, "application", "pdf")])
    m2 = build_message("Weiterleitung", [("andere_bezeichnung.pdf", PDF_BYTES, "application", "pdf")])
    p = _write_mbox(tmp_path, [m, m, m2])
    res = ingest.import_mbox(conn, p, tmp_path / "att")
    assert res.mails_new == 2 and res.mails_duplicate == 1
    assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM document_locations").fetchone()[0] == 2
    assert conn.execute("SELECT COUNT(*) FROM email_attachments").fetchone()[0] == 2
    assert len(list((tmp_path / "att").rglob("*.pdf"))) == 1  # nur eine physische Kopie


def test_reimport_is_idempotent(conn, tmp_path):
    p = _write_mbox(tmp_path, [build_message("X", [("a.pdf", PDF_BYTES, "application", "pdf")])])
    ingest.import_mbox(conn, p, tmp_path / "att")
    res = ingest.import_mbox(conn, p, tmp_path / "att")
    assert res.mails_new == 0 and res.mails_duplicate == 1
    assert conn.execute("SELECT COUNT(*) FROM email_attachments").fetchone()[0] == 1


def test_mbox_is_not_modified(conn, tmp_path):
    p = _write_mbox(tmp_path, [build_message("X", [("a.pdf", PDF_BYTES, "application", "pdf")])])
    before = (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
    ingest.import_mbox(conn, p, tmp_path / "att")
    assert (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) == before


def test_nas_and_mail_share_one_document(conn, tmp_path):
    root = tmp_path / "nas"
    make_tree(root)
    ingest.scan_nas(conn, root)
    p = _write_mbox(tmp_path, [build_message("Rechnung", [("x.pdf", PDF_BYTES, "application", "pdf")])])
    res = ingest.import_mbox(conn, p, tmp_path / "att")
    assert res.files_new == 0 and res.files_duplicate == 1
    doc = conn.execute("SELECT id FROM documents WHERE sha256=?", (hashlib.sha256(PDF_BYTES).hexdigest(),)).fetchone()
    types = {loc["location_type"] for loc in repo.document_locations(conn, doc["id"])}
    assert types == {"nas", "email_attachment"}
    assert repo.dashboard_stats(conn)["duplicates"] == 1


def test_broken_message_does_not_abort_import(conn, tmp_path, monkeypatch):
    p = _write_mbox(tmp_path, [build_message("Gut"), build_message("Kaputt"), build_message("Auch gut")])
    real = ingest._body_text

    def boom(msg):
        if msg["Subject"] == "Kaputt":
            raise ValueError("defekt")
        return real(msg)

    monkeypatch.setattr(ingest, "_body_text", boom)
    res = ingest.import_mbox(conn, p, tmp_path / "att")
    assert res.mails_new == 2 and res.files_error == 1
    assert conn.execute("SELECT COUNT(*) FROM scan_errors").fetchone()[0] == 1


def test_same_message_id_with_different_bytes_is_marked_as_duplicate(conn, tmp_path):
    first = build_message("Rechnung", [("a.pdf", PDF_BYTES, "application", "pdf")])
    second = build_message("Rechnung", [("a.pdf", PDF_BYTES, "application", "pdf")])
    second["X-Gmail-Labels"] = "Steuer"  # gleiche Nachricht, anderer Rohinhalt (anderes Label)
    p = _write_mbox(tmp_path, [first, second])
    res = ingest.import_mbox(conn, p, tmp_path / "att")
    assert res.mails_new == 2 and res.mails_duplicate == 0
    rows = conn.execute("SELECT id, duplicate_of_email_id FROM emails ORDER BY id").fetchall()
    assert rows[0]["duplicate_of_email_id"] is None
    assert rows[1]["duplicate_of_email_id"] == rows[0]["id"]
    assert repo.dashboard_stats(conn)["duplicate_emails"] == 1
    assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1  # Anhang bleibt ein Dokument


def test_interrupted_import_marks_run_as_cancelled(conn, tmp_path):
    import pytest

    p = _write_mbox(tmp_path, [build_message(f"Mail {i}") for i in range(12)])

    def interrupt(_source, _n):
        raise KeyboardInterrupt  # wie Streamlit, das ein laufendes Skript per BaseException abbricht

    with pytest.raises(KeyboardInterrupt):
        ingest.import_mbox(conn, p, tmp_path / "att", progress=interrupt)
    run = conn.execute("SELECT status, finished_at FROM scan_runs").fetchone()
    assert run["status"] == "cancelled" and run["finished_at"]
