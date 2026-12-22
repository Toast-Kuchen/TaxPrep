"""Gemeinsamer Bereich „Einstufung“: Vorschlag, Hinweise, Korrektur, Historie. Wird in der Dokumentenansicht und in
der Prüfwarteschlange verwendet."""

from __future__ import annotations

import json

import pandas as pd
import streamlit as st

from taxdocs import repository as repo
from taxdocs.classification import manual as man
from taxdocs.classification.flags import FLAG_LABELS, parse_flags
from taxdocs.classification.properties import list_properties

EXTRA_ROWS = 1
MAX_ROWS = 8
NONE = "–"


def _flash(key: str, kind: str, text: str) -> None:
    st.session_state[f"flash_{key}"] = (kind, text)


def _show_flash(key: str) -> None:
    item = st.session_state.pop(f"flash_{key}", None)
    if item:
        getattr(st, item[0])(item[1])


def _assignment_table(rows: list[dict]) -> None:
    if not rows:
        st.caption("Keine Zuordnung vorhanden.")
        return
    st.dataframe(pd.DataFrame({
        "Jahr": [r["tax_year"] if r["tax_year"] is not None else "offen" for r in rows],
        "Kategorie": [r["category_name"] or "" for r in rows],
        "Immobilie": [r["property_name"] or "" for r in rows],
        "Herkunft": [man.SOURCE_LABELS.get(r["source"], r["source"]) for r in rows],
        "Sicherheit Kategorie": [f"{r['category_confidence']:.0%}" if r["category_confidence"] is not None else ""
                                 for r in rows],
        "Sicherheit Immobilie": [f"{r['property_confidence']:.0%}" if r["property_confidence"] is not None else ""
                                 for r in rows],
    }), hide_index=True)


def _history(conn, doc_id: int) -> None:  # noqa: ANN001
    hist = man.history(conn, doc_id)
    if not hist:
        st.caption("Noch keine Einträge.")
        return
    st.dataframe(pd.DataFrame({
        "Zeitpunkt": [h["created_at"] for h in hist],
        "Quelle": [man.SOURCE_LABELS.get(h["source"], h["source"]) for h in hist],
        "Einstufung": [repo.STATUS_LABELS.get(h["status"], h["status"]) for h in hist],
        "Kategorie": [h["category_name"] or "" for h in hist],
        "Regel": [h["rule_name"] or "" for h in hist],
        "Sicherheit": [f"{h['confidence']:.0%}" if h["confidence"] is not None else "" for h in hist],
        "Begründung": [h["reason"] or "" for h in hist],
    }), hide_index=True)
    latest_auto = next((h for h in hist if h["source"] == "auto" and h["details_json"]), None)
    if latest_auto:
        det = json.loads(latest_auto["details_json"])
        with st.expander("Treffer der letzten automatischen Einstufung"):
            for h in det.get("hits", []):
                st.write(f"• **{h['rule']}** ({h['scope']}): „{h['matched']}“ · Gewicht {h['effective']:.2f}")
            for h in det.get("negative", []):
                st.write(f"• Gegenindiz **{h['rule']}** ({h['scope']}): „{h['matched']}“ · {h['effective']:.2f}")
            prop = det.get("property") or {}
            if prop.get("candidates"):
                names = {p_["id"]: p_["name"] for p_ in list_properties(conn)}
                st.write("Immobilien-Kandidaten: " + "; ".join(
                    f"{names.get(c['id'], '?')} ({c['confidence']:.0%}: {', '.join(c['evidence'])})"
                    for c in prop["candidates"]))
            year = det.get("year") or {}
            if year.get("basis") or year.get("suggestion"):
                st.write(f"Jahr: {year.get('years') or 'offen'} (Grundlage: {year.get('basis') or '–'}"
                         + (f", Vorschlag aus Dokumentdatum: {year['suggestion']}" if year.get("suggestion") else "")
                         + ")")


def render(conn, doc_id: int, key: str) -> bool:  # noqa: ANN001
    """Zeigt Einstufung und Korrekturformular. Gibt True zurück, wenn gespeichert wurde (Seite ist dann neu zu laden)."""
    doc = repo.get_document(conn, doc_id)
    if doc is None:
        return False
    rows = man.get_assignments(conn, doc_id)
    cats = repo.list_categories(conn)
    props = list_properties(conn, only_active=True)
    cat_names = {c["id"]: f"{'Vermietung' if c['area'] == 'vermietung' else 'Einkommensteuer'} · {c['name']}" for c in cats}
    prop_names = {p["id"]: p["name"] for p in props}
    for r in rows:      # auch inaktive/bekannte Immobilien sollen auswählbar bleiben
        if r["property_id"] and r["property_id"] not in prop_names:
            prop_names[r["property_id"]] = r["property_name"] or "?"

    _show_flash(key)
    reviewed = bool(doc["manually_reviewed"])
    st.markdown(f"**Einstufung:** {repo.STATUS_LABELS.get(doc['classification_status'], '')}"
                + (" · **manuell geprüft**" if reviewed else " · vorläufig (automatisch)"))
    flags = parse_flags(doc.get("review_flags"))
    for f in flags:
        st.caption(f"⚠ {FLAG_LABELS.get(f, f)}")
    for hint in sorted({r["review_hint"] for r in rows if r["review_hint"]}):
        st.info(hint)
    _assignment_table(rows)

    saved = False
    c = st.columns(3)
    if c[0].button("Vorschlag übernehmen", key=f"accept_{key}", disabled=not rows):
        man.accept_suggestion(conn, doc_id)
        _flash(key, "success", "Als relevant bestätigt.")
        saved = True
    if c[1].button("Als nicht relevant markieren", key=f"notrel_{key}"):
        man.mark_not_relevant(conn, doc_id)
        _flash(key, "success", "Als nicht relevant markiert (jederzeit änderbar).")
        saved = True
    if c[2].button("Auf automatische Einstufung zurücksetzen", key=f"reset_{key}", disabled=not reviewed):
        man.reset_to_auto(conn, doc_id)
        _flash(key, "success", "Zurückgesetzt und neu eingestuft.")
        saved = True

    with st.expander("Zuordnung korrigieren", expanded=False), st.form(f"assign_form_{key}"):
        status = st.selectbox("Einstufung", ["relevant", "potential", "not_relevant"],
                              index=["relevant", "potential", "not_relevant"].index(
                                  doc["classification_status"] if doc["classification_status"] in
                                  ("relevant", "potential", "not_relevant") else "potential"),
                              format_func=lambda s: repo.STATUS_LABELS[s], key=f"st_{key}")
        st.caption("Pro Zeile eine Zuordnung. Ein Dokument kann mehreren Jahren, Kategorien oder Immobilien "
                   "zugeordnet werden. Leere Kategorie = Zeile wird ignoriert; leeres Jahr = offen.")
        n = min(len(rows) + EXTRA_ROWS, MAX_ROWS)
        inputs = []
        for i in range(n):
            r = rows[i] if i < len(rows) else None
            cols = st.columns([3, 1, 2])
            cat_ids = [None, *cat_names]
            cat = cols[0].selectbox("Kategorie", cat_ids, key=f"cat_{key}_{i}", label_visibility="collapsed",
                                    index=cat_ids.index(r["category_id"]) if r and r["category_id"] in cat_names else 0,
                                    format_func=lambda c_: cat_names.get(c_, NONE))
            year = cols[1].text_input("Jahr", value=str(r["tax_year"]) if r and r["tax_year"] else "",
                                      key=f"year_{key}_{i}", label_visibility="collapsed", placeholder="Jahr")
            prop_ids = [None, *prop_names]
            prop = cols[2].selectbox("Immobilie", prop_ids, key=f"prop_{key}_{i}", label_visibility="collapsed",
                                     index=prop_ids.index(r["property_id"]) if r and r["property_id"] in prop_names else 0,
                                     format_func=lambda p_: prop_names.get(p_, "ohne Immobilie"))
            inputs.append((cat, year, prop))
        comment = st.text_area("Interner Kommentar (nie im Steuerexport)", value=doc.get("internal_comment") or "",
                               key=f"comment_{key}")
        submitted = st.form_submit_button("Speichern", type="primary")
    if submitted:
        try:
            new_rows = [{"category_id": c_, "tax_year": y.strip() or None, "property_id": p_}
                        for c_, y, p_ in inputs if c_ is not None]
            man.save_manual(conn, doc_id, status, new_rows, comment=comment)
            _flash(key, "success", "Gespeichert. Das Dokument gilt jetzt als manuell geprüft.")
            saved = True
        except man.ManualError as exc:
            st.error(str(exc))
    with st.expander("Historie und Begründung"):
        _history(conn, doc_id)
    return saved
