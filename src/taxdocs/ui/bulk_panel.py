"""Sammelaktionen für viele Dokumente auf einmal (Dokumentenübersicht).

Jede Sammelaktion gilt als manuelle Prüfung; der Stand vorher bleibt in der Historie des Dokuments. Bei vielen
Dokumenten (oder „alle in der Liste“) muss die Anzahl ausdrücklich bestätigt werden."""

from __future__ import annotations

import streamlit as st

from taxdocs import repository as repo
from taxdocs.classification import manual as man
from taxdocs.classification.properties import list_properties

CONFIRM_ABOVE = 25          # ab so vielen Dokumenten ist eine Bestätigung nötig


def _done(text: str) -> bool:
    st.session_state["flash_docs"] = ("success", text)
    st.session_state["doc_table_gen"] = int(st.session_state.get("doc_table_gen", 0)) + 1     # Auswahl zurücksetzen
    st.toast(text)
    return True


def render(conn, picked: list[int], all_ids: list[int], key: str = "bulk") -> bool:  # noqa: ANN001
    """Gibt True zurück, wenn Dokumente geändert wurden (die Seite ist dann neu zu laden)."""
    scopes = ["picked", "all"] if picked else ["all"]
    # Eigener Schlüssel je nach Auswahl: sobald Zeilen markiert werden, steht die Voreinstellung auf „ausgewählte“
    # und nicht auf dem früher gewählten „alle in der Liste“. Die Beschriftungen sind absichtlich fest (ohne Zahlen):
    # Ändert sich die Beschriftung einer Option, verliert der Browser die Auswahl des Feldes.
    scope = st.radio("Anwenden auf", scopes, horizontal=True, key=f"{key}_scope_{'p' if picked else 'a'}",
                     format_func=lambda s: "die ausgewählten Dokumente" if s == "picked" else "alle Dokumente der Liste")
    ids = picked if scope == "picked" and picked else all_ids
    n = len(ids)
    if n == 0:
        return False
    st.caption(f"Betrifft {n} Dokumente.")
    allowed = True
    if scope == "all" or n > CONFIRM_ABOVE:
        allowed = st.checkbox(f"Ja, ich möchte {n} Dokumente ändern", key=f"{key}_confirm_{scope}_{n}")
        if not allowed:
            st.caption("Ohne Bestätigung bleibt alles unverändert. Der Stand vorher steht in der Historie jedes "
                       "Dokuments; „Auf automatische Einstufung zurücksetzen“ macht die Sammelaktion rückgängig.")
    changed = False

    c = st.columns(3)
    if c[0].button("Vorschläge als relevant übernehmen", key=f"{key}_accept", disabled=not allowed):
        with st.spinner("Wird gespeichert …"):
            ok, skipped = man.bulk_accept(conn, ids)
        changed = _done(f"{ok} Vorschläge übernommen, {skipped} ohne Vorschlag übersprungen.")
    if c[1].button("Als nicht relevant markieren", key=f"{key}_notrel", disabled=not allowed):
        with st.spinner("Wird gespeichert …"):
            done = man.bulk_mark_not_relevant(conn, ids)
        changed = _done(f"{done} Dokumente als nicht relevant markiert (jederzeit änderbar).")
    if c[2].button("Auf automatische Einstufung zurücksetzen", key=f"{key}_reset", disabled=not allowed):
        with st.spinner("Wird neu eingestuft …"):
            done = man.bulk_reset_to_auto(conn, ids)
        changed = _done(f"{done} Dokumente zurückgesetzt und automatisch neu eingestuft.")

    cats = repo.list_categories(conn)
    cat_names = {c_["id"]: f"{'Vermietung' if c_['area'] == 'vermietung' else 'Einkommensteuer'} · {c_['name']}"
                 for c_ in cats}
    props = {p["id"]: p["name"] for p in list_properties(conn, only_active=True)}
    with st.form(f"{key}_assign_form"):
        st.markdown("**Einer Steuerkategorie zuordnen**")
        r1 = st.columns([2, 3])
        status = r1[0].selectbox("Einstufung", ["relevant", "potential"], key=f"{key}_status",
                                 format_func=lambda s: repo.STATUS_LABELS[s])
        cat = r1[1].selectbox("Kategorie", list(cat_names), index=None, placeholder="– bitte wählen –",
                              key=f"{key}_cat", format_func=lambda i: cat_names[i])
        r2 = st.columns([1, 2, 2])
        year = r2[0].text_input("Steuerjahr", key=f"{key}_year", placeholder="leer = offen")
        prop = r2[1].selectbox("Immobilie", list(props), index=None, placeholder="ohne Immobilie",
                               key=f"{key}_prop", format_func=lambda i: props[i])
        mode = r2[2].radio("Bisherige Zuordnungen", ["replace", "add"], horizontal=True, key=f"{key}_mode",
                           format_func=lambda m: "ersetzen" if m == "replace" else "ergänzen")
        submitted = st.form_submit_button(f"{n} Dokumente zuordnen", type="primary", disabled=not allowed)
    if submitted:
        try:
            with st.spinner("Wird gespeichert …"):
                ok, skipped = man.bulk_assign(conn, ids, status, cat, year.strip() or None, prop, mode)
            changed = _done(f"{ok} Dokumente zugeordnet" + (f", {skipped} übersprungen." if skipped else "."))
        except man.ManualError as exc:
            st.error(str(exc))

    with st.expander("Nur Steuerjahr oder Immobilie setzen (bestehende Kategorien bleiben)"):
        c = st.columns([2, 1, 1, 1])
        pid = c[0].selectbox("Immobilie setzen", list(props), index=None, placeholder="– wählen –",
                             key=f"{key}_set_prop_sel", format_func=lambda i: props[i])
        if c[1].button("Immobilie setzen", key=f"{key}_set_prop", disabled=pid is None or not allowed):
            ok, skipped = man.bulk_set_property(conn, ids, pid)
            changed = _done(f"Immobilie bei {ok} gesetzt, {skipped} ohne Vermietungs-Kategorie übersprungen.")
        year_txt = c[2].text_input("Steuerjahr", key=f"{key}_set_year_txt", placeholder="z. B. 2024")
        if c[3].button("Jahr setzen", key=f"{key}_set_year", disabled=not year_txt.strip() or not allowed):
            try:
                y = int(year_txt)
                if not 1980 <= y <= 2060:
                    raise ValueError
            except ValueError:
                st.error("Bitte ein vierstelliges Jahr eingeben.")
            else:
                ok, skipped = man.bulk_set_year(conn, ids, y)
                changed = _done(f"Jahr bei {ok} gesetzt, {skipped} ohne Zuordnung übersprungen.")
    return changed
