import os
from contextlib import closing, contextmanager

import pandas as pd
import psycopg2

DSN = os.getenv("DATABASE_URL", "postgresql://postgres:postgres@localhost:5432/skillledger")


def connect(autocommit=False, schema="public"):
    if schema not in ("public", "race_lab", "payment_lab"):
        raise ValueError("Unknown database schema")
    # Never fall through to public tables when a demo schema is absent.
    connection = psycopg2.connect(DSN, options=f"-c search_path={schema}")
    connection.autocommit = autocommit
    return connection


@contextmanager
def transaction(schema="public"):
    with closing(connect(schema=schema)) as connection, connection, connection.cursor() as cursor:
        yield cursor


def q(sql, params=None, *, schema="public"):
    with transaction(schema) as cursor:
        cursor.execute(sql, params)
        return pd.DataFrame(cursor.fetchall(), columns=[field.name for field in cursor.description])


def run(sql, params=None, *, schema="public"):
    with transaction(schema) as cursor:
        cursor.execute(sql, params)
        return cursor.fetchone() if cursor.description else None


def create_project(client, title, description, budget, vector, skills):
    if not skills:
        raise ValueError("Select at least one skill.")
    with transaction() as cursor:
        cursor.execute(
            "INSERT INTO projects(client_id,title,description,budget,desc_embedding) "
            "VALUES (%s,%s,%s,%s,%s) RETURNING project_id",
            (client, title, description, budget, vector),
        )
        pid = cursor.fetchone()[0]
        cursor.execute("INSERT INTO project_skills SELECT %s, skill_id FROM skills WHERE name=ANY(%s)",
                       (pid, skills))
        if cursor.rowcount != len(skills):
            raise ValueError("Skills changed. Refresh and choose them again.")
        return pid
