"""Real PostgreSQL tests. Each case owns a disposable schema, including worker sessions."""
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import psycopg2
import pytest

import db
from db import run


@pytest.fixture
def contract():
    run("INSERT INTO users(name,email,role) VALUES ('Client','c','client'),('Artist','a','freelancer')")
    run("INSERT INTO projects(client_id,title,budget) VALUES (1,'Artwork',100)")
    return run("SELECT fn_accept_proposal(fn_submit_proposal(1,2,100))")[0]


def add(cid, amount=100):
    return run("INSERT INTO milestones(contract_id,title,amount) VALUES (%s,'Draft',%s) RETURNING milestone_id",
               (cid, amount))[0]


@pytest.fixture
def funded(contract):
    mid = add(contract)
    run("SELECT fn_deposit(1,100)")
    run("SELECT fn_fund_milestone(%s)", (mid,))
    return mid


def balances():
    return run("SELECT array_agg(balance ORDER BY wallet_id) FROM wallets")[0]


def test_fund(funded):
    assert balances() == [-100, 100, 0, 0, 0]
    with pytest.raises(psycopg2.Error, match="not pending"):
        run("SELECT fn_fund_milestone(%s)", (funded,))


def test_release(funded):
    run("SELECT fn_release_milestone(%s)", (funded,))
    assert balances() == [-100, 0, 5, 0, 95]
    assert run("SELECT status FROM contracts") == ("completed",)
    run("INSERT INTO reviews(contract_id,reviewer_id,reviewee_id,stars) VALUES (1,1,2,5)")


def test_refund(funded):
    run("SELECT fn_refund_milestone(%s)", (funded,))
    assert balances() == [-100, 0, 0, 100, 0]
    assert run("SELECT status FROM milestones") == ("refunded",)
    with pytest.raises(psycopg2.Error, match="not funded"):
        run("SELECT fn_release_milestone(%s)", (funded,))


def test_dispute(funded):
    run("SELECT fn_open_dispute(%s,1,'Missing file')", (funded,))
    with pytest.raises(psycopg2.Error, match="dispute"):
        run("SELECT fn_release_milestone(%s)", (funded,))
    run("SELECT fn_resolve_dispute(%s)", (funded,))
    run("SELECT fn_release_milestone(%s)", (funded,))
    assert balances()[-1] == 95


def test_insufficient_funds(contract):
    mid = add(contract)
    with pytest.raises(psycopg2.Error, match="insufficient"):
        run("SELECT fn_fund_milestone(%s)", (mid,))
    assert run("SELECT count(*) FROM ledger_entries") == (0,)


def compete(action, expected_error):
    gate = Barrier(2)

    def worker(_):
        gate.wait(timeout=10)
        try:
            action()
            return True
        except psycopg2.Error as error:
            assert expected_error in str(error)
            return False

    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(worker, range(2))) == 1


def test_concurrent_release(funded):
    compete(lambda: run("SELECT fn_release_milestone(%s)", (funded,)), "not funded")
    assert balances()[-1] == 95


def test_concurrent_budget(contract):
    compete(lambda: add(contract, 60), "exceeds")
    assert run("SELECT sum(amount) FROM milestones") == (60,)


def test_ledger_balance_and_immutability(funded):
    with pytest.raises(psycopg2.Error, match="unbalanced"):
        run("INSERT INTO ledger_entries(txn_id,wallet_id,amount,kind) VALUES(gen_random_uuid(),1,1,'deposit')")
    for sql in ("DELETE FROM ledger_entries", "UPDATE ledger_entries SET amount=1"):
        with pytest.raises(psycopg2.Error, match="append-only"):
            run(sql)


def test_unsafe_release_isolated(funded):
    with pytest.raises(psycopg2.Error, match="race lab"):
        run("SELECT fn_release_milestone(%s,false)", (funded,))


def test_premature_review(funded):
    with pytest.raises(psycopg2.Error, match="completed contract"):
        run("INSERT INTO reviews(contract_id,reviewer_id,reviewee_id,stars) VALUES (1,1,2,5)")


def test_mixed_refund_and_release(contract):
    first, last = add(contract, 40), add(contract, 60)
    run("SELECT fn_deposit(1,100)")
    for mid in (first, last):
        run("SELECT fn_fund_milestone(%s)", (mid,))
    run("SELECT fn_refund_milestone(%s)", (first,))
    run("SELECT fn_release_milestone(%s)", (last,))
    assert run("SELECT status FROM contracts") == ("cancelled",)
    assert balances() == [-100, 0, 3, 40, 57]


def test_funded_amount_is_fixed(funded):
    with pytest.raises(psycopg2.Error, match="cannot change"):
        run("UPDATE milestones SET amount=1 WHERE milestone_id=%s", (funded,))


def test_post_rolls_back_on_unknown_skill():
    run("INSERT INTO users(name,email,role) VALUES ('Client','c','client')")
    with pytest.raises(ValueError, match="Skills changed"):
        db.create_project(1, "Artwork", "", 100, None, ["Unknown"])
    assert run("SELECT count(*) FROM projects") == (0,)


def test_small_fee_rounds_to_zero(contract):
    mid = add(contract, 0.01)
    run("SELECT fn_deposit(1,0.01)")
    run("SELECT fn_fund_milestone(%s)", (mid,))
    run("SELECT fn_release_milestone(%s)", (mid,))
    assert run("SELECT balance = 0.01 FROM wallets WHERE user_id=2")[0]


def test_refund_frees_budget_for_competing_inserts(contract):
    mid = add(contract, 60)
    add(contract, 40)
    run("SELECT fn_deposit(1,60)")
    run("SELECT fn_fund_milestone(%s)", (mid,))
    run("SELECT fn_refund_milestone(%s)", (mid,))
    compete(lambda: add(contract, 60), "exceeds")
    assert run("SELECT sum(amount) FROM milestones WHERE status <> 'refunded'") == (100,)


@pytest.mark.parametrize("action", ["refund", "release"])
def test_refund_rejected_after_settlement(funded, action):
    run(f"SELECT fn_{action}_milestone(%s)", (funded,))
    before = balances()
    with pytest.raises(psycopg2.Error, match="Only funded"):
        run("SELECT fn_refund_milestone(%s)", (funded,))
    assert balances() == before


def test_database_isolation():
    assert run("SELECT current_database()") == ("skillledger_test",)


def test_cancel_preserves_release_and_blocks_future_payments(contract):
    paid, first, second, pending = [add(contract, amount) for amount in (20, 30, 40, 10)]
    run("SELECT fn_deposit(1,100)")
    for mid in (paid, first, second):
        run("SELECT fn_fund_milestone(%s)", (mid,))
    run("SELECT fn_release_milestone(%s)", (paid,))
    with pytest.raises(psycopg2.Error, match="Funding changed"):
        run("SELECT fn_cancel_contract(%s,%s)", (contract, [first]))
    run("SELECT fn_cancel_contract(%s,%s)", (contract, [first, second]))
    assert run("SELECT status FROM contracts") == ("cancelled",)
    assert run("SELECT status FROM projects") == ("cancelled",)
    assert run("SELECT array_agg(status ORDER BY milestone_id) FROM milestones")[0] == [
        "released", "refunded", "refunded", "pending"]
    with pytest.raises(psycopg2.Error, match="active contract"):
        run("SELECT fn_fund_milestone(%s)", (pending,))
    with pytest.raises(psycopg2.Error, match="not funded"):
        run("SELECT fn_release_milestone(%s)", (first,))
    assert balances() == [-100, 0, 1, 80, 19]


def test_cancel_rolls_back_every_refund_on_error(contract):
    run("SELECT fn_deposit(1,100)")
    for _ in range(2):
        run("SELECT fn_fund_milestone(%s)", (add(contract, 50),))
    run("ALTER TABLE ledger_entries ADD CONSTRAINT reject_second CHECK (kind <> 'refund' OR milestone_id <> 2)")
    with pytest.raises(psycopg2.Error, match="reject_second"):
        run("SELECT fn_cancel_contract(%s)", (contract,))
    assert run("SELECT count(*) FROM milestones WHERE status='funded'") == (2,)
    assert run("SELECT count(*) FROM ledger_entries WHERE kind='refund'") == (0,)
    assert run("SELECT status FROM contracts") == ("active",)
    assert balances() == [-100, 100, 0, 0, 0]
