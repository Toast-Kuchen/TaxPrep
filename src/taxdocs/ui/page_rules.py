"""Regeln, Schwellenwerte und Start der Klassifizierung."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from taxdocs import jobs, nasfolders, settings
from taxdocs import repository as repo
from taxdocs.classification import rules
from taxdocs.classification.rules import InvalidRule
from taxdocs.ui import panel_jobs

THRESHOLDS = [
    ("cls.threshold_relevant", "Ab dieser Sicherheit gilt ein Dokument als „relevant“", 0.5, 0.99),
    ("cls.threshold_potential", "Ab dieser Sicherheit gilt es als „potenziell relevant“ (darunter: nicht klassifiziert)", 0.05, 0.9),
    ("cls.margin", "Abstand zur zweitbesten Kategorie, ab dem das Ergebnis eindeutig ist", 0.0, 0.5),
    ("cls.threshold_not_relevant", "Ab dieser Stärke der Gegenindizien: „vermutlich nicht relevant“", 0.3, 0.99),
    ("cls.property_min", "Mindestsicherheit für die automatische Immobilien-Zuordnung", 0.3, 0.95),
    ("cls.property_margin", "Mindestabstand zur zweitbesten Immobilie", 0.0, 0.5),
    ("cls.year_min", "Mindestsicherheit für ein automatisch gesetztes Steuerjahr", 0.1, 0.95),
]


def _start_buttons(conn) -> None:  # noqa: ANN001
    busy = jobs.manager.running()
    from taxdocs.classification import engine

    pending = len(nasfolders.restrict_to_scope(conn, engine.pending_ids(conn, "pending")))
    c = st.columns(2)
    if c[0].button(f"Noch nicht eingestufte Dokumente einstufen ({pending})", type="primary",
                   disabled=busy or pending == 0, key="cls_start_pending"):
        jobs.start_classification("pending")
        st.rerun()
    with c[1].popover("Alle neu einstufen"):
        st.write("Stuft alle nicht manuell geprüften Dokumente mit den aktuellen Regeln neu ein. "
                 "Manuell geprüfte Dokumente bleiben unverändert; die Historie behält den bisherigen Stand.")
        if st.button("Ja, alle neu einstufen", disabled=busy, key="cls_start_all"):
            jobs.start_classification("all")
            st.rerun()


def _thresholds(conn) -> None:  # noqa: ANN001
    with st.expander("Schwellenwerte"), st.form("thresholds"):
        values = {}
        for key, label, lo, hi in THRESHOLDS:
            values[key] = st.slider(label, lo, hi, float(settings.get_float(conn, key)), 0.01, key=f"th_{key}")
        c = st.columns(2)
        save = c[0].form_submit_button("Speichern")
        reset = c[1].form_submit_button("Auf Standard zurücksetzen")
    if save:
        if values["cls.threshold_potential"] >= values["cls.threshold_relevant"]:
            st.error("Die Schwelle für „potenziell relevant“ muss unter der für „relevant“ liegen.")
        else:
            for k, v in values.items():
                settings.set_value(conn, k, v)
            st.success("Gespeichert. Gilt für den nächsten Klassifizierungslauf.")
    if reset:
        for key, *_ in THRESHOLDS:
            settings.set_value(conn, key, settings.DEFAULTS[key])
        st.rerun()


def _mail_images(conn) -> None:  # noqa: ANN001
    with st.expander("Logos und Mailbilder (automatisch erkennen)"), st.form("mail_images_form"):
        st.caption("Ein Bild gilt als Logo oder Mailbild, wenn es nur aus E-Mails stammt (nie auf dem NAS) und klein "
                   "oder im Mailtext eingebettet ist. Es bekommt keine Texterkennung und wird vorläufig als „vermutlich "
                   "nicht relevant“ eingestuft, solange sein eigener Dateiname oder Text keinen steuerlichen Hinweis "
                   "liefert. Betreff und Absender der Mail zählen für das Bild nicht. Alles bleibt korrigierbar.")
        skip = st.checkbox("Texterkennung für diese Bilder überspringen", value=settings.get_bool(conn, "mailimg.skip_ocr"),
                           key="mailimg_skip")
        auto = st.checkbox("Diese Bilder automatisch als „vermutlich nicht relevant“ einstufen",
                           value=settings.get_bool(conn, "mailimg.auto"), key="mailimg_auto")
        c = st.columns(2)
        small = c[0].number_input("Klein: bis KB", 1, 5000, settings.get_int(conn, "mailimg.small_kb"),
                              key="mailimg_small")
        inline = c[1].number_input("Im Mailtext eingebettet: bis KB", 1, 20000, settings.get_int(conn, "mailimg.inline_kb"),
                                key="mailimg_inline")
        if st.form_submit_button("Mailbild-Einstellungen speichern"):
            settings.set_value(conn, "mailimg.skip_ocr", "1" if skip else "0")
            settings.set_value(conn, "mailimg.auto", "1" if auto else "0")
            settings.set_value(conn, "mailimg.small_kb", int(small))
            settings.set_value(conn, "mailimg.inline_kb", int(inline))
            st.success("Gespeichert. Das Überspringen gilt beim nächsten Lesen, die Einstufung nach „Alle neu "
                       "einstufen“. Schon gelesene Bilder behalten ihren Text.")


def _rule_form(conn, rule: rules.Rule | None, categories: list[dict], key: str) -> None:  # noqa: ANN001
    cat_ids = [None, *[c["id"] for c in categories]]
    cat_names = {c["id"]: c["name"] for c in categories}
    with st.form(f"rule_form_{key}"):
        name = st.text_input("Name", value=rule.name if rule else "")
        c = st.columns(2)
        effect = c[0].selectbox("Wirkung", ["category", "not_relevant"],
                                index=0 if not rule or rule.effect == "category" else 1,
                                format_func=lambda e: "Spricht für eine Kategorie" if e == "category"
                                else "Spricht gegen Relevanz (Gegenindiz)")
        cat = c[1].selectbox("Kategorie", cat_ids, index=cat_ids.index(rule.category_id) if rule and rule.category_id in cat_ids else 0,
                             format_func=lambda i: cat_names.get(i, "–"))
        c = st.columns(3)
        ptype = c[0].selectbox("Art des Musters", list(rules.PATTERN_TYPES), format_func=lambda t: rules.TYPE_LABELS[t],
                               index=list(rules.PATTERN_TYPES).index(rule.ptype) if rule else 0)
        scope = c[1].selectbox("Suchen in", list(rules.SCOPES), format_func=lambda s: rules.SCOPE_LABELS[s],
                               index=list(rules.SCOPES).index(rule.scope) if rule else 0)
        weight = c[2].slider("Gewicht", 0.05, 0.99, float(rule.weight) if rule else 0.5, 0.05)
        pattern = st.text_input("Muster (mehrere Alternativen mit | trennen)", value=rule.pattern if rule else "")
        note = st.text_input("Notiz", value=(rule.note or "") if rule else "")
        enabled = st.checkbox("Aktiv", value=rule.enabled if rule else True)
        if st.form_submit_button("Regel speichern", type="primary"):
            try:
                rules.save_rule(conn, rule_id=rule.id if rule else None, name=name, category_id=cat, ptype=ptype,
                                pattern=pattern, scope=scope, weight=weight, effect=effect, note=note or None,
                                enabled=enabled)
            except InvalidRule as exc:
                st.error(str(exc))
            else:
                st.session_state["flash_rules"] = "Regel gespeichert. Für bestehende Dokumente „Alle neu einstufen“ ausführen."
                st.rerun()


def render(conn) -> None:  # noqa: ANN001
    st.header("Regeln und Klassifizierung")
    st.caption("Die Einstufung erfolgt ausschließlich durch diese Regeln – lokal, ohne KI. Jede Entscheidung wird mit "
               "Regel, Begründung, Sicherheit und Zeitpunkt festgehalten und ist manuell korrigierbar.")
    panel_jobs.show()
    rules.sync_default_rules(conn)
    msg = st.session_state.pop("flash_rules", None)
    if msg:
        st.success(msg)
    _start_buttons(conn)
    _thresholds(conn)
    _mail_images(conn)

    cats = repo.list_categories(conn)
    all_rules = rules.load_rules(conn, only_enabled=False)
    cat_filter = st.selectbox("Kategorie", [0, *[c["id"] for c in cats]], key="rule_cat_filter",
                              format_func=lambda i: "alle" if i == 0 else next(c["name"] for c in cats if c["id"] == i))
    shown = [r for r in all_rules if cat_filter in (0, r.category_id)]
    st.dataframe(pd.DataFrame({
        "ID": [r.id for r in shown], "Aktiv": ["ja" if r.enabled else "nein" for r in shown],
        "Name": [r.name for r in shown],
        "Kategorie": [next((c["name"] for c in cats if c["id"] == r.category_id), "Gegenindiz") for r in shown],
        "Suchen in": [rules.SCOPE_LABELS[r.scope] for r in shown], "Muster": [r.pattern for r in shown],
        "Gewicht": [r.weight for r in shown],
        "Herkunft": ["Standard" if r.origin == "default" else "eigene" for r in shown]}), hide_index=True)

    chosen = st.selectbox("Regel bearbeiten", [0, *[r.id for r in shown]], key="rule_pick",
                          format_func=lambda i: "– auswählen –" if i == 0 else next(r.name for r in shown if r.id == i))
    if chosen:
        rule = next(r for r in shown if r.id == chosen)
        _rule_form(conn, rule, cats, f"edit{chosen}")
        c = st.columns(3)
        if c[0].button("Deaktivieren" if rule.enabled else "Aktivieren", key=f"toggle_{chosen}"):
            rules.set_enabled(conn, chosen, not rule.enabled)
            st.rerun()
        if rule.origin == "default" and c[1].button("Auf Standard zurücksetzen", key=f"resetrule_{chosen}"):
            rules.reset_default_rule(conn, chosen)
            st.rerun()
        if rule.origin == "user" and c[2].button("Löschen", key=f"delrule_{chosen}"):
            rules.delete_rule(conn, chosen)
            st.rerun()
    with st.expander("Neue eigene Regel"):
        _rule_form(conn, None, cats, "new")
