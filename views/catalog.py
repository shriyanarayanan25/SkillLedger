"""Read-only catalog views of the marketplace schema."""
from collections import defaultdict
import json

import streamlit as st

from db import q

MODULES = {
    "Users and skills": {"users", "skills", "demo_logins", "skill_relations", "freelancer_skills"},
    "Projects and contracts": {"projects", "project_skills", "proposals", "contracts", "milestones",
                               "reviews", "disputes", "status_transitions"},
    "Wallets and ledger": {"users", "wallets", "ledger_entries", "milestones", "contracts"},
    "All tables": None,
}


def catalog():
    return q("""
        SELECT t.relname AS relation, a.attname AS field, format_type(a.atttypid,a.atttypmod) AS datatype,
               k.contype AS key_type, r.relname AS target, b.attname AS target_field,
               k.conname AS constraint_name
        FROM pg_class t JOIN pg_attribute a ON a.attrelid=t.oid
        LEFT JOIN pg_constraint k ON k.conrelid=t.oid AND k.contype IN ('p','u','f')
                                 AND a.attnum=ANY(k.conkey)
        LEFT JOIN pg_class r ON r.oid=k.confrelid
        LEFT JOIN pg_attribute b ON b.attrelid=r.oid AND b.attnum=k.confkey[array_position(k.conkey,a.attnum)]
        WHERE t.relnamespace='public'::regnamespace AND t.relkind IN ('r','p')
          AND a.attnum>0 AND NOT a.attisdropped
        ORDER BY t.relname,a.attnum,k.contype
    """)


def diagram(rows, module):
    visible = set(rows.relation)
    if MODULES[module] is not None:
        visible &= MODULES[module]
    keys = {"p": "PK", "u": "UQ", "f": "FK"}
    fields = defaultdict(dict)
    edges = []
    for row in rows.itertuples():
        if row.relation not in visible:
            continue
        columns = fields[row.relation]
        columns.setdefault(row.field, [])
        if row.key_type in keys:
            columns[row.field].append(keys[row.key_type])
        if row.target in visible:
            edges.append((row.relation, row.target, row.field))
    dot = ['digraph schema {', 'rankdir=LR;', 'node [shape=box,style=rounded,color="#087448"];']
    for name, columns in fields.items():
        lines = [name] + [f"{'/'.join(tags)}  {field}" for field, tags in columns.items() if tags]
        dot.append(f'{json.dumps(name)} [label={json.dumps(chr(10).join(lines))}];')
    for source, target, field in edges:
        dot.append(f'{json.dumps(source)} -> {json.dumps(target)} [label={json.dumps(field)}];')
    return "\n".join(dot + ["}"])


def render():
    module = st.selectbox("Schema module", list(MODULES))
    rows = catalog()
    if rows.empty:
        st.info("No public tables found.")
        return
    st.caption("Live PostgreSQL catalog · PK primary key · FK foreign key · UQ unique key. Arrows point to referenced tables.")
    st.graphviz_chart(diagram(rows, module), width="stretch")
    with st.expander("Columns and key relationships"):
        if MODULES[module] is not None:
            rows = rows[rows.relation.isin(MODULES[module])]
        st.dataframe(rows.replace({"key_type": {"p": "PK", "u": "UQ", "f": "FK"}}),
                     hide_index=True, width="stretch")
