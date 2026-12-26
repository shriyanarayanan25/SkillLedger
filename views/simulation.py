from uuid import uuid4

import streamlit as st

from db import run, transaction
from money import ledger, money

LAB = "payment_lab"


def new_demo(amount):
    with transaction(LAB) as cur:
        users = []
        for role in ("client", "freelancer"):
            cur.execute("INSERT INTO users(name,email,role) VALUES (%s,%s,%s) RETURNING user_id",
                        (f"Demo {role}", f"{uuid4()}@demo.test", role))
            users.append(cur.fetchone()[0])
        client, freelancer = users
        cur.execute("INSERT INTO projects(client_id,title,budget) VALUES (%s,'Logo design',%s) RETURNING project_id",
                    (client, amount))
        cur.execute("SELECT fn_accept_proposal(fn_submit_proposal(%s,%s,%s))",
                    (cur.fetchone()[0], freelancer, amount))
        cid = cur.fetchone()[0]
        cur.execute("INSERT INTO milestones(contract_id,title,amount) VALUES (%s,'Final logo',%s) RETURNING milestone_id",
                    (cid, amount))
        return client, freelancer, cid, cur.fetchone()[0]


def action(label, function, args, disabled=False, primary=False):
    if st.button(label, disabled=disabled, type="primary" if primary else "secondary"):
        slots = ",".join(["%s"] * len(args))
        try:
            run(f"SELECT {function}({slots})", args, schema=LAB)
        except Exception as error:
            st.error(str(error).splitlines()[0])
        else:
            st.rerun()


def payment_simulation():
    st.header("Payment Simulation")
    st.caption("Explore a logo commission with isolated accounts. Balances show only this demo’s transfers.")
    if "demo" not in st.session_state:
        amount = st.number_input("Milestone amount (₹)", 1.0, 100000.0, 100.0, format="%.2f")
        if st.button("Create demo accounts", type="primary"):
            st.session_state.demo = new_demo(amount)
            st.rerun()
        return
    client, freelancer, cid, mid = st.session_state.demo
    amount, status, submitted, disputed, balance, received, held, fees = run("""
        SELECT amount,status,submitted_at IS NOT NULL,
          EXISTS(SELECT FROM disputes WHERE milestone_id=m.milestone_id AND status='open'),
          (SELECT balance FROM wallets WHERE user_id=%s),
          (SELECT balance FROM wallets WHERE user_id=%s),
          COALESCE((SELECT sum(amount) FROM ledger_entries WHERE wallet_id=2 AND milestone_id=m.milestone_id),0),
          COALESCE((SELECT sum(amount) FROM ledger_entries WHERE wallet_id=3 AND milestone_id=m.milestone_id),0)
        FROM milestones m WHERE milestone_id=%s
    """, (client, freelancer, mid), schema=LAB)
    funded = status == "funded"
    paid = status == "released"
    refunded = status == "refunded"
    deposited = status != "pending" or balance > 0
    st.subheader(f"Logo design · {money(amount)}")
    st.caption("The platform takes 5% at release. For ₹100.00, the freelancer receives ₹95.00 and the platform receives ₹5.00.")
    labels = ["Deposit", "Lock in escrow", "Submit work", "Release", "Freelancer receives"]
    complete = [deposited, status != "pending", submitted, paid, paid]
    if refunded:
        labels, complete = ["Deposit", "Lock in escrow", "Refund", "Client receives"], [True]*4
    steps = "".join(f'<span class="{"done" if done else ""}">{label}</span>'
                    for label, done in zip(labels, complete))
    st.html(f'<div class="steps flow">{steps}</div>')
    for col, name, value in zip(st.columns(4), ["Client", "Escrow", "Freelancer", "Platform"],
                                [balance, held, received, fees]):
        col.metric(name, money(value), border=True)
    if paid:
        st.success(f"Escrow → Freelancer {money(received)} + platform fee {money(fees)}")
    elif refunded:
        st.success(f"Escrow → Client {money(balance)}. No platform fee.")
    elif disputed:
        st.warning("An open dispute blocks release. Resolve it or refund the client.")
    elif funded:
        st.info(f"Client → Escrow · {money(held)} locked. " + ("Work submitted." if submitted else "Awaiting work."))
    elif deposited:
        st.info(f"External funding source → Client · {money(balance)}")
    buttons = st.columns(4)
    with buttons[0]:
        action("Deposit", "fn_demo_deposit", (client, amount), deposited, True)
    with buttons[1]:
        action("Lock in escrow", "fn_fund_milestone", (mid,), not deposited or status != "pending", True)
    with buttons[2]:
        action("Submit work", "fn_submit_work", (mid,), not funded or submitted, True)
    with buttons[3]:
        action("Release", "fn_release_milestone", (mid,), not funded or not submitted or disputed, True)
    if funded:
        if disputed:
            action("Resolve dispute", "fn_resolve_dispute", (mid,))
        else:
            reason = st.text_input("Dispute reason", placeholder="What needs to change?")
            action("Open dispute", "fn_open_dispute", (mid, client, reason), not reason.strip())
        action("Refund client", "fn_refund_milestone", (mid,))
    new_amount = st.number_input("Next demo amount (₹)", 1.0, 100000.0, float(amount), format="%.2f")
    if st.button("Reset demo"):
        st.session_state.demo = new_demo(new_amount)
        st.rerun()
    ledger(cid, LAB, client)
    with st.expander("Under the hood"):
        st.caption("Release and receipt happen in the same transaction. Submission records a timestamp without moving funds.")
        function = st.selectbox("Inspect a stored function", [
            "fn_demo_deposit", "fn_deposit", "fn_fund_milestone", "fn_submit_work", "fn_release_milestone",
            "fn_refund_milestone", "fn_open_dispute", "fn_resolve_dispute"])
        st.code(run("SELECT pg_get_functiondef(oid) FROM pg_proc WHERE pronamespace=current_schema::regnamespace AND proname=%s",
                    (function,), schema=LAB)[0], language="sql")
