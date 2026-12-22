"""Immobilien und ihre Erkennungsmerkmale."""

from __future__ import annotations

import streamlit as st

from taxdocs.classification import properties as props


def _new_property(conn) -> None:  # noqa: ANN001
    with st.form("new_property"):
        st.subheader("Neue Immobilie")
        name = st.text_input("Kurzname (z. B. „Haus Beispielweg“)")
        address = st.text_input("Anschrift (optional)",
                                help="Straße und Hausnummer vor dem ersten Komma werden zugleich als Erkennungsmerkmal angelegt.")
        if st.form_submit_button("Anlegen"):
            try:
                pid = props.create_property(conn, name, address)
            except ValueError as exc:
                st.error(str(exc))
            else:
                if address.strip():
                    try:
                        props.add_key(conn, pid, "address", address.split(",")[0])
                    except ValueError:
                        pass
                st.session_state["flash_props"] = f"„{name.strip()}“ angelegt."
                st.rerun()


def render(conn) -> None:  # noqa: ANN001
    st.header("Immobilien")
    st.caption("Ein Dokument wird nur dann einer Immobilie zugeordnet, wenn ein belastbares Merkmal passt "
               "(Adresse mit Hausnummer, Kunden-/Vertragsnummer, IBAN, Stichwort). Der Aussteller allein genügt nie. "
               "Bei mehreren ähnlich guten Treffern bleibt die Zuordnung offen und landet in der Prüfung.")
    msg = st.session_state.pop("flash_props", None)
    if msg:
        st.success(msg)
    plist = props.list_properties(conn)
    for p in plist:
        title = f"{p['name']}{'' if p['active'] else ' (inaktiv)'} · {p['documents']} Dokument(e) · {p['keys']} Merkmal(e)"
        with st.expander(title):
            with st.form(f"prop_form_{p['id']}"):
                name = st.text_input("Kurzname", value=p["name"])
                address = st.text_input("Anschrift", value=p["address"] or "")
                notes = st.text_area("Notiz (intern)", value=p["notes"] or "")
                active = st.checkbox("Aktiv (wird bei der Zuordnung berücksichtigt)", value=bool(p["active"]))
                if st.form_submit_button("Speichern"):
                    try:
                        props.update_property(conn, p["id"], name, address, notes, active)
                    except ValueError as exc:
                        st.error(str(exc))
                    else:
                        st.session_state["flash_props"] = "Gespeichert. Für neue Zuordnungen die Klassifizierung neu starten."
                        st.rerun()
            st.markdown("**Erkennungsmerkmale**")
            for k in props.list_keys(conn, p["id"]):
                c = st.columns([2, 4, 1, 1])
                c[0].write(props.KEY_TYPES[k.key_type][0])
                c[1].write(k.value)
                c[2].write(f"Stärke {k.strength:.2f}")
                if c[3].button("Entfernen", key=f"rmkey_{k.id}"):
                    props.remove_key(conn, k.id)
                    st.rerun()
            with st.form(f"key_form_{p['id']}", clear_on_submit=True):
                c = st.columns([2, 3])
                ktype = c[0].selectbox("Art", list(props.KEY_TYPES), format_func=lambda t: props.KEY_TYPES[t][0])
                value = c[1].text_input("Wert")
                if st.form_submit_button("Merkmal hinzufügen"):
                    try:
                        props.add_key(conn, p["id"], ktype, value)
                    except ValueError as exc:
                        st.error(str(exc))
                    else:
                        st.rerun()
            if p["documents"] == 0:
                if st.button("Immobilie löschen", key=f"del_prop_{p['id']}"):
                    props.delete_property(conn, p["id"])
                    st.rerun()
            else:
                st.caption("Löschen nicht möglich, solange Dokumente zugeordnet sind – stattdessen auf inaktiv setzen.")
    if not plist:
        st.info("Noch keine Immobilie angelegt. Ohne Immobilien werden Vermietungsunterlagen erkannt, "
                "aber nicht zugeordnet.")
    _new_property(conn)
