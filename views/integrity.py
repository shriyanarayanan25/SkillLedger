from datetime import datetime, timezone
from pathlib import Path
import os
import subprocess
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

import pandas as pd
import psycopg2
import streamlit as st

from db import q
from integrity_lab import ROOT, rejection, scenario, scratch, lab_dsn
from money import money, table
from views import catalog
from views.session import require_admin


# The last two fields identify the expected SQLSTATE and diagnostic text.
RULES = {
    "Milestone limit": (
        "Pending, funded and released amounts together cannot exceed the accepted bid. Refunds free budget.",
        "trg_limit_milestones",
        "INSERT INTO milestones(contract_id,title,amount) VALUES (1,'Extra work',1);",
        "P0001", "exceeds remaining"),
    "No overdraft": (
        "Only the external funding source can have a negative balance.",
        "wallets_check", "UPDATE wallets SET balance=-1 WHERE user_id=1;",
        "23514", "wallets_check"),
    "Balanced ledger": (
        "All signed entries for one transaction must sum to zero. This attempt forces the deferred check immediately.",
        "trg_ledger_balanced",
        "INSERT INTO ledger_entries(txn_id,wallet_id,amount,kind) VALUES(gen_random_uuid(),1,-1,'deposit');",
        "P0001", "unbalanced ledger"),
    "One accepted proposal": (
        "A project can have many offers but only one accepted offer.",
        "uq_one_accepted_proposal",
        "INSERT INTO proposals(project_id,freelancer_id,bid,status) VALUES (1,3,100,'accepted');",
        "23505", "uq_one_accepted_proposal"),
    "Legal status changes": (
        "A pending milestone must be funded before it can be released. The trigger checks the transition table.",
        "trg_milestone_status", "UPDATE milestones SET status='released' WHERE milestone_id=1;",
        "P0001", "illegal milestone status transition"),
    "Append-only ledger": (
        "Existing entries cannot be edited or deleted. Corrections need a new transaction.",
        "trg_ledger_immutable", "UPDATE ledger_entries SET amount=1 WHERE wallet_id=1;",
        "P0001", "append-only"),
}


def enforcement_sql():
    rows = q("""
        SELECT t.tgname AS name, pg_get_triggerdef(t.oid,true) || E';\n\n' ||
               pg_get_functiondef(t.tgfoid) AS definition
        FROM pg_trigger t JOIN pg_class c ON c.oid=t.tgrelid
        WHERE c.relnamespace='public'::regnamespace AND NOT t.tgisinternal
        UNION ALL
        SELECT conname, 'ALTER TABLE wallets ADD CONSTRAINT ' || quote_ident(conname) || ' ' ||
               pg_get_constraintdef(oid) || ';' FROM pg_constraint WHERE conrelid='public.wallets'::regclass
        UNION ALL
        SELECT indexname, indexdef || ';' FROM pg_indexes WHERE schemaname='public' AND tablename='proposals'
    """)
    return dict(zip(rows.name, rows.definition))


def checks():
    st.caption("Each attempt starts with a ₹100.00 contract fully allocated to a pending milestone in skillledger_test. All changes roll back.")
    definitions = enforcement_sql()
    for title, (description, name, sql, code, fragment) in RULES.items():
        with st.expander(title):
            st.write(description)
            if name in definitions:
                st.code(definitions[name], language="sql")
            else:
                st.warning("This rule was not found in the marketplace schema.")
            st.caption("Attempt in the test database")
            st.code(sql, language="sql")
            if st.button("Try to break it", key=name):
                with scratch() as (cur, _):
                    scenario(cur)
                    state, message = rejection(cur, sql)
                st.session_state[f"attempt_{name}"] = (state, message)
            result = st.session_state.get(f"attempt_{name}")
            if result:
                state, message = result
                if state == code and fragment in message:
                    st.success(f"Rejected by PostgreSQL · SQLSTATE {state} · rolled back")
                else:
                    st.error("The expected rule did not reject the attempt. All changes were rolled back.")
                st.code(message, language="text")


def snapshot(cur):
    cur.execute("""
        SELECT CASE kind WHEN 'user' THEN name ELSE initcap(kind) END, balance
        FROM wallets LEFT JOIN users USING(user_id)
        WHERE wallet_id IN (2,3) OR user_id IN (1,2) ORDER BY wallet_id
    """)
    balances = dict(cur.fetchall())
    cur.execute("""
        SELECT initcap(l.kind), COALESCE(u.name, CASE w.kind WHEN 'external' THEN 'External funding source'
            ELSE initcap(w.kind) END), CASE WHEN amount<0 THEN -amount END, CASE WHEN amount>0 THEN amount END
        FROM ledger_entries l JOIN wallets w USING(wallet_id) LEFT JOIN users u USING(user_id)
        ORDER BY entry_id
    """)
    return balances, pd.DataFrame(cur.fetchall(), columns=["Type", "Account", "Debit", "Credit"])


def refund_history(amount, stage):
    require_admin()
    # Replay only the selected steps in one rollback-only transaction. No shared demo balances.
    with scratch() as (cur, _):
        scenario(cur, amount)
        history = {"Before locking": snapshot(cur)}
        if stage != "pending":
            cur.execute("SELECT fn_fund_milestone(1)")
            history["Locked"] = snapshot(cur)
        error = None
        if stage in ("refunded", "released"):
            if stage == "refunded":
                cur.execute("SELECT fn_refund_milestone(1)")
            else:
                cur.execute("SELECT fn_release_milestone(1)")
            cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
            history[stage.title()] = snapshot(cur)
            error = rejection(cur, "SELECT fn_refund_milestone(1)")
        return history, error


def refunds():
    st.caption("Each step replays in skillledger_test and rolls back. Choose Release to compare it with a refund.")
    options = {"Logo draft": 100, "Landing page": 750, "Final artwork": 1500}
    label = st.selectbox("Demo milestone", list(options), format_func=lambda k: f"{k} · {money(options[k])}")
    key = f"refund_stage_{label}"
    stage = st.session_state.get(key, "pending")
    buttons = st.columns(4)
    for col, (title, required, target) in zip(buttons, [
        ("Lock funds", "pending", "funded"), ("Refund", "funded", "refunded"),
        ("Release", "funded", "released"), ("Reset", stage, "pending"),
    ]):
        col.button(title, disabled=stage != required, key=f"refund_{title}",
                   on_click=st.session_state.update, args=({key: target},))
    history, error = refund_history(options[label], stage)
    st.subheader("Account balances")
    balances = pd.DataFrame({step: data[0] for step, data in history.items()})
    table(balances.rename_axis("Account").reset_index(), *history)
    if error:
        code, message = error
        reason = "Second refund" if stage == "refunded" else "Refund after release"
        if code == "P0001" and "Only funded milestones" in message:
            st.success(f"{reason} rejected by PostgreSQL")
        else:
            st.error(f"{reason} did not produce the expected rejection.")
        st.code(message, language="text")
    st.subheader("Ledger entries")
    for step, (_, entries) in reversed(history.items()):
        with st.expander(step, expanded=step == list(history)[-1]):
            table(entries, "Debit", "Credit")


def run_tests():
    env = dict(os.environ, TEST_DATABASE_URL=lab_dsn(), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    env.pop("PYTEST_ADDOPTS", None)
    with TemporaryDirectory() as folder:
        report = Path(folder) / "tests.xml"
        proc = subprocess.run(
            [sys.executable, "-m", "pytest", "-q", "tests", f"--junitxml={report}"],
            cwd=ROOT, env=env, capture_output=True, text=True, timeout=120,
        )
        rows = []
        if report.exists():
            for case in ElementTree.parse(report).iter("testcase"):
                issues = [item for item in case if item.tag in ("error", "failure", "skipped")]
                outcome = "Pass" if not issues else ("Skipped" if issues[0].tag == "skipped" else "Fail")
                details = "\n".join(item.text or item.get("message", "") for item in issues)
                rows.append((case.get("name"), outcome, float(case.get("time")), details))
        return datetime.now(timezone.utc), rows, proc.returncode, proc.stdout + proc.stderr


def results():
    st.caption("Runs the repository’s pytest suite in skillledger_test. Results are retained for this session.")
    if st.button("Run tests", type="primary"):
        with st.spinner("Running pytest…"):
            try:
                st.session_state.lab_results = run_tests()
            except subprocess.TimeoutExpired:
                st.error("Pytest timed out after 120 seconds.")
    if "lab_results" not in st.session_state:
        st.info("No test run yet.")
        return
    timestamp, rows, exit_code, output = st.session_state.lab_results
    st.caption(f"Last run · {timestamp:%Y-%m-%d %H:%M:%S UTC}")
    if exit_code or not rows:
        st.error(f"Pytest exited with code {exit_code}. See the report below.")
    else:
        st.success(f"{sum(row[1] == 'Pass' for row in rows)} of {len(rows)} tests passed.")
    st.dataframe(pd.DataFrame(rows, columns=["Test", "Result", "Seconds", "Details"]),
                 hide_index=True, width="stretch")
    for name, _, _, details in rows:
        if details:
            with st.expander(name):
                st.code(details, language="text")
    if exit_code and not any(r[-1] for r in rows):
        st.code(output, language="text")


def render():
    st.header("Database Design & Integrity")
    tabs = st.tabs(["ER Diagram", "Integrity Checks", "Refunds", "Test Results"])
    for tab, show in zip(tabs, (catalog.render, checks, refunds, results)):
        with tab:
            try:
                show()
            except psycopg2.OperationalError:
                st.error("Database unavailable. Check the marketplace and skillledger_test connections in the README.")
