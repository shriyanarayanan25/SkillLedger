import streamlit as st

import demo_race
from db import q, run
from money import money, reconciliation, table
from views.session import require_admin


def safety_demo():
    st.header("Can one milestone pay twice?")
    st.write("Two requests try to release the same ₹100.00 at once. After a 5% fee, the freelancer should receive ₹95.00.")
    for column, safe in zip(st.columns(2), [False, True]):
        key = "safe" if safe else "unsafe"
        with column:
            st.subheader("With a row lock" if safe else "Without a row lock")
            st.caption("SELECT … FOR UPDATE" if safe else "Plain SELECT with a simulated delay")
            if st.button(f"Run {key} demo"):
                st.session_state[key] = demo_race.race(safe)
            if key not in st.session_state:
                continue
            result = st.session_state[key]
            st.metric("Freelancer balance", f"{money(result['freelancer_balance'])}")
            if result["double_payment"]:
                st.error("Double payment")
            elif result["payouts_for_one_milestone"] == 1:
                st.success("Paid once")
            else:
                st.error("No payment")
            for n in (1, 2):
                st.text(f"Request {n} · {result[f'request_{n}']}")


def refund_section():
    require_admin()
    st.subheader("Refunds / Cancellations")
    st.caption("Confirm the client’s reason outside the app. Cancellation refunds all funded milestones and stops future payments. Released payments are final.")
    if "refund_notice" in st.session_state:
        st.success(st.session_state.pop("refund_notice"))
    contracts = q("""
        SELECT c.contract_id, p.title, u.name FROM contracts c
        JOIN projects p USING(project_id) JOIN users u ON u.user_id=c.client_id
        WHERE c.status='active' ORDER BY c.contract_id DESC
    """)
    if contracts.empty:
        st.caption("No active contracts.")
        return
    labels = {r.contract_id: f"{r.title} · {r.name} · #{r.contract_id}" for r in contracts.itertuples()}
    cid = st.selectbox("Contract", list(labels), format_func=labels.get)
    funded = q("SELECT milestone_id, title, amount FROM milestones "
               "WHERE contract_id=%s AND status='funded' ORDER BY milestone_id", (cid,))
    if funded.empty:
        st.caption("No funded milestones. Cancellation will close the contract without moving money.")
    else:
        table(funded, "amount")
    choices = {0: f"Cancel contract and refund all · {money(sum(funded.amount))}"}
    for item in funded.itertuples():
        choices[item.milestone_id] = f"Refund #{item.milestone_id} · {item.title} · {money(item.amount)}"
    mid = st.selectbox("Action", list(choices), format_func=choices.get)
    ids = funded.milestone_id.tolist()
    confirmed = st.checkbox("I confirm this action", key=f"confirm_{cid}_{mid}_{ids}")
    if st.button("Refund milestone" if mid else "Cancel contract", disabled=not confirmed) and confirmed:
        if mid:
            run("SELECT fn_refund_milestone(%s)", (mid,))
            st.session_state.refund_notice = f"Milestone #{mid} refunded."
        else:
            run("SELECT fn_cancel_contract(%s,%s)", (cid, ids))
            st.session_state.refund_notice = f"Contract #{cid} cancelled. Refunded {money(sum(funded.amount))}."
        st.rerun()


def render():
    st.header("Admin & Analytics")
    held, released, fees = run("""
        SELECT (SELECT balance FROM wallets WHERE kind='escrow'),
               COALESCE(-sum(amount) FILTER (WHERE kind='release' AND amount<0),0),
               COALESCE(sum(amount) FILTER (WHERE kind='fee'),0)
        FROM ledger_entries
    """)
    for col, label, value in zip(st.columns(3), ["Escrow held", "Released (gross)", "Fees earned"],
                                 [held, released, fees]):
        col.metric(label, money(value), border=True)
    st.caption("Marketplace only. Gross releases include the platform fee.")
    st.subheader("Projects by status")
    counts = q("SELECT status, count(*) AS projects FROM projects GROUP BY status ORDER BY status")
    if counts.empty:
        st.info("No projects yet.")
    else:
        st.bar_chart(counts, x="status", y="projects", color="#087448", height=240)
        st.dataframe(counts, hide_index=True)
    refund_section()
    st.subheader("Wallet reconciliation")
    reconciliation()
    with st.expander("Under the hood"):
        safety_demo()
