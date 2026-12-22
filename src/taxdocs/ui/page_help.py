"""Kurzanleitung (liest ``Kurzanleitung.md`` aus dem Programmordner)."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

GUIDE = Path(__file__).resolve().parents[3] / "Kurzanleitung.md"


def render(conn) -> None:  # noqa: ANN001, ARG001
    st.header("Anleitung")
    if GUIDE.is_file():
        st.markdown(GUIDE.read_text(encoding="utf-8"))
    else:
        st.info("Die Datei „Kurzanleitung.md“ liegt nicht im Programmordner. Sie steht im GitHub-Repository.")
