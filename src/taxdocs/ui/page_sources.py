"""Datenquellen: NAS-Scan, MBOX-Import, Texterkennung (alle als Hintergrundaufträge)."""

from __future__ import annotations

import os

import pandas as pd
import streamlit as st

from taxdocs import config, diagnostics, dialogs, jobs
from taxdocs import repository as repo
from taxdocs.extraction import ocr
from taxdocs.ui import panel_jobs


def _pick_nas() -> None:
    p = dialogs.pick_folder()
    if p:
        st.session_state["nas_path"] = p


def _pick_mbox() -> None:
    p = dialogs.pick_mbox_file()
    if p:
        st.session_state["mbox_path"] = p


def render(conn) -> None:  # noqa: ANN001
    st.header("Datenquellen")
    st.session_state.setdefault("nas_path", repo.get_setting(conn, "nas_path"))
    st.session_state.setdefault("mbox_path", repo.get_setting(conn, "mbox_path"))
    busy = jobs.manager.running()

    panel_jobs.show()
    if busy:
        st.info("Ein Auftrag läuft. Du kannst die Seite wechseln; der Auftrag läuft im Hintergrund weiter. "
                "Neue Aufträge starten erst, wenn er fertig oder abgebrochen ist.")

    st.subheader("1. NAS-Verzeichnis")
    st.text_input("Startpfad (z. B. Z:\\Dokumente)", key="nas_path")
    st.button("Ordner auswählen …", on_click=_pick_nas)
    if st.button("NAS-Scan starten", type="primary", disabled=busy):
        path = st.session_state["nas_path"].strip()
        if not path:
            st.error("Bitte einen Pfad angeben.")
        elif not os.path.isdir(path):
            st.error("Der angegebene NAS-Pfad existiert nicht oder ist kein Verzeichnis.")
        else:
            repo.set_setting(conn, "nas_path", path)
            jobs.start_nas_scan(path)
            st.rerun()

    st.subheader("2. Gmail-MBOX")
    st.text_input("MBOX-Datei", key="mbox_path")
    st.button("Datei auswählen …", on_click=_pick_mbox)
    if st.button("MBOX einlesen", type="primary", disabled=busy):
        path = st.session_state["mbox_path"].strip()
        if not path:
            st.error("Bitte eine Datei angeben.")
        elif not os.path.isfile(path):
            st.error("Die angegebene MBOX-Datei existiert nicht.")
        else:
            repo.set_setting(conn, "mbox_path", path)
            jobs.start_mbox_import(path)
            st.rerun()

    st.subheader("3. Texterkennung und Metadaten")
    stats = repo.extraction_stats(conn)
    cols = st.columns(4)
    cols[0].metric("Noch nicht gelesen", stats["pending"])
    cols[1].metric("Text erkannt", stats["done"])
    cols[2].metric("Ohne Text / nicht unterstützt", stats["empty"] + stats["unsupported"])
    cols[3].metric("Fehler / OCR fehlte", stats["failed"] + stats["ocr_unavailable"])
    tess = ocr.status()
    if tess["exe"]:
        st.caption(f"Texterkennung (OCR): Tesseract gefunden, Sprachen: {', '.join(tess['languages']) or '–'}.")
    else:
        st.warning("Tesseract (OCR) wurde nicht gefunden. PDFs mit Textebene, Word, Excel und Textdateien werden "
                   "trotzdem gelesen; gescannte PDFs und Bilder bleiben unter „OCR fehlte“ und können nach der "
                   "Installation erneut versucht werden.")
    modules_missing = bool(diagnostics.missing(deep=True))
    if modules_missing:
        st.warning("Lesen ist gesperrt, solange Python-Module fehlen (siehe Hinweis oben). Sonst würden alle Dokumente "
                   "als „Lesefehler“ markiert.")
    c = st.columns(3)
    if c[0].button("Offene Dokumente lesen", type="primary",
                   disabled=busy or modules_missing or stats["pending"] == 0):
        jobs.start_extraction("pending")
        st.rerun()
    if c[1].button("Fehlgeschlagene erneut versuchen",
                   disabled=busy or modules_missing or stats["failed"] + stats["ocr_unavailable"] == 0):
        jobs.start_extraction("retry")
        st.rerun()
    with c[2].popover("Alle neu lesen"):
        st.write("Liest jedes Dokument noch einmal. Manuelle Korrekturen bleiben erhalten.")
        if st.button("Ja, alle neu lesen", disabled=busy or modules_missing):
            jobs.start_extraction("all")
            st.rerun()
    st.caption(f"Temporäre OCR-Dateien liegen nur kurz in `{config.tmp_dir()}` und werden danach gelöscht.")

    st.subheader("4. Klassifizierung")
    from taxdocs.classification import engine

    n_pending = len(engine.pending_ids(conn, "pending"))
    st.caption("Stuft gelesene Dokumente regelbasiert ein (Kategorie, Immobilie, Steuerjahr). Regeln, Schwellenwerte und "
               "Immobilien findest du unter „Regeln“ und „Immobilien“.")
    if st.button(f"Noch nicht eingestufte Dokumente einstufen ({n_pending})", type="primary",
                 disabled=busy or n_pending == 0, key="src_cls_start"):
        jobs.start_classification("pending")
        st.rerun()

    st.subheader("Letzte Läufe")
    runs = repo.list_scan_runs(conn)
    if runs:
        st.dataframe(pd.DataFrame(runs).drop(columns=["source_path"]))
    pruns = repo.list_processing_runs(conn)
    if pruns:
        st.dataframe(pd.DataFrame(pruns))
