"""Prüfung der Python-Module (Ursache „PDFs werden nicht gelesen“ bei veralteter Laufzeit)."""

import importlib.util

from taxdocs import diagnostics


def test_all_required_modules_present_in_test_environment():
    assert diagnostics.missing(deep=True) == []
    assert {m["package"] for m in diagnostics.check_modules()} == {
        "streamlit", "pandas", "pillow", "pymupdf", "python-docx", "openpyxl"}
    assert all(m["version"] for m in diagnostics.check_modules())


def test_requirements_file_lists_every_required_package():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text(encoding="utf-8").lower()
    for _module, package, _purpose in diagnostics.REQUIRED:
        assert package in text, package


def test_missing_module_is_detected_and_reported_via_exit_code(monkeypatch, capsys):
    real = importlib.util.find_spec
    monkeypatch.setattr(importlib.util, "find_spec", lambda name, *a, **k: None if name == "pymupdf" else real(name, *a, **k))
    miss = diagnostics.missing()
    assert [m["package"] for m in miss] == ["pymupdf"] and miss[0]["error"] == "nicht installiert"
    assert diagnostics.main(["--quiet"]) == 1
    assert capsys.readouterr().out == ""                      # --quiet: keine Ausgabe, nur Rückgabewert
    assert diagnostics.main([]) == 1
    assert "FEHLT" in capsys.readouterr().out


def test_broken_install_is_found_by_deep_check(monkeypatch):
    import importlib

    real = importlib.import_module

    def broken(name, *a, **k):
        if name == "pymupdf":
            raise ImportError("DLL load failed")
        return real(name, *a, **k)

    monkeypatch.setattr(importlib, "import_module", broken)
    assert [m["package"] for m in diagnostics.missing(deep=True)] == ["pymupdf"]
    assert diagnostics.missing(deep=False) == []               # schnelle Prüfung sieht nur das Vorhandensein


def test_ok_exit_code_zero():
    assert diagnostics.main(["--quiet"]) == 0


def test_too_old_streamlit_is_reported_like_a_missing_module(monkeypatch):
    real = diagnostics._version
    monkeypatch.setattr(diagnostics, "_version", lambda pkg: "1.48.1" if pkg == "streamlit" else real(pkg))
    old = diagnostics.missing()
    assert [m["package"] for m in old] == ["streamlit"] and "zu alt" in old[0]["error"] and "1.49" in old[0]["error"]
    assert diagnostics.main(["--quiet"]) == 1                  # die Startdatei installiert daraufhin aus requirements.txt
    monkeypatch.setattr(diagnostics, "_version", lambda pkg: "1.49.0" if pkg == "streamlit" else real(pkg))
    assert diagnostics.missing() == []
    monkeypatch.setattr(diagnostics, "_version", lambda pkg: "1.100.2.dev0" if pkg == "streamlit" else real(pkg))
    assert diagnostics.missing() == []                         # zweistellige und Entwicklungsversionen


def test_requirements_demand_the_streamlit_version_the_documents_page_needs():
    from pathlib import Path

    text = (Path(__file__).resolve().parents[1] / "requirements.txt").read_text(encoding="utf-8")
    assert "streamlit>=1.49" in text
