"""Dokumentenübersicht mit Filtern und Detailansicht (Vorschau, Metadaten, Text, Fundorte)."""

from __future__ import annotations

import hashlib
import json
import os

import pandas as pd
import streamlit as st

from taxdocs import nasfolders, overrides, settings
from taxdocs import repository as repo
from taxdocs.classification.properties import list_properties
from taxdocs.preview import build_preview
from taxdocs.ui import assign_editor, bulk_panel
from taxdocs.ui.common import fmt_amount, fmt_date, fmt_size, parse_iso_input

FIELD_LABELS = {
    "document_date": "Dokumentdatum", "invoice_date": "Rechnungsdatum",
    "service_period_start": "Leistungszeitraum von", "service_period_end": "Leistungszeitraum bis",
    "payment_date": "Zahlungsdatum", "issuer": "Aussteller / Absender", "recipient": "Empfänger",
    "invoice_number": "Rechnungsnummer", "amount": "Betrag", "currency": "Währung", "document_kind": "Dokumentart",
}


def _shown(field: str, value: object) -> str:
    if value is None:
        return ""
    if field in overrides.DATE_FIELDS:
        return fmt_date(str(value))
    if field == "amount":
        return f"{float(value):.2f}".replace(".", ",")
    return str(value)


def _apply_corrections(doc_id: int) -> None:
    from taxdocs import config, db

    conn = db.open_database(config.db_path())
    try:
        current = repo.get_document(conn, doc_id) or {}
        errors: list[str] = []
        for field in FIELD_LABELS:
            key = f"meta_{doc_id}_{field}"
            new = st.session_state.get(key, "")
            if new == _shown(field, current.get(field)):
                continue
            try:
                overrides.set_override(conn, doc_id, field, new)
            except overrides.InvalidValue as exc:
                errors.append(f"{FIELD_LABELS[field]}: {exc}")
        st.session_state["meta_errors"] = errors
        st.session_state["meta_saved"] = not errors
    finally:
        conn.close()


def _detail(conn, doc_id: int) -> None:  # noqa: ANN001
    doc = repo.get_document(conn, doc_id)
    if doc is None:
        return
    st.subheader(doc["file_name"])
    st.caption(f"Lesestatus: {repo.EXTRACTION_LABELS.get(doc['extraction_status'], doc['extraction_status'])}"
               + (f" · Quelle: {doc['text_source']}" if doc["text_source"] else "")
               + (f" · {doc['page_count']} Seite(n)" if doc["page_count"] else ""))
    if doc["extraction_error"]:
        st.warning(doc["extraction_error"])
    tab_prev, tab_cls, tab_meta, tab_text, tab_loc = st.tabs(
        ["Vorschau", "Einstufung", "Metadaten", "Erkannter Text", "Fundorte"])

    with tab_cls:
        if assign_editor.render(conn, doc_id, key=f"d{doc_id}"):
            st.rerun()

    with tab_prev:
        page = 1
        pv = build_preview(conn, doc_id, 1)
        if pv.kind == "pdf" and pv.pages > 1:
            page = int(st.number_input("Seite", 1, pv.pages, 1, key=f"page_{doc_id}"))
            pv = build_preview(conn, doc_id, page)
        if pv.message:
            st.info(pv.message)
        if pv.image:
            st.image(pv.image, caption=f"Seite {page} von {pv.pages}" if pv.kind == "pdf" else None)
        elif pv.text:
            st.text(pv.text)

    with tab_meta:
        prov = json.loads(doc["metadata_json"]) if doc["metadata_json"] else {}
        st.caption("Erkannt wird nur, was im Dokument, im Dateinamen oder in der E-Mail steht. "
                   "Eine Korrektur gilt als manuell und wird bei erneutem Lesen nie überschrieben.")
        with st.form(f"meta_form_{doc_id}"):
            cols = st.columns(2)
            for i, (field, label) in enumerate(FIELD_LABELS.items()):
                source = prov.get("service_period" if field.startswith("service_period") else field)
                cols[i % 2].text_input(label, value=_shown(field, doc.get(field)), key=f"meta_{doc_id}_{field}",
                                       help=f"Herkunft: {source}" if source else "nicht erkannt")
            st.form_submit_button("Korrekturen speichern", on_click=_apply_corrections, args=(doc_id,))
        for msg in st.session_state.pop("meta_errors", []):
            st.error(msg)
        if st.session_state.pop("meta_saved", False):
            st.success("Gespeichert.")
        manual = sorted(overrides.get_overrides(conn, doc_id))
        if manual:
            undo = st.selectbox("Manuelle Korrektur zurücknehmen", [""] + manual,
                                format_func=lambda f: FIELD_LABELS.get(f, f) if f else "–", key=f"undo_{doc_id}")
            if undo and st.button("Zurücknehmen", key=f"undo_btn_{doc_id}"):
                overrides.clear_override(conn, doc_id, undo)
                st.info("Der erkannte Wert kehrt beim nächsten Lesen („Alle neu lesen“) zurück.")
        if prov.get("_hinweise"):
            st.caption(f"Hinweise beim Lesen: {prov['_hinweise']}")

    with tab_text:
        text = doc["extracted_text"] or ""
        if text:
            st.text_area("Text", text[:30000], height=360, disabled=True, key=f"text_{doc_id}")
            if len(text) > 30000:
                st.caption(f"Anzeige gekürzt ({len(text)} Zeichen gespeichert).")
        else:
            st.info("Kein Text vorhanden.")

    with tab_loc:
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


def _clicked_row(state, count: int) -> int | None:  # noqa: ANN001
    """Zeilennummer der angeklickten Zelle. ``state`` ist das Ergebnis von ``st.dataframe`` oder der gespeicherte Zustand
    des vorigen Laufs; Streamlit liefert ``cells`` als Liste von [Zeile, Spalte]."""
    try:
        cells = state["selection"]["cells"]
    except (KeyError, TypeError):
        return None
    for cell in cells or []:
        try:
            row = int(cell[0])
        except (TypeError, ValueError, IndexError, KeyError):
            continue
        if 0 <= row < count:
            return row
    return None


def _highlight(view: pd.DataFrame, row: int | None):  # noqa: ANN202
    """Die angeklickte Zeile farbig hinterlegen (nur diese Zeile wird formatiert, deshalb auch bei 5000 Zeilen schnell)."""
    if row is None:
        return view
    try:
        return view.style.set_properties(subset=pd.IndexSlice[[row], :], **{"background-color": "#fff3c4"})
    except ImportError:             # Styler braucht jinja2; ohne bleibt es bei der Zellmarkierung
        return view


NO_LOCATION_LABEL = "kein Fundort"


def _source_label(sources: object, inline: object) -> str:
    """Text der Spalte „Quelle“. Fehlende Werte kommen aus pandas als ``None`` oder als ``NaN`` (float): Ein Dokument
    ohne Fundort (z. B. nachdem sich der Inhalt einer Datei im NAS geändert hat) hat keine Quelle."""
    kinds = set(sources.split(",")) if isinstance(sources, str) else set()
    parts = []
    if "nas" in kinds:
        parts.append("NAS")
    if "email_attachment" in kinds:
        parts.append("E-Mail (eingebettet)" if inline == 1 else "E-Mail")
    return " + ".join(parts) if parts else NO_LOCATION_LABEL


def render(conn) -> None:  # noqa: ANN001
    st.header("Dokumentenübersicht")
    flash = st.session_state.pop("flash_docs", None)
    if flash:
        getattr(st, flash[0])(flash[1])
    c = st.columns(5)
    search = c[0].text_input("Dateiname oder Pfad enthält")
    source = c[1].selectbox("Quelle", list(repo.SOURCE_LABELS), format_func=repo.SOURCE_LABELS.get, key="doc_source")
    ftype = c[2].selectbox("Dateityp", [""] + repo.file_types(conn))
    kinds = repo.document_kinds(conn)
    kind = c[3].selectbox("Dokumentart", [""] + kinds, format_func=lambda k: repo.KIND_LABELS.get(k, k) if k else "alle")
    status_label = c[4].selectbox("Einstufung", [""] + list(repo.STATUS_LABELS.values()))
    c = st.columns(4)
    ex_label = c[0].selectbox("Lesestatus", [""] + list(repo.EXTRACTION_LABELS.values()))
    d_from = c[1].text_input("Dokumentdatum ab", placeholder="TT.MM.JJJJ")
    d_to = c[2].text_input("Dokumentdatum bis", placeholder="TT.MM.JJJJ")
    only_dup = c[3].checkbox("Nur Duplikate")
    in_scope = False
    if nasfolders.scope_root(conn) is not None:
        in_scope = st.selectbox(
            "Ordnerauswahl (Datenquellen)", [True, False], key="doc_scope",
            format_func=lambda v: "nur ausgewählte NAS-Ordner und E-Mail-Anhänge" if v else "alle erfassten Dokumente")
    with st.expander("Weitere Filter: Steuerjahr, Kategorie, Immobilie, Prüfstatus, Zahlungsdatum"):
        c = st.columns(4)
        years = repo.tax_year_options(conn)
        year = c[0].selectbox("Steuerjahr", [None, *years], format_func=lambda y: "alle" if y is None else str(y))
        cats = repo.list_categories(conn)
        cat = c[1].selectbox("Kategorie", [None, *[x["id"] for x in cats]],
                             format_func=lambda i: "alle" if i is None else next(x["name"] for x in cats if x["id"] == i))
        plist = list_properties(conn)
        prop = c[2].selectbox("Immobilie", [None, *[x["id"] for x in plist]],
                              format_func=lambda i: "alle" if i is None else next(x["name"] for x in plist if x["id"] == i))
        rev_label = c[3].selectbox("Prüfstatus", ["alle", "manuell geprüft", "noch nicht geprüft"])
        c = st.columns(4)
        p_from = c[0].text_input("Zahlungsdatum ab", placeholder="TT.MM.JJJJ")
        p_to = c[1].text_input("Zahlungsdatum bis", placeholder="TT.MM.JJJJ")
        no_year = c[2].checkbox("Nur ohne Steuerjahr")
        no_prop = c[3].checkbox("Nur mit offener Immobilie")
    with st.expander("Logos und Mailbilder aussortieren"):
        st.caption("Zeigt Bilder (PNG, JPG, GIF …), die nur aus E-Mails stammen und nicht größer sind als angegeben. "
                   "Gleiche Bilder sind schon zu **einem** Dokument zusammengefasst und erscheinen nur einmal. "
                   "Liste kurz prüfen, dann unter „Sammelaktionen“ → „Anwenden auf alle … der Liste“ → "
                   "„Als nicht relevant markieren“. Nichts wird gelöscht; die Einstufung ist jederzeit änderbar.")
        c = st.columns([2, 1, 2])
        only_imgs = c[0].checkbox("Nur mögliche Logos und Mailbilder zeigen", key="mail_images")
        max_kb = int(c[1].number_input("bis KB", 1, 5000, settings.get_int(conn, "mailimg.small_kb"),
                                       key="mail_images_kb"))
        only_inline = c[2].checkbox("nur im Mailtext eingebettete", key="mail_inline")
    flt = repo.DocumentFilter(
        mail_images_max_kb=max_kb if only_imgs else None, only_inline=only_inline and only_imgs,
        tax_year=year, category_id=cat, property_id=prop, only_without_year=no_year, only_without_property=no_prop,
        reviewed={"alle": None, "manuell geprüft": True, "noch nicht geprüft": False}[rev_label],
        payment_from=parse_iso_input(p_from), payment_to=parse_iso_input(p_to),
        in_scope=in_scope, search=search, source=source, file_type=ftype, document_kind=kind, only_duplicates=only_dup,
        status=next((k for k, v in repo.STATUS_LABELS.items() if v == status_label), ""),
        extraction_status=next((k for k, v in repo.EXTRACTION_LABELS.items() if v == ex_label), ""),
        date_from=parse_iso_input(d_from), date_to=parse_iso_input(d_to))
    for label, raw in (("Dokumentdatum ab", d_from), ("Dokumentdatum bis", d_to), ("Zahlungsdatum ab", p_from),
                       ("Zahlungsdatum bis", p_to)):
        if raw.strip() and not parse_iso_input(raw):
            st.warning(f"{label}: Datum nicht verständlich (erwartet TT.MM.JJJJ).")

    rows = repo.list_documents(conn, flt)
    ids = [r["id"] for r in rows]
    st.caption(f"{len(rows)} Dokumente")
    counts = repo.source_counts(conn)
    st.caption(f"Im gesamten Bestand: {counts['only_nas']} nur im NAS, {counts['only_email']} nur als E-Mail-Anhang, "
               f"{counts['both']} an beiden Orten. Die Spalte „Quelle“ zeigt es je Dokument.")
    if not rows:
        return
    df = pd.DataFrame(rows)
    view = pd.DataFrame({
        "ID": df["id"], "Dateiname": df["file_name"], "Typ": df["file_type"],
        "Quelle": [_source_label(s_, i_) for s_, i_ in zip(df["sources"], df["inline"], strict=True)],
        "Art": df["document_kind"].map(lambda k: repo.KIND_LABELS.get(k, "") if k else ""),
        "Dokumentdatum": df["document_date"].map(fmt_date), "Zahlungsdatum": df["payment_date"].map(fmt_date),
        "Aussteller": df["issuer"].fillna(""),
        "Betrag": [fmt_amount(a, c_) for a, c_ in zip(df["amount"], df["currency"], strict=True)],
        "Lesestatus": df["extraction_status"].map(repo.EXTRACTION_LABELS),
        "Größe": df["size_bytes"].map(fmt_size),
        "Einstufung": df["classification_status"].map(repo.STATUS_LABELS),
        "Fundorte": df["locations"],
    })
    # Die Auswahl gehört zu genau dieser Liste: ändern sich Filter oder Zeilen (oder war eine Sammelaktion), beginnt
    # die Tabelle mit leerer Auswahl, damit keine Zeilennummer auf ein falsches Dokument zeigt.
    sig = hashlib.md5((repr(flt) + ",".join(map(str, ids))).encode()).hexdigest()[:10]
    table_key = f"doc_table_{int(st.session_state.get('doc_table_gen', 0))}_{sig}"
    st.session_state["doc_table_key"] = table_key
    st.caption("In eine Zeile klicken: das Dokument erscheint unten mit allen Details. Die Kästchen ganz links sind nur "
               "für Sammelaktionen (mehrere Dokumente auf einmal einstufen). Spaltenköpfe sortieren, mit Strg+F lässt "
               "sich in der Tabelle suchen.")
    event = st.dataframe(_highlight(view, _clicked_row(st.session_state.get(table_key), len(ids))),
                         hide_index=True, on_select="rerun", selection_mode=["multi-row", "single-cell"],
                         key=table_key, height=460)
    picked = [ids[i] for i in event.selection.rows if 0 <= i < len(ids)]     # Kästchen: nur für Sammelaktionen
    pos = _clicked_row(event, len(ids))                            # Klick in die Zeile: Detailansicht

    with st.expander(f"Sammelaktionen ({len(picked)} angehakt, {len(ids)} in der Liste)", expanded=bool(picked)):
        if bulk_panel.render(conn, picked, ids):
            st.rerun()
    if pos is None:
        st.info("Klicke in eine Zeile der Tabelle, um das Dokument hier zu sehen.")
    else:
        _detail(conn, ids[pos])
