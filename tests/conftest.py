"""Route the entire pytest session, including accidental default connections, to the lab."""
import os

import psycopg2
import pytest

import db
from integrity_lab import lab_dsn, scratch

# Validate against the original app DSN before redirecting any test imports.
db.DSN = os.environ["DATABASE_URL"] = lab_dsn()


@pytest.fixture(autouse=True)
def schema(monkeypatch):
    dsn = lab_dsn()
    with scratch(committed=True) as (cur, name):
        monkeypatch.setattr(db, "connect", lambda **kw: psycopg2.connect(
            dsn, options=f"-c search_path={name}"))
        yield cur
        cur.execute("SELECT bool_and(ok) FROM v_wallet_reconciliation")
        assert cur.fetchone()[0]
        cur.execute("SELECT txn_id FROM ledger_entries GROUP BY txn_id HAVING sum(amount) <> 0")
        assert not cur.fetchall()
