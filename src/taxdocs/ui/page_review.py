"""Manuelle Prüfung: Warteschlangen, einzeln abarbeiten, Sammelaktionen."""

from __future__ import annotations

import streamlit as st

from taxdocs import nasfolders
from taxdocs import repository as repo
from taxdocs.classification import manual as man
from taxdocs.classification.properties import list_properties
from taxdocs.preview import build_preview
from taxdocs.ui import assign_editor
from taxdocs.ui.common import fmt_date


def _bulk(conn, queue: list[dict]) -> None:  # noqa: ANN001
    st.subheader("Sammelaktionen")
    st.caption("Wirken nur auf die ausgewählten Dokumente. Jede Sammelaktion gilt als manuelle Prüfung.")
    picked = st.multiselect("Dokumente auswählen", [q["id"] for q in queue], key="bulk_ids",
                            format_func=lambda i: next(f"{q['file_name']} (#{q['id']})" for q in queue if q["id"] == i))
    if st.checkbox("Alle angezeigten auswählen", key="bulk_all"):
        picked = [q["id"] for q in queue]
    if not picked:
        return
    c = st.columns(2)
    if c[0].button(f"{len(picked)} Vorschläge als relevant übernehmen", key="bulk_accept"):
        ok, skipped = man.bulk_accept(conn, picked)
        st.session_state["flash_review"] = ("success", f"{ok} übernommen, {skipped} ohne Vorschlag übersprungen.")
        st.rerun()
    if c[1].button(f"{len(picked)} als nicht relevant markieren", key="bulk_notrel"):
        n = man.bulk_mark_not_relevant(conn, picked)
        st.session_state["flash_review"] = ("success", f"{n} als nicht relevant markiert.")
        st.rerun()
    c = st.columns([2, 1, 1, 1])
    props = {p["id"]: p["name"] for p in list_properties(conn, only_active=True)}
    pid = c[0].selectbox("Immobilie setzen", [None, *props], key="bulk_prop",
                         format_func=lambda i: props.get(i, "– wählen –"))
    if c[1].button("Immobilie setzen", key="bulk_set_prop", disabled=pid is None):
        ok, skipped = man.bulk_set_property(conn, picked, pid)
        st.session_state["flash_review"] = ("success", f"Immobilie bei {ok} gesetzt, {skipped} ohne "
                                            "Vermietungs-Kategorie übersprungen.")
        st.rerun()
    year_txt = c[2].text_input("Steuerjahr", key="bulk_year", placeholder="z. B. 2024")
    if c[3].button("Jahr setzen", key="bulk_set_year", disabled=not year_txt.strip()):
        try:
            year = int(year_txt)
            if not 1980 <= year <= 2060:
                raise ValueError
        except ValueError:
            st.error("Bitte ein vierstelliges Jahr eingeben.")
        else:
            ok, skipped = man.bulk_set_year(conn, picked, year)
            st.session_state["flash_review"] = ("success", f"Jahr bei {ok} gesetzt, {skipped} ohne Zuordnung übersprungen.")
            st.rerun()


def render(conn) -> None:  # noqa: ANN001
    st.header("Manuelle Prüfung")
    flash = st.session_state.pop("flash_review", None)
    if flash:
        getattr(st, flash[0])(flash[1])
    in_scope = nasfolders.scope_root(conn) is not None
    if in_scope:
        st.caption("Ordnerauswahl aktiv: nur Dokumente aus ausgewählten NAS-Ordnern und E-Mail-Anhänge. "
                   "Abschalten unter „Datenquellen“.")
    counts = repo.queue_counts(conn, in_scope=in_scope)
    if not any(counts.values()):
        st.info("Nichts zu prüfen. Starte unter „Datenquellen“ die Klassifizierung, sobald Dokumente gelesen sind.")
        return
    kinds = list(repo.QUEUE_KINDS)
    kind = st.selectbox("Warteschlange", kinds, key="queue_kind",
                        format_func=lambda k: f"{repo.QUEUE_KINDS[k]} ({counts[k]})")
    queue = repo.review_queue(conn, kind, in_scope=in_scope)
    if not queue:
        st.success("In dieser Warteschlange ist alles geprüft.")
        return
    st.caption(f"{counts[kind]} offen · es werden höchstens {len(queue)} angezeigt. Manuell geprüfte Dokumente "
               "verlassen die Warteschlange und werden von automatischen Läufen nie mehr verändert.")
    idx = int(st.session_state.get("queue_idx", 0))
    if st.session_state.get("queue_idx_kind") != kind:
        idx = 0
        st.session_state["queue_idx_kind"] = kind
    idx = max(0, min(idx, len(queue) - 1))
    st.session_state["queue_idx"] = idx

    doc = queue[idx]
    nav = st.columns([1, 1, 4])
    if nav[0].button("← Zurück", disabled=idx == 0, key="queue_prev"):
        st.session_state["queue_idx"] = idx - 1
        st.rerun()
    if nav[1].button("Überspringen →", disabled=idx >= len(queue) - 1, key="queue_next"):
        st.session_state["queue_idx"] = idx + 1
        st.rerun()
    nav[2].markdown(f"**{doc['file_name']}** · Dokument {idx + 1} von {len(queue)} · "
                    f"{fmt_date(doc['document_date']) or 'ohne Datum'}"
                    + (f" · {doc['issuer']}" if doc["issuer"] else ""))

    left, right = st.columns([1, 1])
    with left:
        pv = build_preview(conn, doc["id"], 1)
        if pv.image:
            st.image(pv.image)
        elif pv.text:
            st.text(pv.text[:3000])
        elif pv.message:
            st.info(pv.message)
    with right:
        if assign_editor.render(conn, doc["id"], key=f"q{doc['id']}"):
            st.rerun()
    st.divider()
    _bulk(conn, queue)
