import streamlit as st

from db import run


ROLE_PAGES = {
    "client": ("Home", "Browse Projects", "Post Project", "Matches", "Contracts", "Payment Simulation"),
    "freelancer": ("Home", "Browse Projects", "Contracts", "Payment Simulation"),
    "admin": ("Admin / Analytics", "Database Design & Integrity", "Payment Simulation"),
}


def login():
    if "user" in st.session_state:
        return st.session_state.user

    st.header("Choose a demo account")
    for col, role in zip(st.columns(3), ROLE_PAGES):
        if col.button(role.title(), type="primary", width="stretch"):
            row = run("""
                SELECT user_id, name, role FROM demo_logins JOIN users USING(user_id)
                WHERE username=%s AND role=%s
            """, (role, role))
            if not row:
                st.error(f"The {role} demo account is missing. Check the seeded accounts.")
                break
            st.session_state.user = dict(zip(("id", "name", "role"), row))
            st.rerun()
    st.stop()


def sign_out():
    # Keep the selected project so the next participant can continue the walkthrough.
    for key in list(st.session_state):
        if key != "ep":
            del st.session_state[key]
