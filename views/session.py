import streamlit as st
from streamlit.components.v1 import html

from db import run


ROLE_PAGES = {
    "client": ("Home", "Browse Projects", "Post Project", "Matches", "Contracts", "Payment Simulation"),
    "freelancer": ("Home", "Browse Projects", "Contracts", "Payment Simulation"),
    "admin": ("Admin / Analytics", "Database Design & Integrity", "Payment Simulation"),
}


def require_admin():
    if st.session_state.get("user", {}).get("role") != "admin":
        st.error("Only an admin can issue refunds or cancel contracts.")
        st.stop()


def login():
    if "user" in st.session_state:
        return st.session_state.user

    # Browser-only controls. No Streamlit widgets, form submission or value reads.
    html("""
        <style>
          body {margin:0; font:14px system-ui,sans-serif; color:#192923}
          section {border:1px solid #D5DED9; border-radius:12px; padding:16px}
          input, button {box-sizing:border-box; font:inherit; border-radius:8px}
          input {display:block; width:100%; margin:5px 0 12px; padding:10px;
                 background:#F6F8F7; border:1px solid #D5DED9; color:inherit}
          button {background:#087448; color:white; border:0; font-weight:600;
                  padding:0 24px; height:44px; cursor:pointer}
          button:hover {background:#065c39}
          p {color:#087448; margin:10px 0 0}
        </style>
        <section aria-label="Demo login">
          <label>Email<input type="email" autocomplete="off" spellcheck="false"></label>
          <label>Password<input type="password" autocomplete="new-password"></label>
          <button type="button">Login</button>
          <p role="status" hidden>Demo only. Please use a demo button below.</p>
        </section>
        <script>
          document.querySelector('button').onclick = () => {
            document.querySelectorAll('input').forEach(input => input.value = '');
            document.querySelector('[role=status]').hidden = false;
          };
        </script>
    """, height=300)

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
