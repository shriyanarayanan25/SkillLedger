import time
from html import escape

import streamlit as st

from db import q
from embed import backend
from money import money
from views.market import select_project


def render():
    st.header("Matches")
    pid = select_project(open_only=True)
    if not pid:
        return
    st.caption("Ranked by skill fit, profile similarity, rating, availability and budget.")
    required = q("SELECT name FROM project_skills JOIN skills USING(skill_id) WHERE project_id=%s", (pid,))
    st.text("Required skills · " + ", ".join(required.name))
    cards = st.container()
    with st.expander("Under the hood"):
        st.subheader("Compare rankings")
        st.caption(f"Adjust the hybrid score weights. Embedding model · {backend()}")
        a, b, c = st.columns(3)
        graph = a.slider("Graph weight", 0.0, 1.0, 0.4)
        semantic = b.slider("Semantic weight", 0.0, 1.0, 0.4)
        rating = c.slider("Rating weight", 0.0, 0.5, 0.1)
        methods = [
            ("Recursive graph", "SELECT * FROM fn_match_recursive(%s,10)", (pid,)),
            ("Semantic · pgvector", "SELECT * FROM fn_match_semantic(%s,10)", (pid,)),
            ("Hybrid", "SELECT * FROM fn_match_hybrid(%s,10,%s,%s,%s)", (pid, graph, semantic, rating)),
        ]
        for col, (label, sql, args) in zip(st.columns(3), methods):
            start = time.perf_counter()
            matches = q(sql, args)
            elapsed = (time.perf_counter() - start) * 1000
            col.markdown(f"**{label}** · {elapsed:.0f} ms")
            col.dataframe(matches.round(3), hide_index=True)
            if label == "Hybrid":
                hybrid = matches
    if hybrid.empty:
        cards.info("No matching freelancers yet.")
        return
    profiles = q("""
        SELECT u.user_id, rating, available, hourly_rate, string_agg(s.name, ', ' ORDER BY s.name) AS skills
        FROM users u LEFT JOIN freelancer_skills fs USING(user_id) LEFT JOIN skills s USING(skill_id)
        WHERE u.user_id=ANY(%s) GROUP BY u.user_id
    """, (hybrid.user_id.tolist(),))
    columns = cards.columns(2)
    for i, row in enumerate(hybrid.merge(profiles, on="user_id").itertuples()):
        initials = escape("".join(word[0] for word in row.name.split()[:2]).upper())
        availability = "Available" if row.available else "Busy"
        columns[i % 2].html(f"""
          <div class="profile"><div class="rank"><span class="avatar">{initials}</span>
            <span><strong>{escape(row.name)}</strong><br>★ {row.rating:.1f} · {availability}</span>
            <b>Fit {row.final_score:.3f}</b></div>
            <p>{escape(row.skills or "No listed skills")}</p>
            <strong>{money(row.hourly_rate)} / hour</strong>
          </div>""")
