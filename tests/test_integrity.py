import pytest
from streamlit.testing.v1 import AppTest

from db import run
from integrity_lab import lab_dsn, rejection, scenario
from views.integrity import RULES


@pytest.mark.parametrize("rule", RULES)
def test_rejected_operation(schema, rule):
    _, _, attempt, code, expected = RULES[rule]
    scenario(schema)
    state, message = rejection(schema, attempt)
    assert state == code
    assert expected in message
    schema.execute("SELECT count(*) FROM ledger_entries")
    assert schema.fetchone() == (2,)


def test_refuse_marketplace_as_test_database(monkeypatch):
    monkeypatch.setenv("TEST_DATABASE_URL", "postgresql:///skillledger")
    with pytest.raises(ValueError, match="separate"):
        lab_dsn("postgresql:///skillledger")


def test_contract_refund_button(schema):
    scenario(schema)
    schema.execute("SELECT fn_fund_milestone(1)")
    schema.connection.commit()
    app = AppTest.from_string("""
import streamlit as st
from db import q
from views.contracts import show_contract
show_contract(q("SELECT * FROM contracts"), q("SELECT * FROM milestones"))
""")
    app.session_state.user = {"id": 2, "role": "freelancer"}
    app.run()
    assert next(b for b in app.button if b.label == "Refund client").disabled
    app.session_state.user = {"id": 1, "role": "client"}
    app.run()
    button = next(b for b in app.button if b.label == "Refund client")
    assert not button.disabled
    button.click().run()
    assert not app.error and not app.exception
    assert run("SELECT status FROM milestones") == ("refunded",)
    assert run("SELECT balance FROM wallets WHERE user_id=1") == (100,)
