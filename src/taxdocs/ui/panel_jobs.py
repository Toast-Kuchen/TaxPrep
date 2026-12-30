"""Fortschrittsanzeige und Abbruch für Hintergrundaufträge."""

from __future__ import annotations

import streamlit as st

from taxdocs.jobs import Job, manager


def result_text(job: Job) -> str:
    r, kind = job.result, job.result.get("kind")
    if kind == "nas":
        return (f"Fertig: {r['files_seen']} Dateien · neu {r['files_new']} · Duplikate {r['files_duplicate']} · "
                f"unverändert {r['files_unchanged']} · Fehler {r['files_error']}")
    if kind == "folders":
        return (f"Fertig: {r['folders']} Ordner mit {r['files']} Dateien gelesen · neu {r['new_folders']} · "
                f"nicht mehr vorhanden {r['removed_folders']} · Lesefehler {r['errors']}")
    if kind == "mbox":
        return (f"Fertig: {r['mails_seen']} E-Mails · neu {r['mails_new']} · doppelt {r['mails_duplicate']} · "
                f"Anhänge {r['files_seen']} (neue Dokumente {r['files_new']}, bekannt {r['files_duplicate']}) · "
                f"Fehler {r['files_error']}")
    if kind == "extract":
        return (f"Fertig: {r['done']} von {r['total']} Dokumenten gelesen · Text erkannt {r['ok']} · "
                f"ohne Text {r['empty']} · nicht unterstützt {r['unsupported']} · OCR fehlte {r['ocr_unavailable']} · "
                f"Logos/Mailbilder übersprungen {r['skipped']} · Fehler {r['failed']}")
    if kind == "classify":
        return (f"Fertig: {r['done']} von {r['total']} Dokumenten eingestuft · relevant {r['relevant']} · "
                f"zu prüfen {r['potential']} · vermutlich nicht relevant {r['not_relevant']} · "
                f"unverändert (manuell geprüft) {r['skipped_manual']} · Fehler {r['failed']}")
    return "Fertig."


def _render() -> None:
    job = manager.current()
    if job is None:
        return
    if job.status == "running":
        total = job.total
        st.progress(min(job.done / total, 1.0) if total else 0.0,
                    text=f"{job.label}: {job.message or 'läuft …'}" + (f" ({job.done} von {total})" if total else ""))
        if st.button("Abbrechen", key="job_cancel"):
            manager.cancel()
        st.session_state["_job_was_running"] = True
        return
    if st.session_state.pop("_job_was_running", False):
        st.rerun()                      # Seite einmal komplett neu zeichnen (Zahlen, Tabellen)
    if job.status == "finished":
        st.success(result_text(job))
    elif job.status == "cancelled":
        st.warning(f"{job.label} abgebrochen. Bereits Erledigtes bleibt gespeichert; ein neuer Start macht weiter.")
    else:
        st.error(f"{job.label} fehlgeschlagen: {job.error}")
    if st.button("Meldung ausblenden", key="job_dismiss"):
        manager.dismiss()
        st.rerun()


def show() -> None:
    """Zeigt den aktuellen Auftrag; während er läuft, aktualisiert sich nur dieser Bereich."""
    st.fragment(run_every=1.5 if manager.running() else None)(_render)()
