from html import escape

import streamlit as st

from db import q, run
from money import ledger, money, table
from views.market import select_project


def run_action(sql, args, message):
    try:
        result = run(sql, args)
    except Exception as error:
        st.error(str(error).splitlines()[0])
        return
    st.session_state.notice = message.format(*result) if result else message
    st.rerun()


def assisted_offer(pid, budget):
    matches = q("SELECT user_id, name FROM fn_match_hybrid(%s,10)", (pid,))
    names = matches.set_index("user_id").name
    with st.form(f"offer-{pid}"):
        st.subheader("Send an offer")
        left, middle, right = st.columns([2, 1, 1])
        choice = left.selectbox("Freelancer · top matches", matches.user_id,
                                format_func=lambda i: f"#{i} · {names[i]}")
        manual = middle.number_input("Override with ID", 1, 2147483647, value=None, placeholder="Optional")
        bid = right.number_input("Bid (₹)", value=float(budget), step=1.0, format="%.2f")
        if st.form_submit_button("Send offer", type="primary"):
            freelancer = manual if manual is not None else choice
            if freelancer is None:
                st.error("Enter a freelancer ID.")
                return
            run_action("SELECT fn_submit_proposal(%s,%s,%s)", (pid, int(freelancer), bid), "Offer #{} sent.")


def freelancer_offer(pid, budget, uid):
    with st.form(f"offer-{pid}"):
        st.subheader("Send an offer")
        bid = st.number_input("Bid (₹)", min_value=0.01, value=float(budget), format="%.2f")
        if st.form_submit_button("Send offer", type="primary"):
            run_action("SELECT fn_submit_proposal(%s,%s,%s)", (pid, uid, bid), "Offer #{} sent.")


def show_proposals(proposals, owner):
    st.subheader("Offers")
    if proposals.empty:
        st.caption("No offers yet.")
        return
    table(proposals, "bid")
    pending = proposals[proposals.status == "pending"]
    if pending.empty or not owner:
        return
    labels = {r.proposal_id: f"#{r.proposal_id} · {r.name} · {money(r.bid)}" for r in pending.itertuples()}
    proposal = st.selectbox("Choose an offer", list(labels), format_func=labels.get)
    st.caption("Accepting opens a contract and rejects all other pending offers.")
    if st.button("Accept offer", type="primary"):
        run_action("SELECT fn_accept_proposal(%s)", (int(proposal),), "Contract #{} created.")


def show_contract(contract, milestones):
    cid = int(contract.contract_id.iloc[0])
    st.subheader(f"Contract #{cid}")
    table(contract, "total_amount")
    user = st.session_state.user
    owner = user["id"] == contract.client_id.iloc[0]
    remaining = contract.total_amount.iloc[0] - sum(milestones.loc[milestones.status != "refunded", "amount"])
    if owner and contract.status.iloc[0] == "active" and remaining > 0:
        st.caption(f"Unallocated budget · {money(remaining)}")
        with st.form(f"milestone-{cid}", border=False):
            left, right = st.columns([2, 1])
            title = left.text_input("Milestone title", f"Milestone {len(milestones)+1}")
            amount = right.number_input("Amount (₹)", 0.01, float(remaining), min(100.0, float(remaining)))
            if st.form_submit_button("Add milestone"):
                run_action("INSERT INTO milestones(contract_id,title,amount) VALUES (%s,%s,%s)",
                           (cid, title, amount), "Milestone added.")
    if not milestones.empty:
        table(milestones, "amount")
        titles = milestones.set_index("milestone_id").title
        mid = int(st.selectbox("Milestone", milestones.milestone_id, format_func=lambda i: f"{titles[i]} · #{i}"))
        status = milestones.set_index("milestone_id").status[mid]
        can_pay = owner and contract.status.iloc[0] == "active"
        fund, release = st.columns(2)
        if fund.button("Fund into escrow", disabled=not can_pay or status != "pending"):
            run_action("SELECT fn_fund_milestone(%s)", (mid,), "Milestone funded.")
        if release.button("Release payment", type="primary", disabled=not can_pay or status != "funded"):
            run_action("SELECT fn_release_milestone(%s)", (mid,), "Payment released. Platform fee deducted (5%).")
    if contract.status.iloc[0] == "active":
        st.caption("Settle disputes directly with the other party. Clients can contact the admin outside the app with a refund or cancellation reason.")
    ledger(cid)
    if contract.status.iloc[0] == "completed":
        reviews(contract.iloc[0], user)


def reviews(contract, user):
    cid = int(contract.contract_id)
    st.subheader("Contract reviews")
    rows = q("SELECT reviewer_id, name, stars, comment FROM reviews JOIN users ON user_id=reviewer_id "
             "WHERE contract_id=%s ORDER BY review_id", (cid,))
    for review in rows.itertuples():
        st.text(f"{review.name} · {review.stars}/5 · {review.comment or ''}")
    participants = {int(contract.client_id), int(contract.freelancer_id)}
    uid = user["id"]
    if uid in participants and uid not in rows.reviewer_id.values:
        with st.form(f"review-{cid}"):
            stars = st.slider("Rating", 1, 5, 5)
            comment = st.text_area("Review")
            if st.form_submit_button("Publish review"):
                run_action("INSERT INTO reviews(contract_id,reviewer_id,reviewee_id,stars,comment) VALUES (%s,%s,%s,%s,%s)",
                           (cid, uid, (participants - {uid}).pop(), stars, comment), "Review published.")


def render():
    st.header("Contracts")
    pid = select_project()
    if not pid:
        return
    project = q("SELECT title, budget, status, client_id FROM projects WHERE project_id=%s", (pid,))
    if project.empty:
        st.info("Project not found. Check the ID or post a project.")
        return
    row = project.iloc[0]
    st.html(f"<h2>{escape(row.title)}</h2>")
    st.caption(f"Budget `{money(row.budget)}` · {row.status.replace('_', ' ')}")
    proposals = q(
        "SELECT p.proposal_id, p.freelancer_id, u.name, p.bid, p.status FROM proposals p "
        "JOIN users u ON u.user_id=p.freelancer_id WHERE p.project_id=%s ORDER BY p.proposal_id", (pid,))
    contract = q("SELECT * FROM contracts WHERE project_id=%s", (pid,))
    stage = 1 if proposals.empty else 2
    if not contract.empty:
        milestones = q("SELECT milestone_id, title, amount, status FROM milestones "
                       "WHERE contract_id=%s ORDER BY 1", (int(contract.contract_id.iloc[0]),))
        stage = 3
        if milestones.status.isin(["funded", "released", "refunded"]).any():
            stage = 4
        if not milestones.empty and milestones.status.isin(["released", "refunded"]).all():
            stage = 5
    steps = ["Posted", "Offer", "Accepted", "Funded", "Paid"]
    if not contract.empty and milestones.status.eq("refunded").any():
        steps[-1] = "Refunded" if milestones.status.eq("refunded").all() else "Settled"
    if row.status == "cancelled":
        steps[-1] = "Cancelled"
        stage = 5
    progress = "".join(f'<span class="{"done" if i < stage else ""}">{step}</span>'
                       for i, step in enumerate(steps))
    st.html(f'<div class="steps">{progress}</div>')
    if "notice" in st.session_state:
        st.success(st.session_state.pop("notice"))
    user = st.session_state.user
    owner = user["id"] == row.client_id
    admin = user["role"] == "admin"
    if row.status == "open":
        if admin:
            st.caption("Lab mode · Submit an offer on behalf of a freelancer.")
            assisted_offer(pid, row.budget)
        elif user["role"] == "freelancer":
            freelancer_offer(pid, row.budget, user["id"])
    if not owner and not admin:
        proposals = proposals[proposals.freelancer_id == user["id"]]
    show_proposals(proposals, owner)
    if not contract.empty and (owner or admin or user["id"] == contract.freelancer_id.iloc[0]):
        show_contract(contract, milestones)
