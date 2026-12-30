"""Ordnerauswahl für den NAS-Scan: Baumtabelle mit Haken, „alle / alle abwählen“, Jahresvorschlag, Filter."""

from __future__ import annotations

import hashlib

import pandas as pd
import streamlit as st

from taxdocs import config, db, nasfolders, settings

MAX_ROWS = 1500                      # mehr Zeilen auf einmal macht die Tabelle zäh; Filter und Ebene helfen weiter
LEVELS = ["alle", 1, 2, 3, 4, 5, 6]
VIEWS = {"all": "alle Ordner", "selected": "nur ausgewählte", "unselected": "nur nicht ausgewählte"}
INDENT = "\u2003"                    # Geviertstrich-Leerzeichen: bleibt in der Tabelle sichtbar eingerückt


def _bump() -> None:
    st.session_state["nas_folder_gen"] = st.session_state.get("nas_folder_gen", 0) + 1


def _visible(rows: list[dict], text: str, view: str, level) -> list[dict]:  # noqa: ANN001
    needle = text.strip().casefold()
    out = []
    for r in rows:
        if needle and needle not in r["rel_path"].casefold():
            continue
        if view == "selected" and not r["selected"]:
            continue
        if view == "unselected" and r["selected"]:
            continue
        if level != "alle" and r["depth"] > int(level):
            continue
        out.append(r)
    return out


def _frame(rows: list[dict]) -> pd.DataFrame:
    return pd.DataFrame({
        "Auswahl": [r["selected"] for r in rows],
        "Ordner": [INDENT * r["depth"] + nasfolders.folder_name(r["rel_path"]) for r in rows],
        "Dateien im Ordner": [r["file_count"] for r in rows],
        "Dateien mit Unterordnern": [r["total_files"] for r in rows],
        "Jahr im Pfad": [", ".join(str(y) for y in r["years"]) for r in rows],
        "Pfad": [r["rel_path"] or "(Startordner)" for r in rows],
    })


def _save_scope_setting() -> None:
    # Eigene Verbindung: Eine beim Zeichnen übergebene Verbindung gehört dem damaligen Thread und darf hier
    # (anderer Skriptlauf, anderer Thread) nicht benutzt werden.
    conn = db.open_database(config.db_path())
    try:
        settings.set_value(conn, nasfolders.SCOPE_SETTING, "1" if st.session_state["nas_scope_limit"] else "0")
    finally:
        conn.close()


def render(conn, root: str, busy: bool) -> None:  # noqa: ANN001
    """Zeigt die eingelesene Ordnerstruktur von ``root`` und speichert jede Änderung sofort in der Datenbank."""
    root = nasfolders.normalize_root(root)
    rows = nasfolders.list_folders(conn, root)
    counts = nasfolders.selection_counts(conn, root)
    st.caption(f"Eingelesen am {nasfolders.read_at(conn, root)}: {counts['folders']} Ordner mit {counts['files']} Dateien "
               f"direkt in den Ordnern. **Ausgewählt: {counts['selected']} Ordner mit {counts['selected_files']} Dateien.** "
               "Der Scan liest nur die Dateien direkt in ausgewählten Ordnern. Neue Ordner sind nie von selbst "
               "ausgewählt; nach Änderungen auf dem NAS „Ordnerstruktur neu einlesen“.")

    c = st.columns([1, 1, 3])
    if c[0].button("Alle auswählen", key="nas_sel_all", disabled=busy):
        nasfolders.set_all(conn, root, True)
        _bump()
        st.rerun()
    if c[1].button("Alle abwählen", key="nas_sel_none", disabled=busy):
        nasfolders.set_all(conn, root, False)
        _bump()
        st.rerun()

    years = nasfolders.available_years(conn, root)
    if years:
        st.session_state.setdefault("nas_year", nasfolders.default_year(conn, root))
        if st.session_state["nas_year"] not in years:
            st.session_state["nas_year"] = nasfolders.default_year(conn, root)
        y = st.columns([1.2, 2, 2, 2])
        year = y[0].selectbox("Jahr", years, key="nas_year")
        if y[1].button("Nur dieses Jahr auswählen", key="nas_year_only", disabled=busy, type="primary"):
            n = nasfolders.suggest_year(conn, root, year, replace=True)
            st.session_state["flash_folders"] = f"{n} Ordner mit „{year}“ im Pfad ausgewählt, alles andere abgewählt."
            _bump()
            st.rerun()
        if y[2].button("Dieses Jahr dazunehmen", key="nas_year_add", disabled=busy):
            before = counts["selected"]
            n = nasfolders.suggest_year(conn, root, year, replace=False)
            added = nasfolders.selection_counts(conn, root)["selected"] - before
            st.session_state["flash_folders"] = (f"{added} Ordner ergänzt ({n} Ordner mit „{year}“ im Pfad); "
                                                 "die bisherige Auswahl bleibt.")
            _bump()
            st.rerun()
        st.caption("Vorschlag: Ordner, in deren Pfad die Jahreszahl als eigene Zahl vorkommt (z. B. „2026“ oder "
                   "„Belege 2026“), samt allen Unterordnern. Voreingestellt ist das laufende Jahr.")
    else:
        st.caption("In den Ordnernamen kommt keine Jahreszahl vor; ein Jahresvorschlag ist daher nicht möglich.")

    flash = st.session_state.pop("flash_folders", None)
    if flash:
        st.success(flash)

    with st.expander("Ordner einzeln an- und abwählen", expanded=True):
        f = st.columns([2, 2, 1])
        text = f[0].text_input("Ordner enthält", key="nas_folder_filter")
        view = f[1].selectbox("Anzeigen", list(VIEWS), format_func=VIEWS.get, key="nas_folder_view")
        level = f[2].selectbox("Bis Ebene", LEVELS, key="nas_folder_level")
        sub = st.checkbox("Unterordner beim An- und Abwählen mitnehmen", value=True, key="nas_with_sub")

        shown = _visible(rows, text, view, level)
        if not shown:
            st.info("Keine Ordner passen zu diesem Filter.")
        else:
            capped = shown[:MAX_ROWS]
            b = st.columns([2, 2, 2])
            if b[0].button("Angezeigte auswählen", key="nas_shown_on", disabled=busy):
                nasfolders.set_selected(conn, root, [r["rel_path"] for r in shown], True, with_subfolders=sub)
                _bump()
                st.rerun()
            if b[1].button("Angezeigte abwählen", key="nas_shown_off", disabled=busy):
                nasfolders.set_selected(conn, root, [r["rel_path"] for r in shown], False, with_subfolders=sub)
                _bump()
                st.rerun()
            st.caption(f"{len(shown)} von {len(rows)} Ordnern angezeigt"
                       + (f"; die Tabelle zeigt die ersten {MAX_ROWS}, bitte Filter oder Ebene nutzen." if len(shown) > MAX_ROWS else "")
                       + ". Haken setzen oder entfernen wirkt sofort.")
            df = _frame(capped)
            sig = hashlib.sha1("\n".join(r["rel_path"] for r in capped).encode()).hexdigest()[:10]
            key = f"nas_folder_editor_{st.session_state.get('nas_folder_gen', 0)}_{sig}"
            edited = st.data_editor(
                df, key=key, hide_index=True, height=420, disabled=busy or [
                    "Ordner", "Dateien im Ordner", "Dateien mit Unterordnern", "Jahr im Pfad", "Pfad"],
                column_config={"Auswahl": st.column_config.CheckboxColumn("Auswahl", width="small")})
            changed = [(capped[i]["rel_path"], bool(edited["Auswahl"].iloc[i])) for i in range(len(capped))
                       if bool(edited["Auswahl"].iloc[i]) != capped[i]["selected"]]
            if changed:
                for state in (True, False):
                    paths = [p for p, v in changed if v is state]
                    if paths:
                        done = nasfolders.set_selected(conn, root, paths, state, with_subfolders=sub)
                        if done != len(paths):
                            _bump()               # Unterordner haben sich mitgeändert: Tabelle neu aufbauen
                st.rerun()

    st.checkbox("Texterkennung, Einstufung und Dokumentenliste auf ausgewählte Ordner beschränken "
                "(E-Mail-Anhänge zählen immer)", value=nasfolders.scope_enabled(conn), key="nas_scope_limit",
                on_change=_save_scope_setting,
                help="Schon erfasste Dokumente aus nicht ausgewählten Ordnern bleiben unverändert gespeichert, "
                     "werden aber nicht gelesen oder eingestuft und in der Dokumentenliste standardmäßig ausgeblendet.")
