import streamlit as st

from db import run


RESTRICTED = {"Post Project": "client", "Admin / Analytics": "admin", "Database Design & Integrity": "admin"}
LANDING = {"client": "Post Project", "freelancer": "Browse Projects", "admin": "Admin / Analytics"}


def login():
    if "user" in st.session_state:
        user = st.session_state.user
        st.text(f"{user['name']} · {user['role'].title()}")
        if st.button("Sign out"):
            for key in ("user", "notice", "safe", "unsafe", "demo"):
                st.session_state.pop(key, None)
            st.rerun()
        return user

    username = st.selectbox("Demo account", list(LANDING), key="login_role")
    st.button(f"Sign in as {username} (demo)", type="primary",
              on_click=authenticate, args=(username, True))
    with st.expander("Enter password manually"):
        with st.form(f"login_{username}", clear_on_submit=True):
            st.text_input("Password", type="password", key=f"password_{username}")
            st.form_submit_button("Sign in", on_click=authenticate, args=(username, False))
    if "login_error" in st.session_state:
        st.error(st.session_state.pop("login_error"))
    return {"id": None, "role": "guest"}


def authenticate(username, demo):
    password = f"LedgerDemo!{username}" if demo else st.session_state[f"password_{username}"]
    row = run("""
        SELECT user_id,name,role FROM demo_logins JOIN users USING(user_id)
        WHERE username=%s AND password_hash=crypt(%s,password_hash)
    """, (username, password))
    if row:
        st.session_state.user = dict(zip(("id", "name", "role"), row))
        st.session_state.just_signed_in = True
    elif demo:
        st.session_state.login_error = f"The published {username} demo password does not match this database."
    else:
        st.session_state.login_error = f"Incorrect password for {username}. Try the demo sign-in button above."
