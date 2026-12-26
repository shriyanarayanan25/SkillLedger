from html import escape

import streamlit as st

from db import q
from money import money


def navigate(page, pid=None):
    if pid:
        st.session_state.ep = pid
    st.session_state.page = page


def select_project(open_only=False):
    selected = st.session_state.get("ep", 0)
    search = st.text_input("Search projects", placeholder="Project title or number")
    options = q("""
        SELECT project_id, title FROM projects
        WHERE (NOT %s OR status='open')
          AND (title ILIKE %s OR project_id::text=%s)
        ORDER BY (project_id=%s) DESC, project_id DESC LIMIT 100
    """, (open_only, f"%{search}%", search, selected))
    if options.empty:
        st.info("No matching projects. Try a different title or post a project.")
        return None
    titles = options.set_index("project_id").title
    pid = int(st.selectbox("Open project" if open_only else "Project", options.project_id,
                           format_func=lambda i: f"{titles[i]} · #{i}"))
    st.session_state.ep = pid
    return pid


def home():
    st.html("""<div class="hero"><h1>Find your freelancer.<br><em>Pay by milestone.</em></h1>
        <p>Compare skills and offers, agree on a budget and hold each payment in escrow until the work is ready.</p></div>""")
    a, b, _ = st.columns([1, 1, 2])
    a.button("Browse projects", on_click=navigate, args=("Browse Projects",), type="primary")
    b.button("Try escrow", on_click=navigate, args=("Payment Simulation",))
    st.subheader("Latest opportunities")
    project_cards(q("SELECT project_id,title,description,status,budget FROM projects WHERE status='open' ORDER BY project_id DESC LIMIT 4"))


def project_cards(projects):
    if projects.empty:
        st.info("No projects match this selection.")
        return
    for project in projects.itertuples():
        with st.container(border=True):
            st.html(f'<div class="job"><strong>{escape(project.title)}</strong>'
                    f'<span class="badge">{escape(project.status.replace("_"," ").title())}</span>'
                    f'<strong>{money(project.budget)}</strong></div>')
            st.text(project.description or "No description provided.")
            st.button("View offers & contract", key=f"open{project.project_id}",
                      on_click=navigate, args=("Contracts", project.project_id))


def browse():
    st.header("Browse Projects")
    search = st.text_input("Search", placeholder="Try React, design or data analysis")
    a, b, c = st.columns(3)
    status = a.selectbox("Status", ["open", "in_progress", "completed", "cancelled", "all"],
                         format_func=lambda s: s.replace("_", " ").title())
    budget = b.number_input("Minimum budget (₹)", 0)
    orders = {"Newest": "project_id DESC", "Highest budget": "budget DESC", "Lowest budget": "budget"}
    order = c.selectbox("Sort by", list(orders))
    page = st.number_input("Page", 1, value=1)
    project_cards(q(f"""
        SELECT project_id,title,description,budget,status FROM projects p
        WHERE (%s='all' OR status=%s) AND budget >= %s
        AND (title ILIKE %s OR description ILIKE %s OR EXISTS (
          SELECT FROM project_skills ps JOIN skills USING(skill_id)
          WHERE ps.project_id=p.project_id AND name ILIKE %s))
        ORDER BY {orders[order]}, project_id DESC LIMIT 10 OFFSET %s
    """, (status, status, budget, *([f"%{search}%"]*3), (page-1)*10)))
