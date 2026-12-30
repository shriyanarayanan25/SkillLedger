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


@pytest.mark.parametrize("role,uid", [("client", 1), ("freelancer", 2)])
def test_non_admin_refund_access(schema, role, uid):
    scenario(schema)
    schema.execute("SELECT fn_fund_milestone(1)")
    schema.connection.commit()
    app = AppTest.from_string("""
import streamlit as st
from db import q
from views.contracts import show_contract
show_contract(q("SELECT * FROM contracts"), q("SELECT * FROM milestones"))
""")
    user = {"id": uid, "role": role}
    app.session_state.user = user
    app.run()
    assert not app.exception
    assert not any("Refund" in b.label for b in app.button)

    # A direct invocation must be rejected even without the navigation filter.
    for source in ["from views.admin import refund_section; refund_section()",
                   "from views.simulation import action; action('Probe', 'fn_refund_milestone', (1,))"]:
        app = AppTest.from_string(source)
        app.session_state.user = user
        app.run()
        if app.button:
            app.button[0].click().run()
        assert not app.exception and "Only an admin" in app.error[0].value
    assert run("SELECT status FROM milestones") == ("funded",)


@pytest.mark.parametrize("mid", [0, 1])
def test_admin_confirmation(schema, mid):
    scenario(schema)
    schema.execute("SELECT fn_fund_milestone(1)")
    schema.connection.commit()
    app = AppTest.from_string("from views.admin import refund_section; refund_section()")
    app.session_state.user = {"role": "admin"}
    app.run()
    if mid:
        app.selectbox[1].select(mid).run()
    assert app.button[0].disabled
    app.checkbox[0].check().run()
    assert not app.button[0].disabled
    app.button[0].click().run()
    assert not app.error and not app.exception
    assert run("SELECT status FROM milestones") == ("refunded",)
    assert run("SELECT balance FROM wallets WHERE user_id=1") == (100,)


@pytest.mark.parametrize("role", ["client", "freelancer", "admin"])
def test_simulation_refund_access(schema, role):
    scenario(schema)
    schema.execute("SELECT fn_fund_milestone(1)")
    schema.connection.commit()
    app = AppTest.from_string("from views.simulation import payment_simulation; payment_simulation()")
    app.session_state.user = {"role": role}
    app.session_state.demo = (1, 2, 1, 1)
    app.run()
    assert not app.exception
    assert not any("dispute" in b.label.lower() for b in app.button)
    refund = [b for b in app.button if b.label == "Refund client"]
    assert bool(refund) == (role == "admin")
    if refund:
        refund[0].click().run()
        assert not app.exception and not app.error
        assert run("SELECT status FROM milestones") == ("refunded",)
