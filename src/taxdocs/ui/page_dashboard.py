"""Dashboard."""

from __future__ import annotations

import sys

import streamlit as st

from taxdocs import __version__, config, diagnostics, nasfolders
from taxdocs import repository as repo
from taxdocs.extraction import ocr


def render(conn) -> None:  # noqa: ANN001
    st.header("Dashboard")
    in_scope = nasfolders.scope_root(conn) is not None
    s = repo.dashboard_stats(conn, in_scope=in_scope)
    total = repo.dashboard_stats(conn)["documents"] if in_scope else s["documents"]
    if in_scope:
        st.caption(f"Ordnerauswahl aktiv: Die Dokumentzahlen gelten für ausgewählte NAS-Ordner und E-Mail-Anhänge "
                   f"({s['documents']} von {total} erfassten Dokumenten). Abschalten unter „Datenquellen“.")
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
    e = repo.extraction_stats(conn, in_scope=in_scope)
    c = st.columns(3)
    c[0].metric("Noch nicht gelesen", e["pending"])
    c[1].metric("Ohne Text erkannt", e["empty"] + e["ocr_unavailable"])
    c[2].metric("Lesefehler", e["failed"])
    if total == 0:
        st.info("Noch keine Dokumente erfasst. Gehe zu „Datenquellen“, um einen Scan zu starten.")
    elif e["pending"]:
        st.info(f"{e['pending']} Dokumente sind noch nicht gelesen. Unter „Datenquellen“ die Texterkennung starten.")
    if e["pending"] == 0 and s["documents"] and s["relevant"] + s["to_review"] + s["not_relevant"] == 0:
        st.info("Die Dokumente sind noch nicht eingestuft. Unter „Datenquellen“ oder „Regeln“ die Klassifizierung starten.")
    q = repo.queue_counts(conn, in_scope=in_scope)
    if any(q[k] for k in ("potential", "abgrenzung", "open_property", "open_year")):
        st.info(f"Zu prüfen: {q['potential']} potenziell relevant · {q['abgrenzung']} mit Abgrenzungsfrage · "
                f"{q['open_property']} ohne Immobilie · {q['open_year']} ohne Steuerjahr – siehe „Manuelle Prüfung“.")
    st.caption("Alle Einstufungen sind vorläufig und dienen nur der Vorauswahl; es wird nichts ausgeschlossen.")
    with st.expander("Systemstatus (für die Fehlersuche)"):
        st.write(f"Version {__version__} · Python {sys.version.split()[0]} · Datenordner: {config.data_dir()}")
        for m in diagnostics.check_modules(deep=True):
            st.write(f"{'✅' if m['ok'] else '❌'} {m['package']} {m['version'] or ''} – {m['purpose']}"
                     + (f" ({m['error']})" if m["error"] else ""))
        tess = ocr.status()
        st.write("✅ Tesseract (OCR): " + ", ".join(tess["languages"]) if tess["exe"]
                 else "⚠ Tesseract (OCR) nicht gefunden – gescannte PDFs und Bilder können nicht gelesen werden")
