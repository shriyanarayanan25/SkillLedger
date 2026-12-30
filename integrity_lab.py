"""PostgreSQL lab isolation shared by the dashboard and the pytest fixtures."""
import os
from contextlib import closing, contextmanager
from pathlib import Path
from uuid import uuid4

import psycopg2
from psycopg2.extensions import make_dsn, parse_dsn

import db

ROOT = Path(__file__).resolve().parent
TEST_DB = "skillledger_test"


def lab_dsn(app_dsn=db.DSN):
    app_name = parse_dsn(app_dsn).get("dbname")
    dsn = os.getenv("TEST_DATABASE_URL") or make_dsn(app_dsn, dbname=TEST_DB)
    if not app_name or app_name == TEST_DB or parse_dsn(dsn).get("dbname") != TEST_DB:
        raise ValueError("Use a separate database named skillledger_test. Check DATABASE_URL and TEST_DATABASE_URL.")
    return dsn


def connect_lab():
    conn = psycopg2.connect(lab_dsn(), connect_timeout=5, options="-c search_path=public")
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database()")
            if cur.fetchone()[0] != TEST_DB:
                raise ValueError("Refusing to run outside skillledger_test.")
        conn.rollback()
        return conn
    except Exception:
        conn.close()
        raise


@contextmanager
def scratch(committed=False):
    """Only pytest workers need a committed schema. UI actions always roll back DDL and data."""
    name = "lab_" + uuid4().hex
    with closing(connect_lab()) as conn, conn.cursor() as cur:
        try:
            cur.execute("CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pgcrypto")
            cur.execute(f"CREATE SCHEMA {name}; SET search_path TO {name}, public")
            cur.execute((ROOT / "sql/01_schema.sql").read_text())
            cur.execute((ROOT / "sql/04_cancellation.sql").read_text())
            cur.execute(f"SET search_path TO {name}")
            if committed:
                conn.commit()
            yield cur, name
        finally:
            conn.rollback()
            if committed:
                cur.execute(f"DROP SCHEMA IF EXISTS {name} CASCADE")
                conn.commit()


def scenario(cur, amount=100):
    """A fresh schema gives deterministic IDs for the demonstration SQL."""
    cur.execute("""
        INSERT INTO users(name,email,role) VALUES
          ('Demo client','c@demo.test','client'),('Demo artist','a@demo.test','freelancer'),
          ('Second artist','b@demo.test','freelancer');
        INSERT INTO projects(client_id,title,budget) VALUES (1,'Artwork',%s);
        SELECT fn_accept_proposal(fn_submit_proposal(1,2,%s));
        INSERT INTO milestones(contract_id,title,amount) VALUES (1,'Artwork',%s);
        SELECT fn_deposit(1,%s)
    """, (amount, amount, amount, amount))


def rejection(cur, sql):
    """Force deferred checks to run before rolling back the attempted change."""
    cur.execute("SAVEPOINT attempt")
    try:
        cur.execute(sql)
        cur.execute("SET CONSTRAINTS ALL IMMEDIATE")
    except psycopg2.Error as exc:
        return exc.pgcode, exc.pgerror.strip()
    finally:
        cur.execute("ROLLBACK TO SAVEPOINT attempt")
    return None, "PostgreSQL accepted the change. The attempt was rolled back."
