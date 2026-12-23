"""Streamlit-Oberfläche: Einstieg und Navigation. Die Seiten liegen in ``page_*.py``."""

from __future__ import annotations

import os

import streamlit as st

from taxdocs import __version__, config, db, diagnostics, jobs
from taxdocs.ui import (
    page_dashboard,
    page_documents,
    page_errors,
    page_help,
    page_properties,
    page_review,
    page_rules,
    page_sources,
)

st.set_page_config(page_title="Steuerdokumente (lokal)", layout="wide")

# Streamlit führt jede Interaktion in einem eigenen Thread aus. SQLite-Verbindungen dürfen nicht
# zwischen Threads geteilt werden, daher wird pro Durchlauf eine neue Verbindung geöffnet.
conn = db.open_database(config.db_path())
conn.execute("PRAGMA busy_timeout = 30000")
jobs.reconcile_stale_runs(conn)

st.sidebar.title("Steuerdokumente")
st.sidebar.caption(f"Version {__version__} · lokal · keine Cloud")
PAGES = {
    "Dashboard": page_dashboard,
    "Datenquellen": page_sources,
    "Dokumente": page_documents,
    "Manuelle Prüfung": page_review,
    "Immobilien": page_properties,
    "Regeln": page_rules,
    "Fehlerprotokoll": page_errors,
    "Anleitung": page_help,
}
page = st.sidebar.radio("Bereich", list(PAGES))
st.sidebar.divider()
if st.sidebar.button("Anwendung beenden"):
    jobs.manager.cancel()
    jobs.manager.join(5)
    st.sidebar.success("Anwendung wird beendet. Du kannst dieses Browserfenster schließen.")
    os._exit(0)

missing_modules = diagnostics.missing(deep=True)
if missing_modules:
    names = ", ".join(f"{m['package']} ({m['purpose']})" for m in missing_modules)
    st.error(f"In der Laufzeitumgebung fehlen oder veralten Python-Module: {names}. Ohne sie läuft das Programm nur eingeschränkt. "
             "Bitte das Programm beenden und „Start_Steuerdokumente.bat“ erneut starten; fehlende Module werden dabei "
             "automatisch nachinstalliert bzw. aktualisiert (Internet nötig). Hilft das nicht: Ordner „runtime“ löschen und neu starten.")
PAGES[page].render(conn)
