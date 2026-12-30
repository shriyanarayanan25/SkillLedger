"""Destructive fresh setup for an empty lab database only."""
from pathlib import Path

from db import transaction


def setup():
    with transaction() as cur:
        for schema in ("race_lab", "payment_lab", "public"):
            cur.execute(f"DROP SCHEMA IF EXISTS {schema} CASCADE; CREATE SCHEMA {schema}")
        for schema in ("public", "race_lab", "payment_lab"):
            # pgvector and pgcrypto are installed once in public.
            cur.execute(f"SET LOCAL search_path TO {schema}, public")
            cur.execute(Path("sql/01_schema.sql").read_text())
            cur.execute(Path("sql/04_cancellation.sql").read_text())
            if schema == "public":
                cur.execute(Path("sql/02_matching.sql").read_text())


if __name__ == "__main__":
    setup()
    print("Schema ready. Next run python seed.py --scale 0.05")
