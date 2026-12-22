"""Fehlerprotokoll."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from taxdocs import repository as repo


def render(conn) -> None:  # noqa: ANN001
    st.header("Fehlerprotokoll")
    errors = repo.list_scan_errors(conn)
    problems = repo.list_processing_errors(conn)
    if not errors and not problems:
        st.success("Keine Fehler protokolliert.")
    if errors:
        st.subheader("Erfassung (Scan und Import)")
        st.dataframe(pd.DataFrame(errors))
    if problems:
        st.subheader("Texterkennung und Verarbeitung")
        st.dataframe(pd.DataFrame(problems))
