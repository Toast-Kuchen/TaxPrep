import hashlib
import os

from taxdocs import ingest, repository as repo
from tests.helpers import make_tree


def _snapshot(files):
    return {k: (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns) for k, p in files.items()}


def test_scan_captures_everything_and_dedupes(conn, tmp_path):
    root = tmp_path / "nas"
    files = make_tree(root)
    res = ingest.scan_nas(conn, root)
    assert res.files_seen == 5
    assert res.files_new == 4 and res.files_duplicate == 1 and res.files_error == 0
    assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 4
    assert conn.execute("SELECT COUNT(*) FROM document_locations").fetchone()[0] == 5
    assert repo.dashboard_stats(conn)["duplicates"] == 1
    paths = {r["path"] for r in conn.execute("SELECT path FROM document_locations")}
    assert str(files["a"]) in paths and str(files["a_copy"]) in paths


def test_originals_are_not_modified(conn, tmp_path):
    root = tmp_path / "nas"
    files = make_tree(root)
    before = _snapshot(files)
    ingest.scan_nas(conn, root)
    assert _snapshot(files) == before
    assert sorted(os.listdir(root)) == sorted(["2023", "Sonstiges", "scan.jpg"])


def test_rescan_is_incremental(conn, tmp_path):
    root = tmp_path / "nas"
    make_tree(root)
    ingest.scan_nas(conn, root)
    res = ingest.scan_nas(conn, root)
    assert res.files_unchanged == 5 and res.files_new == 0
    assert conn.execute("SELECT COUNT(*) FROM document_locations").fetchone()[0] == 5


def test_changed_file_gets_new_document(conn, tmp_path):
    root = tmp_path / "nas"
    files = make_tree(root)
    ingest.scan_nas(conn, root)
    files["c"].write_text("anderer Inhalt, deutlich länger", encoding="utf-8")
    res = ingest.scan_nas(conn, root)
    assert res.files_new == 1
    assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 5


def test_manual_review_state_survives_rescan(conn, tmp_path):
    root = tmp_path / "nas"
    make_tree(root)
    ingest.scan_nas(conn, root)
    conn.execute("UPDATE documents SET classification_status='relevant', manually_reviewed=1, "
                 "internal_comment='geprüft'")
    conn.commit()
    ingest.scan_nas(conn, root)
    row = conn.execute("SELECT classification_status, manually_reviewed, internal_comment FROM documents "
                       "LIMIT 1").fetchone()
    assert tuple(row) == ("relevant", 1, "geprüft")


def test_unreadable_file_is_logged_and_scan_continues(conn, tmp_path, monkeypatch):
    root = tmp_path / "nas"
    files = make_tree(root)
    real = ingest.sha256_file

    def flaky(path):
        if str(path).endswith("scan.jpg"):
            raise PermissionError("kein Zugriff")
        return real(path)

    monkeypatch.setattr(ingest, "sha256_file", flaky)
    res = ingest.scan_nas(conn, root)
    assert res.files_error == 1 and res.files_new == 3
    err = conn.execute("SELECT error_type, location FROM scan_errors").fetchone()
    assert err["error_type"] == "PermissionError" and err["location"] == str(files["b"])


def test_missing_path_raises(conn, tmp_path):
    import pytest
    with pytest.raises(FileNotFoundError):
        ingest.scan_nas(conn, tmp_path / "gibt_es_nicht")
