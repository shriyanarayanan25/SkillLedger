import streamlit as st

import demo_race
from db import q, run
from money import money, reconciliation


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
    st.subheader("Wallet reconciliation")
    reconciliation()
    with st.expander("Under the hood"):
        safety_demo()
