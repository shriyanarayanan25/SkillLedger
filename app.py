from base64 import b64encode
from pathlib import Path

import psycopg2
import streamlit as st

from views.session import LANDING, RESTRICTED, login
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
if "page" not in st.session_state:
    target = st.query_params.get("page", "Home")
    st.session_state.page = target if target in pages else "Home"
if st.session_state.pop("just_signed_in", False):
    role = st.session_state.user["role"]
    current = st.session_state.page
    if current == "Home" or RESTRICTED.get(current, role) != role:
        st.session_state.page = LANDING[role]
    st.success(f"Signed in as {role.title()}.")
try:
    with st.sidebar:
        st.subheader("Workspace")
        page = st.radio("Navigate", list(pages), key="page", label_visibility="collapsed")
        st.divider()
        user = login()
    if page in RESTRICTED and user["role"] != RESTRICTED[page]:
        st.info(f"Sign in as {RESTRICTED[page]} in the sidebar to access this page.")
    elif page == "Contracts" and user["role"] == "guest":
        st.info("Sign in to send offers or manage contracts.")
    else:
        with st.spinner("Loading workspace…"):
            pages[page]()
except psycopg2.OperationalError:
    st.error("Could not reach PostgreSQL. Check the database service and DATABASE_URL.")
except (psycopg2.Error, ValueError) as error:
    st.error(str(error).splitlines()[0])
