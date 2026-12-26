from base64 import b64encode

import streamlit as st

from db import create_project, q
from embed import embed, vec_literal


def project_guide():
    illustration = b64encode(b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 160" aria-hidden="true">
      <circle cx="149" cy="80" r="76" fill="#125644"/>
      <g transform="rotate(-12 130 90)">
        <rect x="60" y="27" width="154" height="100" rx="12" fill="#a9efbc"/>
        <path d="M60 53h154" stroke="#0d8055" stroke-width="16"/>
        <rect x="74" y="81" width="27" height="19" rx="4" fill="#ffdd91"/>
      </g>
      <g transform="rotate(8 185 98)">
        <rect x="112" y="49" width="141" height="94" rx="10" fill="#fffef4"/>
        <circle cx="142" cy="78" r="14" fill="#087448"/>
        <path d="m136 78 4 4 8-9" stroke="white" fill="none" stroke-width="3"/>
        <path d="M169 75h63M169 84h39M130 109h101M130 120h66" stroke="#97c9b2" stroke-width="6"/>
      </g>
      <path d="M44 75v24M32 87h24M254 14v24M242 26h24" stroke="#ffd485" stroke-width="4"/>
    </svg>""").decode()
    st.html(f"""
    <aside class="guide">
    <img src="data:image/svg+xml;base64,{illustration}" width="300" alt="">
    <h3>From brief to payment</h3>
    <ol>
      <li><b>Find the right freelancer</b>Compare skills, ratings and offers.</li>
      <li><b>Fund a milestone</b>Hold the agreed amount in escrow.</li>
      <li><b>Release the payment</b>The freelancer receives 95% after the platform fee.</li>
    </ol></aside>
    """)


def post_project():
    user = st.session_state.user
    skills = q("SELECT name FROM skills ORDER BY name")
    st.header("Tell us about your project")
    st.caption("Describe the work and choose the skills you need to find matching freelancers.")
    if skills.empty:
        st.info("Load clients and skills before posting a project.")
        return

    client = user["id"]
    with st.form("brief", border=False):
        left, right = st.columns([2, 1])
        left.text_input("Client", user["name"], disabled=True)
        budget = right.number_input("Budget (₹)", 100, 100000, 1500)
        title = st.text_input("Title", "Build a single-page web app")
        desc = st.text_area("Description", "We need someone who knows server-side JavaScript and modern frontend frameworks.")
        selected = st.multiselect("Required skills", skills.name.tolist(),
                                  default=["Frontend"] if "Frontend" in skills.name.values else [])
        if not st.form_submit_button("Post project", type="primary"):
            return
    if not title.strip():
        st.error("Enter a project title.")
        return
    if not selected:
        st.error("Select at least one required skill.")
        return
    embedding = embed(f"{title}. {desc}. Skills: {', '.join(selected)}")[0]
    project_id = create_project(int(client), title, desc, budget, vec_literal(embedding), selected)
    st.session_state.ep = project_id

    st.success(f"Project #{project_id} posted. Open Matches or Contracts.")


def render():
    brief, guide = st.columns([1.85, 1], gap="large")
    with brief:
        post_project()
    with guide:
        project_guide()
