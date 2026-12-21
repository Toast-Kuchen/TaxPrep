"""Streamlit-Oberfläche (Phase 1): Dashboard, Datenquellen, Dokumentenübersicht, Fehlerprotokoll."""

from __future__ import annotations

import os

import pandas as pd
import streamlit as st

from taxdocs import __version__, config, db, dialogs, ingest
from taxdocs import repository as repo

st.set_page_config(page_title="Steuerdokumente (lokal)", layout="wide")


# Streamlit führt jede Interaktion in einem eigenen Thread aus. SQLite-Verbindungen dürfen nicht
# zwischen Threads geteilt werden, daher wird pro Durchlauf eine neue Verbindung geöffnet.
conn = db.open_database(config.db_path())
conn.execute("PRAGMA busy_timeout = 30000")

# ------------------------------------------------------------------ Navigation
st.sidebar.title("Steuerdokumente")
st.sidebar.caption(f"Version {__version__} · lokal · keine Cloud")
page = st.sidebar.radio("Bereich", ["Dashboard", "Datenquellen", "Dokumente", "Fehlerprotokoll"])
st.sidebar.divider()
if st.sidebar.button("Anwendung beenden"):
    st.sidebar.success("Anwendung wird beendet. Du kannst dieses Browserfenster schließen.")
    os._exit(0)


def _pick_nas() -> None:
    p = dialogs.pick_folder()
    if p:
        st.session_state["nas_path"] = p


def _pick_mbox() -> None:
    p = dialogs.pick_mbox_file()
    if p:
        st.session_state["mbox_path"] = p


def _fmt_size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return str(n)


# ------------------------------------------------------------------ Dashboard
if page == "Dashboard":
    st.header("Dashboard")
    s = repo.dashboard_stats(conn)
    c = st.columns(3)
    c[0].metric("Erfasste Dokumente", s["documents"])
    c[1].metric("Steuerlich relevant", s["relevant"])
    c[2].metric("Noch zu prüfen", s["to_review"])
    c = st.columns(3)
    c[0].metric("Vermutlich nicht relevant", s["not_relevant"])
    c[1].metric("Erkannte Duplikate (mehrere Fundorte)", s["duplicates"])
    c[2].metric("Ohne eindeutige Immobilie", s["no_property"])
    c = st.columns(3)
    c[0].metric("Erfasste E-Mails", s["emails"])
    c[1].metric("E-Mails mit gleicher Message-ID", s["duplicate_emails"])
    c[2].metric("Fehler beim Scan", s["errors"])
    if s["documents"] == 0:
        st.info("Noch keine Dokumente erfasst. Gehe zu „Datenquellen“, um einen Scan zu starten.")
    st.caption("Klassifizierung (Phase 3) ist noch nicht aktiv: neue Dokumente gelten als „noch nicht klassifiziert“.")

# ------------------------------------------------------------------ Datenquellen
elif page == "Datenquellen":
    st.header("Datenquellen")
    st.session_state.setdefault("nas_path", repo.get_setting(conn, "nas_path"))
    st.session_state.setdefault("mbox_path", repo.get_setting(conn, "mbox_path"))
    st.warning("Während ein Scan läuft, bitte nichts anklicken – sonst wird der Scan unterbrochen. "
               "Bereits erfasste Dateien bleiben erhalten, ein erneuter Scan macht weiter.")

    st.subheader("NAS-Verzeichnis")
    st.text_input("Startpfad (z. B. Z:\\Dokumente)", key="nas_path")
    st.button("Ordner auswählen …", on_click=_pick_nas)
    if st.button("NAS-Scan starten", type="primary"):
        path = st.session_state["nas_path"].strip()
        if not path:
            st.error("Bitte einen Pfad angeben.")
        else:
            repo.set_setting(conn, "nas_path", path)
            status = st.empty()
            try:
                with st.spinner("Scan läuft …"):
                    res = ingest.scan_nas(conn, path, progress=lambda _s, n: status.text(f"{n} Dateien geprüft"))
                st.success(
                    f"Fertig: {res.files_seen} Dateien · neu {res.files_new} · Duplikate {res.files_duplicate} · "
                    f"unverändert {res.files_unchanged} · Fehler {res.files_error}")
            except FileNotFoundError as exc:
                st.error(str(exc))

    st.subheader("Gmail-MBOX")
    st.text_input("MBOX-Datei", key="mbox_path")
    st.button("Datei auswählen …", on_click=_pick_mbox)
    if st.button("MBOX einlesen", type="primary"):
        path = st.session_state["mbox_path"].strip()
        if not path:
            st.error("Bitte eine Datei angeben.")
        else:
            repo.set_setting(conn, "mbox_path", path)
            status = st.empty()
            try:
                with st.spinner("Import läuft …"):
                    res = ingest.import_mbox(conn, path, config.attachments_dir(),
                                             progress=lambda _s, n: status.text(f"{n} E-Mails geprüft"))
                st.success(
                    f"Fertig: {res.mails_seen} E-Mails · neu {res.mails_new} · doppelt {res.mails_duplicate} · "
                    f"Anhänge {res.files_seen} (neue Dokumente {res.files_new}, bekannt {res.files_duplicate}) · "
                    f"Fehler {res.files_error}")
            except FileNotFoundError as exc:
                st.error(str(exc))

    st.subheader("Letzte Läufe")
    runs = repo.list_scan_runs(conn)
    if runs:
        st.dataframe(pd.DataFrame(runs).drop(columns=["source_path"]))

# ------------------------------------------------------------------ Dokumente
elif page == "Dokumente":
    st.header("Dokumentenübersicht")
    c = st.columns(4)
    search = c[0].text_input("Dateiname enthält")
    ftype = c[1].selectbox("Dateityp", [""] + repo.file_types(conn))
    status_label = c[2].selectbox("Einstufung", [""] + list(repo.STATUS_LABELS.values()))
    only_dup = c[3].checkbox("Nur Duplikate")
    status = next((k for k, v in repo.STATUS_LABELS.items() if v == status_label), "")
    rows = repo.list_documents(conn, search, ftype, status, only_dup)
    st.caption(f"{len(rows)} Dokumente (max. 500 angezeigt)")
    if rows:
        df = pd.DataFrame(rows)
        df["Größe"] = df["size_bytes"].map(_fmt_size)
        df["Einstufung"] = df["classification_status"].map(repo.STATUS_LABELS)
        view = df[["id", "file_name", "file_type", "Größe", "Einstufung", "locations", "sources"]]
        view.columns = ["ID", "Dateiname", "Typ", "Größe", "Einstufung", "Fundorte", "Quellen"]
        st.dataframe(view)
        doc_id = st.selectbox("Dokument-Details", [r["id"] for r in rows],
                              format_func=lambda i: next(r["file_name"] for r in rows if r["id"] == i))
        st.subheader("Fundorte")
        for loc in repo.document_locations(conn, doc_id):
            if loc["location_type"] == "nas":
                st.write(f"**NAS** · `{loc['path']}`")
                openable = loc["path"]
            else:
                st.write(f"**E-Mail-Anhang** · „{loc['email_subject'] or '(ohne Betreff)'}“ von "
                         f"{loc['email_sender'] or '?'} ({loc['email_date'] or 'Datum unbekannt'})")
                openable = loc["stored_path"]
            if os.name == "nt" and openable and st.button("Originaldatei öffnen", key=f"open_{loc['id']}"):
                try:
                    os.startfile(openable)  # type: ignore[attr-defined]
                except OSError:
                    st.error("Datei konnte nicht geöffnet werden.")
        st.info("Vorschau, Metadaten, Einstufung und Korrekturen folgen in den Phasen 2 und 3.")

# ------------------------------------------------------------------ Fehlerprotokoll
else:
    st.header("Fehlerprotokoll")
    errors = repo.list_scan_errors(conn)
    if errors:
        st.dataframe(pd.DataFrame(errors))
    else:
        st.success("Keine Fehler protokolliert.")
