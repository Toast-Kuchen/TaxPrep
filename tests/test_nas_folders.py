"""Ordnerauswahl für den NAS-Scan: Einlesen, Auswahl, Jahresvorschlag, Scan nur über Ordner, Arbeitsbereich."""

import hashlib
import os
from datetime import datetime

import pytest

from taxdocs import config, ingest, jobs, nasfolders, scanner, settings
from taxdocs import repository as repo
from taxdocs.extraction.pipeline import run_extraction
from tests.helpers import INVOICE_LINES, PDF_BYTES, add_document, make_year_tree, text_pdf


def snapshot(root):
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[str(p)] = (hashlib.sha256(p.read_bytes()).hexdigest(), p.stat().st_mtime_ns)
    return out


@pytest.fixture
def tree(tmp_path):
    root = tmp_path / "nas"
    root.mkdir()
    return root, make_year_tree(root)


def rels(conn, root):
    return [r["rel_path"] for r in nasfolders.list_folders(conn, str(root))]


# ------------------------------------------------------------------ Jahreszahlen


def test_years_are_found_only_as_own_numbers():
    assert nasfolders.years_in("Belege 2026") == [2026]
    assert nasfolders.years_in("2025-12 Abschluss 2026") == [2025, 2026]
    assert nasfolders.years_in("Rechnung2026") == [2026]
    assert nasfolders.years_in("Kontonummer 120260") == []
    assert nasfolders.years_in("20261") == []
    assert nasfolders.years_in("1850 und 3000") == []
    assert nasfolders.folder_years("2026/Versand/Beleg 2025") == [2025, 2026]
    assert nasfolders.folder_years("") == []
    assert nasfolders.folder_name("2026/Versand") == "Versand"
    assert nasfolders.folder_name("") == "(Startordner)"


# ------------------------------------------------------------------ Einlesen


def test_read_structure_lists_folders_and_counts_without_changing_anything(conn, tree):
    root, _ = tree
    before = snapshot(root)
    res = nasfolders.read_structure(conn, str(root))
    assert snapshot(root) == before
    assert res.status == "finished" and res.errors == 0
    assert res.folders == 12 and res.new_folders == 12 and res.removed_folders == 0
    assert res.files == 8                        # ohne Systemordner „@eaDir“
    got = {r["rel_path"]: r for r in nasfolders.list_folders(conn, str(root))}
    assert "@eaDir" not in got and "@eaDir/2026" not in got
    assert got[""]["depth"] == 0 and got[""]["file_count"] == 1 and got[""]["total_files"] == 8
    assert got["2026"]["depth"] == 1 and got["2026"]["file_count"] == 1 and got["2026"]["total_files"] == 3
    assert got["2026/Versand/Lieferschein"]["depth"] == 3
    assert got["2026/Versand"]["file_count"] == 0 and got["2026/Versand"]["total_files"] == 1
    assert not any(r["selected"] for r in got.values())            # Neues ist nie von selbst ausgewählt
    assert nasfolders.has_structure(conn, str(root))
    assert nasfolders.read_at(conn, str(root))


def test_tree_order_puts_children_right_below_their_folder(conn, tree):
    root, _ = tree
    nasfolders.read_structure(conn, str(root))
    assert rels(conn, root) == ["", "2024", "2024/Rechnungen", "2025", "2025/Rechnungen", "2026", "2026/Rechnungen",
                                "2026/Versand", "2026/Versand/Lieferschein", "Allgemein", "Allgemein/Verträge",
                                "Belege 2026"]


def test_reading_again_keeps_selection_adds_new_and_drops_vanished(conn, tree):
    root, files = tree
    nasfolders.read_structure(conn, str(root))
    nasfolders.set_selected(conn, str(root), ["2026"], True, with_subfolders=True)
    (root / "2027").mkdir()
    (root / "2027" / "neu.txt").write_text("neu", encoding="utf-8")
    files["allg"].unlink()
    (root / "Allgemein" / "Verträge").rmdir()
    res = nasfolders.read_structure(conn, str(root))
    assert res.new_folders == 1 and res.removed_folders == 1
    got = {r["rel_path"]: r for r in nasfolders.list_folders(conn, str(root))}
    assert "Allgemein/Verträge" not in got
    assert got["2027"]["file_count"] == 1 and not got["2027"]["selected"]
    assert got["2026"]["selected"] and got["2026/Versand/Lieferschein"]["selected"]
    assert nasfolders.selected_folders(conn, str(root)) == ["2026", "2026/Rechnungen", "2026/Versand",
                                                            "2026/Versand/Lieferschein"]


def test_cancelled_read_stores_nothing(conn, tree):
    root, _ = tree
    res = nasfolders.read_structure(conn, str(root), cancel=lambda: True)
    assert res.status == "cancelled"
    assert not nasfolders.has_structure(conn, str(root))


def test_root_spelling_does_not_matter(conn, tree):
    root, _ = tree
    nasfolders.read_structure(conn, str(root) + "/")
    assert nasfolders.has_structure(conn, str(root))
    assert nasfolders.has_structure(conn, "  " + str(root) + "  ")
    assert not nasfolders.has_structure(conn, str(root / "2026"))
    assert not nasfolders.has_structure(conn, "")


# ------------------------------------------------------------------ Auswahl


def test_select_with_and_without_subfolders_all_and_none(conn, tree):
    root, _ = tree
    nasfolders.read_structure(conn, str(root))
    assert nasfolders.set_selected(conn, str(root), ["2026"], True) == 1
    assert nasfolders.selected_folders(conn, str(root)) == ["2026"]
    assert nasfolders.set_selected(conn, str(root), ["2026"], True, with_subfolders=True) == 3   # 3 weitere
    assert len(nasfolders.selected_folders(conn, str(root))) == 4
    assert nasfolders.set_selected(conn, str(root), ["2026/Versand"], False, with_subfolders=True) == 2
    assert nasfolders.selected_folders(conn, str(root)) == ["2026", "2026/Rechnungen"]
    assert nasfolders.set_all(conn, str(root), True) == 10
    assert nasfolders.selection_counts(conn, str(root)) == {"folders": 12, "selected": 12, "files": 8,
                                                            "selected_files": 8}
    assert nasfolders.set_all(conn, str(root), False) == 12
    assert nasfolders.selection_counts(conn, str(root))["selected"] == 0


def test_subfolder_selection_does_not_leak_into_similar_names(conn, tmp_path):
    root = tmp_path / "nas"
    for rel in ("A_B/x", "AxB/x", "100%/x", "100/x", "A"):
        (root / rel).mkdir(parents=True)
    nasfolders.read_structure(conn, str(root))
    nasfolders.set_selected(conn, str(root), ["A_B"], True, with_subfolders=True)
    nasfolders.set_selected(conn, str(root), ["100%"], True, with_subfolders=True)
    assert nasfolders.selected_folders(conn, str(root)) == ["100%", "100%/x", "A_B", "A_B/x"]


def test_selection_is_kept_per_root(conn, tree, tmp_path):
    root, _ = tree
    other = tmp_path / "andere"
    (other / "2026").mkdir(parents=True)
    nasfolders.read_structure(conn, str(root))
    nasfolders.read_structure(conn, str(other))
    nasfolders.set_all(conn, str(root), True)
    assert nasfolders.selected_folders(conn, str(other)) == []


# ------------------------------------------------------------------ Jahresvorschlag


def test_year_suggestion_replaces_or_adds(conn, tree):
    root, _ = tree
    nasfolders.read_structure(conn, str(root))
    assert nasfolders.available_years(conn, str(root)) == [2026, 2025, 2024]
    assert nasfolders.year_folders(conn, str(root), 2026) == [
        "2026", "2026/Rechnungen", "2026/Versand", "2026/Versand/Lieferschein", "Belege 2026"]
    assert nasfolders.suggest_year(conn, str(root), 2026) == 5
    assert nasfolders.selected_folders(conn, str(root)) == [
        "2026", "2026/Rechnungen", "2026/Versand", "2026/Versand/Lieferschein", "Belege 2026"]
    assert nasfolders.suggest_year(conn, str(root), 2025, replace=False) == 2
    assert len(nasfolders.selected_folders(conn, str(root))) == 7
    assert nasfolders.suggest_year(conn, str(root), 2024) == 2          # ersetzt: nur noch 2024
    assert nasfolders.selected_folders(conn, str(root)) == ["2024", "2024/Rechnungen"]


def test_default_year_is_current_year_or_newest_before_it(conn, tree):
    root, _ = tree
    nasfolders.read_structure(conn, str(root))
    assert nasfolders.default_year(conn, str(root), datetime(2026, 12, 30)) == 2026
    assert nasfolders.default_year(conn, str(root), datetime(2027, 1, 2)) == 2026      # 2027 gibt es (noch) nicht
    assert nasfolders.default_year(conn, str(root), datetime(2025, 3, 1)) == 2025
    assert nasfolders.default_year(conn, str(root), datetime(2020, 3, 1)) == 2024      # nur spätere Jahre: das nächstliegende


def test_default_year_without_any_year_in_names(conn, tmp_path):
    root = tmp_path / "nas"
    (root / "Allgemein").mkdir(parents=True)
    nasfolders.read_structure(conn, str(root))
    assert nasfolders.default_year(conn, str(root)) is None
    assert nasfolders.available_years(conn, str(root)) == []


# ------------------------------------------------------------------ Scan nur über Ordner


def test_scan_reads_only_direct_files_of_selected_folders(conn, tree):
    root, files = tree
    before = snapshot(root)
    nasfolders.read_structure(conn, str(root))
    nasfolders.set_selected(conn, str(root), ["2026", "Belege 2026"], True)       # ohne Unterordner
    res = ingest.scan_nas(conn, root, folders=nasfolders.selected_folders(conn, str(root)))
    assert res.files_seen == 2 and res.files_new == 2 and res.files_error == 0
    names = {r["file_name"] for r in conn.execute("SELECT file_name FROM document_locations")}
    assert names == {"info26.txt", "b26.txt"}
    assert snapshot(root) == before                                              # Originale bleiben unverändert

    nasfolders.set_selected(conn, str(root), ["2026"], True, with_subfolders=True)  # sukzessive ergänzen
    nasfolders.set_selected(conn, str(root), [""], True)                             # auch der Startordner selbst
    res = ingest.scan_nas(conn, root, folders=nasfolders.selected_folders(conn, str(root)))
    assert res.files_seen == 5 and res.files_unchanged == 2 and res.files_new == 3
    names = {r["file_name"] for r in conn.execute("SELECT file_name FROM document_locations")}
    assert names == {"info26.txt", "b26.txt", "a26.txt", "l26.txt", "start.txt"}
    assert snapshot(root) == before


def test_scan_without_folders_still_reads_everything_but_skips_system_folders(conn, tree):
    root, _ = tree
    res = ingest.scan_nas(conn, root)
    assert res.files_seen == 8
    assert not any("@eaDir" in r["path"] for r in conn.execute("SELECT path FROM document_locations"))


def test_scan_with_empty_selection_reads_nothing(conn, tree):
    root, _ = tree
    res = ingest.scan_nas(conn, root, folders=[])
    assert res.files_seen == 0
    assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0


def test_missing_selected_folder_is_reported_not_fatal(conn, tree):
    root, _ = tree
    errors = []
    found = list(scanner.iter_files_in(root, ["gibt_es_nicht", "2026"], lambda p, e: errors.append(p)))
    assert [os.path.basename(p) for p in found] == ["info26.txt"] and len(errors) == 1
    res = ingest.scan_nas(conn, root, folders=["gibt_es_nicht", "2026"])
    assert res.files_seen == 1 and res.files_error >= 1


# ------------------------------------------------------------------ Arbeitsbereich


def _scan_everything(conn, root):
    nasfolders.read_structure(conn, str(root))
    ingest.scan_nas(conn, root)
    repo.set_setting(conn, "nas_path", str(root))


def test_scope_is_off_until_structure_is_read_or_when_switched_off(conn, tree):
    root, _ = tree
    ingest.scan_nas(conn, root)
    repo.set_setting(conn, "nas_path", str(root))
    assert nasfolders.scope_document_ids(conn) is None and nasfolders.scope_root(conn) is None
    nasfolders.read_structure(conn, str(root))
    assert nasfolders.scope_document_ids(conn) == set()                    # Struktur da, nichts ausgewählt
    settings.set_value(conn, nasfolders.SCOPE_SETTING, "0")
    assert nasfolders.scope_document_ids(conn) is None
    ids = [1, 2, 3]
    assert nasfolders.restrict_to_scope(conn, ids) is ids


def test_scope_contains_selected_folders_and_all_mail_attachments(conn, tree):
    root, _ = tree
    _scan_everything(conn, root)
    from tests.helpers import add_document

    mail_doc = add_document(conn, "anhang.pdf", "x")                       # E-Mail-Anhang
    nasfolders.set_selected(conn, str(root), ["2026"], True)
    scope = nasfolders.scope_document_ids(conn)
    in_scope = {r["file_name"] for r in conn.execute(
        f"SELECT file_name FROM documents WHERE id IN ({','.join(map(str, scope))})")}
    assert in_scope == {"info26.txt", "anhang.pdf"}
    assert mail_doc in scope
    nasfolders.set_selected(conn, str(root), ["2026"], True, with_subfolders=True)
    assert len(nasfolders.scope_document_ids(conn)) == 4                   # info26, a26, l26 und der E-Mail-Anhang
    assert nasfolders.restrict_to_scope(conn, [mail_doc, 9999]) == [mail_doc]


def test_document_in_two_places_counts_when_one_of_them_is_selected(conn, tmp_path):
    root = tmp_path / "nas"
    for rel in ("2025", "2026"):
        (root / rel).mkdir(parents=True)
        (root / rel / "gleich.pdf").write_bytes(PDF_BYTES)
    _scan_everything(conn, root)
    assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 1
    nasfolders.set_selected(conn, str(root), ["2025"], True)
    assert len(nasfolders.scope_document_ids(conn)) == 1
    nasfolders.set_all(conn, str(root), False)
    assert nasfolders.scope_document_ids(conn) == set()


def test_document_filter_in_scope(conn, tree):
    root, _ = tree
    _scan_everything(conn, root)
    nasfolders.set_selected(conn, str(root), ["2026"], True, with_subfolders=True)
    assert len(repo.list_documents(conn)) == 8
    scoped = repo.list_documents(conn, repo.DocumentFilter(in_scope=True))
    assert {d["file_name"] for d in scoped} == {"info26.txt", "a26.txt", "l26.txt"}
    both = repo.list_documents(conn, repo.DocumentFilter(in_scope=True, search="a26"))
    assert [d["file_name"] for d in both] == ["a26.txt"]


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("TAXDOCS_DATA_DIR", str(tmp_path / "data"))
    jobs.manager.join(30)
    jobs.manager.dismiss()
    yield tmp_path
    jobs.manager.join(30)
    jobs.manager.dismiss()


def test_jobs_read_folders_scan_selection_and_limit_reading_and_classification(data_dir):
    root = data_dir / "nas"
    for rel in ("2025", "2026"):
        (root / rel).mkdir(parents=True)
        (root / rel / f"rechnung {rel}.pdf").write_bytes(text_pdf([INVOICE_LINES + [rel]]))
    assert jobs.start_folder_read(str(root))
    assert jobs.manager.join(30)
    job = jobs.manager.current()
    assert job.status == "finished" and job.result["folders"] == 3 and job.result["files"] == 2

    conn = __import__("taxdocs.db", fromlist=["x"]).open_database(config.db_path())
    nasfolders.suggest_year(conn, str(root), 2026)
    repo.set_setting(conn, "nas_path", str(root))
    folders = nasfolders.selected_folders(conn, str(root))
    assert folders == ["2026"]
    assert jobs.start_nas_scan(str(root), folders=folders)
    assert jobs.manager.join(30)
    assert jobs.manager.current().result["files_new"] == 1
    # Auch ein früher erfasstes Dokument aus einem nicht ausgewählten Ordner wird nicht gelesen:
    ingest.scan_nas(conn, root, folders=["2025"])
    assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 2

    assert jobs.start_extraction("pending")
    assert jobs.manager.join(60)
    assert jobs.manager.current().result["total"] == 1
    states = {r["file_name"]: r["extraction_status"] for r in conn.execute("SELECT file_name, extraction_status FROM documents")}
    assert states == {"rechnung 2026.pdf": "done", "rechnung 2025.pdf": "pending"}

    assert jobs.start_classification("pending")
    assert jobs.manager.join(60)
    assert jobs.manager.current().result["total"] == 1

    settings.set_value(conn, nasfolders.SCOPE_SETTING, "0")                  # Beschränkung aus: alles wird gelesen
    assert jobs.start_extraction("pending")
    assert jobs.manager.join(60)
    assert jobs.manager.current().result["total"] == 1                       # das übrige Dokument
    assert {r[0] for r in conn.execute("SELECT extraction_status FROM documents")} == {"done"}
    conn.close()


def test_extraction_without_scope_is_unchanged(conn, tree):
    root, _ = tree
    ingest.scan_nas(conn, root)
    res = run_extraction(conn)
    assert res.total == 8


def test_review_queue_and_dashboard_follow_the_scope(conn, tree):
    root, _ = tree
    before = snapshot(root)
    nasfolders.read_structure(conn, str(root))
    repo.set_setting(conn, "nas_path", str(root))
    nasfolders.suggest_year(conn, str(root), 2026)
    new = add_document(conn, "neu.txt", nas_path=str(root / "2026" / "neu.txt"), classification_status="potential")
    old = add_document(conn, "alt.txt", nas_path=str(root / "2024" / "alt.txt"), classification_status="potential",
                       extraction_status="pending")
    mail = add_document(conn, "anhang.pdf", classification_status="potential")
    conn.commit()

    assert [d["id"] for d in repo.review_queue(conn, "potential", in_scope=True)] == [new, mail]
    assert repo.queue_counts(conn, in_scope=True)["potential"] == 2
    s = repo.dashboard_stats(conn, in_scope=True)
    assert (s["documents"], s["to_review"]) == (2, 2)
    assert repo.extraction_stats(conn, in_scope=True)["pending"] == 0
    # ohne Einschränkung bleibt alles sichtbar, nichts wurde gelöscht
    assert [d["id"] for d in repo.review_queue(conn, "potential")] == [new, old, mail]
    assert repo.dashboard_stats(conn)["documents"] == 3
    assert snapshot(root) == before
