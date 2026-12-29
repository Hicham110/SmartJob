"""Registre des pages (renseigné par app.py) pour la navigation programmatique."""
from __future__ import annotations

import streamlit as st

PAGES: dict = {}


def goto(name: str, **state) -> None:
    for key, value in state.items():
        st.session_state[key] = value
    st.switch_page(PAGES[name])
