"""Hintergrundaufträge und Vorschau."""

import threading

import pytest

from taxdocs import config, db, ingest, jobs
from taxdocs.extraction.pipeline import run_extraction
from taxdocs.preview import build_preview
from tests.helpers import INVOICE_LINES, scanned_pdf, text_image_png, text_pdf


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("TAXDOCS_DATA_DIR", str(tmp_path / "data"))
    jobs.manager.join(30)
    jobs.manager.dismiss()
    yield tmp_path
    jobs.manager.join(30)
    jobs.manager.dismiss()


def test_only_one_job_runs_and_cancel_is_cooperative(data_dir):
    started, release = threading.Event(), threading.Event()

    def slow(conn, progress, cancel):
        started.set()
        while not cancel():
            progress(1, 10, "arbeitet")
            release.wait(0.05)
        return {"status": "cancelled", "kind": "test"}

    assert jobs.manager.start("test", "Test", slow, config.db_path())
    assert started.wait(5)
    assert jobs.manager.running()
    assert jobs.manager.start("zweiter", "Zweiter", slow, config.db_path()) is False   # nur ein Auftrag gleichzeitig
    assert jobs.manager.current().done == 1
    jobs.manager.cancel()
    assert jobs.manager.join(10)
    assert jobs.manager.current().status == "cancelled"


def test_failing_job_reports_error_and_releases_manager(data_dir):
    def boom(conn, progress, cancel):
        raise RuntimeError("kaputt")

    jobs.manager.start("test", "Test", boom, config.db_path())
    assert jobs.manager.join(10)
    job = jobs.manager.current()
    assert job.status == "failed" and "RuntimeError" in job.error and not jobs.manager.running()
    assert jobs.manager.start("test", "Neu", lambda c, p, x: {}, config.db_path())


def test_stale_running_runs_are_marked_cancelled(data_dir):
    conn = db.open_database(config.db_path())
    conn.execute("INSERT INTO scan_runs(source_type, source_path) VALUES ('nas', 'x')")
    conn.execute("INSERT INTO processing_runs(kind) VALUES ('extract')")
    conn.commit()
    assert jobs.reconcile_stale_runs(conn) == 2
    assert conn.execute("SELECT status FROM scan_runs").fetchone()[0] == "cancelled"
    assert conn.execute("SELECT status FROM processing_runs").fetchone()[0] == "cancelled"


def test_real_scan_and_extraction_jobs(data_dir):
    root = data_dir / "nas"
    root.mkdir()
    (root / "a.pdf").write_bytes(text_pdf([INVOICE_LINES]))
    assert jobs.start_nas_scan(str(root))
    assert jobs.manager.join(30)
    assert jobs.manager.current().result["files_new"] == 1
    assert jobs.start_extraction()
    assert jobs.manager.join(30)
    job = jobs.manager.current()
    assert job.status == "finished" and job.result["ok"] == 1


def test_preview_pdf_image_text_and_missing_original(conn, data_dir):
    root = data_dir / "nas"
    root.mkdir()
    (root / "t.pdf").write_bytes(text_pdf([INVOICE_LINES, ["Seite zwei"]]))
    (root / "b.png").write_bytes(text_image_png(["Hallo"]))
    (root / "n.txt").write_text("Nur Text zum Anzeigen", encoding="utf-8")
    ingest.scan_nas(conn, root)
    run_extraction(conn)
    ids = {r["file_name"]: r["id"] for r in conn.execute("SELECT id, file_name FROM documents")}
    pdf = build_preview(conn, ids["t.pdf"], 2)
    assert pdf.kind == "pdf" and pdf.pages == 2 and pdf.image.startswith(b"\x89PNG")
    assert build_preview(conn, ids["t.pdf"], 99).pages == 2                         # Seitenzahl wird begrenzt
    assert build_preview(conn, ids["b.png"]).kind == "image"
    txt = build_preview(conn, ids["n.txt"])
    assert txt.kind == "text" and "Nur Text" in txt.text
    (root / "t.pdf").unlink()
    jobs_cache = __import__("taxdocs.preview", fromlist=["_PATH_CACHE"])._PATH_CACHE
    jobs_cache.clear()
    gone = build_preview(conn, ids["t.pdf"])
    assert gone.kind == "text" and "nicht erreichbar" in gone.message               # Rückfall auf gespeicherten Text
    assert build_preview(conn, 99999).kind == "none"


def test_scanned_pdf_preview_does_not_need_text(conn, data_dir):
    root = data_dir / "nas"
    root.mkdir()
    (root / "s.pdf").write_bytes(scanned_pdf(["Nur Bild"]))
    ingest.scan_nas(conn, root)
    doc = conn.execute("SELECT id FROM documents").fetchone()[0]
    assert build_preview(conn, doc).kind == "pdf"
