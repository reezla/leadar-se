from __future__ import annotations

import hmac

import streamlit as st

_SESSION_KEY = "access_granted"


def password_matches(given: str | None, expected: str | None) -> bool:
    """Compare in constant time. An empty expected password never matches."""
    if not expected or given is None:
        return False
    return hmac.compare_digest(given.encode("utf-8"), expected.encode("utf-8"))


def require_access(expected_password: str | None) -> bool:
    """Ask for the shared password when APP_PASSWORD is set.

    Returns True when the page may render. Without APP_PASSWORD (local runs)
    the gate is open.
    """
    if not expected_password:
        return True
    if st.session_state.get(_SESSION_KEY):
        return True
    st.title("Leadar")
    with st.form("access_gate"):
        given = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Open")
    if submitted:
        if password_matches(given, expected_password):
            st.session_state[_SESSION_KEY] = True
            st.rerun()
        st.error("Wrong password.")
    return False
