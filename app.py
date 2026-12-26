from base64 import b64encode
from pathlib import Path

import psycopg2
import streamlit as st

from views.session import ROLE_PAGES, login, sign_out
from views import admin, contracts, integrity, market, matches, post, simulation


def header():
    logo = b64encode(b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 40 40" width="36" aria-hidden="true">
      <rect width="40" height="40" rx="11" fill="#087448"/>
      <path d="M8 15 20 8l12 7-12 7z" fill="#bcfbc8"/>
      <path d="M8 21l12 7 12-7M8 27l12 7 12-7" stroke="white" stroke-width="3" fill="none"/>
    </svg>""").decode()
    st.html("<style>" + Path("style.css").read_text() + "</style>")
    st.html(f"""    <div class="mast">
    <img src="data:image/svg+xml;base64,{logo}" width="36" alt="">
    <strong>Skill<span>Ledger</span></strong><small>Freelance marketplace</small></div>
    """)


st.set_page_config(page_title="SkillLedger", layout="wide")
header()
pages = {
    "Home": market.home,
    "Browse Projects": market.browse,
    "Post Project": post.render,
    "Matches": matches.render,
    "Contracts": contracts.render,
    "Payment Simulation": simulation.payment_simulation,
    "Admin / Analytics": admin.render,
    "Database Design & Integrity": integrity.render,
}
try:
    user = login()
    allowed = ROLE_PAGES[user["role"]]
    if st.session_state.get("page") not in allowed:
        target = st.query_params.get("page")
        st.session_state.page = target if target in allowed else allowed[0]
    with st.sidebar:
        st.subheader("Workspace")
        page = st.radio("Navigate", allowed, key="page", label_visibility="collapsed")
        st.divider()
        st.text(f"{user['name']} · {user['role'].title()}")
        st.button("Sign out", on_click=sign_out)
    with st.spinner("Loading workspace…"):
        pages[page]()
except psycopg2.OperationalError:
    st.error("Could not reach PostgreSQL. Check the database service and DATABASE_URL.")
except (psycopg2.Error, ValueError) as error:
    st.error(str(error).splitlines()[0])
