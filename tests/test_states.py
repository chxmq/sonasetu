"""Every jeweller action in every state a job can be in: allowed, or refused with a message. And no race past the limit."""
import sqlite3
import threading

import pytest

from sonasetu import db, service
from sonasetu.ledger import Refused
from test_flow import confirm_all, returned_job, shop

STATES = ("open", "settlement_sent", "settlement_disputed", "to_pay", "payment_sent", "payment_disputed", "done")


def job_in(conn, state):
    """A job brought to the given state. Returns (jeweller, karigar, job, settlement or None, payment or None)."""
    jeweller, _, job, karigar = returned_job(conn)
    confirm_all(conn, karigar)
    settlement = payment = None
    if state != "open":
        settlement = service.propose_settlement(conn, jeweller, job, bhav_paise_per_g=700_000)
    if state == "settlement_disputed":
        service.ack(conn, karigar, "settlement", settlement, "dispute")
    if state in ("to_pay", "payment_sent", "payment_disputed", "done"):
        service.ack(conn, karigar, "settlement", settlement, "confirm")
    if state in ("payment_sent", "payment_disputed", "done"):
        service.record_payment(conn, jeweller, settlement, "upi", "UTR1")
        payment = conn.execute("SELECT id FROM payment").fetchone()[0]
    if state == "payment_disputed":
        service.ack(conn, karigar, "payment", payment, "dispute")
    if state == "done":
        service.ack(conn, karigar, "payment", payment, "confirm")
    assert service.status(conn, job) == state
    return jeweller, karigar, job, settlement, payment


ACTIONS = {
    "add a line": (lambda c, j, k, job, s, p: service.add_entry(c, j, job, "scrap", 500, 0, 9160, "declared"), {"open"}),
    "cancel a line": (lambda c, j, k, job, s, p: service.void_entry(c, j, c.execute("SELECT MIN(id) FROM entry").fetchone()[0], "x"), {"open"}),
    "send a settlement": (lambda c, j, k, job, s, p: service.propose_settlement(c, j, job), {"open"}),
    "cancel the settlement": (lambda c, j, k, job, s, p: service.void_settlement(c, j, s or 0, "x"), {"settlement_sent", "settlement_disputed"}),
    "record a payment": (lambda c, j, k, job, s, p: service.record_payment(c, j, s or 0, "cash", None), {"to_pay"}),
    "cancel the payment": (lambda c, j, k, job, s, p: service.void_payment(c, j, p or 0, "x"), {"payment_sent", "payment_disputed"}),
}


@pytest.mark.parametrize("state", STATES)
@pytest.mark.parametrize("action", list(ACTIONS))
def test_every_action_in_every_state(conn, state, action):
    jeweller, karigar, job, settlement, payment = job_in(conn, state)
    run, allowed_in = ACTIONS[action]
    if state in allowed_in:
        run(conn, jeweller, karigar, job, settlement, payment)
    else:
        with pytest.raises(Refused):
            run(conn, jeweller, karigar, job, settlement, payment)


def test_a_refused_write_queues_no_message(conn):
    jeweller, rel, job, _ = shop(conn, cap_mg=10_000)
    before = conn.execute("SELECT COUNT(*) FROM message").fetchone()[0]
    with pytest.raises(Refused):
        service.add_entry(conn, jeweller, job, "issue", 50_000, 0, 9990, "declared")
    assert conn.execute("SELECT COUNT(*) FROM message").fetchone()[0] == before


def test_each_write_queues_one_message_for_the_karigar(conn):
    jeweller, _, job, karigar = returned_job(conn)
    rows = conn.execute("SELECT kind, subject, phone, buttons FROM message ORDER BY id").fetchall()
    assert [(r["kind"], r["subject"], r["phone"]) for r in rows] == [("ledger", "entry", "915550000002")] * 3
    assert '"ack:entry:1:confirm"' in rows[0]["buttons"]
    service.void_entry(conn, jeweller, 3, "Weighed twice")
    last = conn.execute("SELECT body, buttons FROM message ORDER BY id DESC").fetchone()
    assert last["body"].startswith("रद्द किया गया: Weighed twice") and last["buttons"] is None


def test_two_shops_giving_gold_at_once_cannot_pass_the_limit(conn):
    """Two requests that each fit under the limit, but not together. Exactly one may succeed."""
    jeweller, rel, job, _ = shop(conn, cap_mg=100_000)
    barrier, results = threading.Barrier(2), []

    def give():
        c = db.connect()
        try:
            barrier.wait()
            c.execute("BEGIN IMMEDIATE")  # what every write request does
            service.add_entry(c, jeweller, job, "issue", 60_000, 0, 9990, "declared")
            c.execute("COMMIT")
            results.append("given")
        except Refused:
            c.execute("ROLLBACK")
            results.append("refused")
        except sqlite3.OperationalError as e:
            results.append(f"locked: {e}")
        finally:
            c.close()

    threads = [threading.Thread(target=give) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["given", "refused"]
    assert service.exposure(conn, rel) == 59_940
