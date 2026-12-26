import streamlit as st

from db import q


def money(value):
    if value is None:
        return "—"
    return ("−" if value < 0 else "") + f"₹{abs(value):,.2f}"


def table(data, *amounts):
    display = data.copy()
    for column in amounts:
        display[column] = display[column].map(money)
    st.dataframe(display, hide_index=True, width="stretch")


def ledger(contract_id, schema="public", client_id=None):
    st.subheader("Payment history")
    st.caption("Debit is money out. Credit is money in. Each transaction balances across accounts.")
    entries = q("""
        SELECT l.created_at AS "Date", l.txn_id AS "Transaction",
               CASE w.kind WHEN 'external' THEN 'External funding source'
                    WHEN 'user' THEN u.name ELSE initcap(w.kind) END AS "Account name",
               initcap(l.kind) AS "Type",
               CASE WHEN l.amount < 0 THEN -l.amount END AS "Debit",
               CASE WHEN l.amount > 0 THEN l.amount END AS "Credit"
        FROM ledger_entries l JOIN wallets w USING (wallet_id)
        LEFT JOIN users u ON u.user_id = w.user_id
        LEFT JOIN milestones m USING (milestone_id)
        WHERE m.contract_id = %s OR l.txn_id IN (
            SELECT d.txn_id FROM ledger_entries d JOIN wallets dw USING(wallet_id)
            WHERE dw.user_id = %s AND d.kind = 'deposit')
        ORDER BY l.entry_id
    """, (contract_id, client_id), schema=schema)
    if entries.empty:
        st.caption("No transfers yet.")
    else:
        table(entries, "Debit", "Credit")


def reconciliation():
    st.caption("External funding source records the other side of every deposit. Its negative balance equals the money supplied to wallets.")
    wallets = q("""
        SELECT wallet_id, CASE kind WHEN 'external' THEN 'External funding source'
             ELSE initcap(kind) END AS account, balance, ledger_sum, ok
        FROM v_wallet_reconciliation WHERE wallet_id <= 3 OR wallet_id IN
        (SELECT wallet_id FROM ledger_entries WHERE milestone_id IS NOT NULL)
        ORDER BY wallet_id LIMIT 50
    """)
    table(wallets, "balance", "ledger_sum")
