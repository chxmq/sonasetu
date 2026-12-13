"""One job from first lot to confirmed payment, through the same functions the web app and the karigar's channel use."""
import sqlite3
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from sonasetu import db, service
from sonasetu.ledger import Refused

TODAY = service.today()


def shop(conn, cap_mg=120_000, karigar_phone="5550000002", shop_phone="5550000001", **terms):
    """A jeweller, a karigar with a gold limit, and a job at 3% wastage on issued gold and Rs 450 a gram.

    The default numbers are demo numbers (555...), which the simulated phone can answer and WhatsApp never gets.
    """
    jeweller = service.add_jeweller(conn, "Test Shop", shop_phone, "pw", "shop@upi")
    rel = service.add_karigar(conn, jeweller, "Ravi", karigar_phone, "hi", "karigar", cap_mg, "ravi@upi")
    job = service.create_job(conn, jeweller, rel, "Necklace", "plain", 9160, 300, "issued", "per_gram", 45_000,
                             terms.get("due", TODAY + timedelta(days=5)), terms.get("occasion"))
    karigar = conn.execute("SELECT karigar_id FROM relationship WHERE id = ?", (rel,)).fetchone()[0]
    return jeweller, rel, job, karigar


def confirm_all(conn, karigar):
    for (entry_id,) in conn.execute("SELECT id FROM entry_live WHERE ack IS NULL").fetchall():
        service.ack(conn, karigar, "entry", entry_id, "confirm")


def returned_job(conn):
    """100 g of 99.9 out; 105 g of work back with 2 g of stones testing 91.0; 3 g of scrap back. Loss is 0.425 g over."""
    jeweller, rel, job, karigar = shop(conn)
    service.add_entry(conn, jeweller, job, "issue", 100_000, 0, 9990, "declared")
    service.add_entry(conn, jeweller, job, "receipt", 105_000, 2_000, 9100, "xrf", pieces=4)
    service.add_entry(conn, jeweller, job, "scrap", 3_000, 0, 9160, "declared")
    return jeweller, rel, job, karigar


def test_gold_limit_blocks_a_lot_that_would_exceed_it(conn):
    jeweller, rel, job, _ = shop(conn)
    service.add_entry(conn, jeweller, job, "issue", 100_000, 0, 9990, "declared")
    assert service.exposure(conn, rel) == 99_900
    with pytest.raises(Refused, match="above your limit"):
        service.add_entry(conn, jeweller, job, "issue", 30_000, 0, 9990, "declared")
    service.update_karigar(conn, jeweller, rel, None)
    service.add_entry(conn, jeweller, job, "issue", 30_000, 0, 9990, "declared")
    assert service.exposure(conn, rel) == 129_870


def test_job_reconciles_in_fine_gold_and_settles(conn):
    jeweller, rel, job, karigar = returned_job(conn)
    rec = service.job_view(conn, jeweller, job)["rec"]
    assert (rec.issued, rec.finished, rec.scrap, rec.out, rec.allowance, rec.shortfall) == \
        (99_900, 93_730, 2_748, 3_422, 2_997, 425)

    with pytest.raises(Refused, match="not confirmed 3"):
        service.propose_settlement(conn, jeweller, job)
    confirm_all(conn, karigar)

    settlement = service.propose_settlement(conn, jeweller, job, bhav_paise_per_g=700_000)
    assert conn.execute("SELECT labour_paise, net_paise FROM settlement").fetchone()[:] == (4_635_000, 4_337_500)
    assert service.status(conn, job) == "settlement_sent"
    with pytest.raises(Refused, match="settlement"):
        service.add_entry(conn, jeweller, job, "scrap", 1_000, 0, 9160, "declared")
    with pytest.raises(Refused, match="not accepted"):
        service.record_payment(conn, jeweller, settlement, "upi", "UTR1")

    service.ack(conn, karigar, "settlement", settlement, "confirm")
    assert service.status(conn, job) == "to_pay"
    assert service.exposure(conn, rel) == 0  # the 0.425 g was turned into cash
    assert service.balances(conn, karigar) == [dict(jeweller="Test Shop", gold_mg=0, due_paise=4_337_500)]

    with pytest.raises(Refused, match="UTR"):
        service.record_payment(conn, jeweller, settlement, "upi", " ")
    service.record_payment(conn, jeweller, settlement, "upi", "UTR123")
    assert service.status(conn, job) == "payment_sent"
    payment = conn.execute("SELECT id FROM payment").fetchone()[0]
    service.ack(conn, karigar, "payment", payment, "confirm")
    assert service.status(conn, job) == "done"
    assert service.balances(conn, karigar)[0]["due_paise"] == 0


def test_without_a_bhav_the_gold_owed_stays_on_the_karigars_account(conn):
    jeweller, rel, job, karigar = returned_job(conn)
    confirm_all(conn, karigar)
    settlement = service.propose_settlement(conn, jeweller, job)
    service.ack(conn, karigar, "settlement", settlement, "confirm")
    assert service.exposure(conn, rel) == 425
    assert conn.execute("SELECT net_paise FROM settlement").fetchone()[0] == 4_635_000


def test_a_disputed_line_is_cancelled_and_written_again(conn):
    jeweller, rel, job, karigar = shop(conn)
    wrong = service.add_entry(conn, jeweller, job, "issue", 50_000, 0, 9990, "declared")
    service.ack(conn, karigar, "entry", wrong, "dispute", "I got 40 g")
    service.ack(conn, karigar, "entry", wrong, "dispute")  # a repeated tap changes nothing
    with pytest.raises(Refused, match="already been answered"):
        service.ack(conn, karigar, "entry", wrong, "confirm")
    with pytest.raises(Refused, match="Reason"):
        service.void_entry(conn, jeweller, wrong, " ")
    service.void_entry(conn, jeweller, wrong, "Weighed the wrong bar")
    with pytest.raises(Refused, match="cancelled"):
        service.ack(conn, karigar, "entry", wrong, "confirm")
    service.add_entry(conn, jeweller, job, "issue", 40_000, 0, 9990, "declared")
    assert service.exposure(conn, rel) == 39_960

    texts = [m["text"] for m in service.feed(conn, karigar)]
    assert "50.000 ग्राम" in texts[0] and "वेस्टेज 3.00%" in texts[0]
    assert texts[1] == "गलत है: I got 40 g"
    assert service.feed(conn, karigar)[0]["voided"] == "रद्द किया गया: Weighed the wrong bar"
    assert [m.get("open") for m in service.feed(conn, karigar)] == [False, None, True]


def test_nobody_touches_another_shops_or_another_karigars_rows(conn):
    jeweller, rel, job, karigar = shop(conn)
    entry = service.add_entry(conn, jeweller, job, "issue", 50_000, 0, 9990, "declared")
    other_shop = service.add_jeweller(conn, "Other Shop", "5550000009", "pw")
    other_rel = service.add_karigar(conn, other_shop, "Someone", "5550000008", "en", "karigar")
    other_karigar = conn.execute("SELECT karigar_id FROM relationship WHERE id = ?", (other_rel,)).fetchone()[0]

    for attempt in (lambda: service.job_view(conn, other_shop, job),
                    lambda: service.add_entry(conn, other_shop, job, "issue", 1_000, 0, 9990, "declared"),
                    lambda: service.void_entry(conn, other_shop, entry, "x"),
                    lambda: service.relationship(conn, other_shop, rel),
                    lambda: service.ack(conn, other_karigar, "entry", entry, "confirm"),
                    lambda: service.ack(conn, karigar, "entry", entry, "confirm", jeweller_id=other_shop),
                    lambda: service.ack(conn, karigar, "entry; DROP TABLE entry", entry, "confirm")):
        with pytest.raises(Refused):
            attempt()
    assert conn.execute("SELECT ack FROM entry_live").fetchone()[0] is None

    # The same karigar working for both shops is one person with two accounts.
    service.add_karigar(conn, other_shop, "Ravi", "+91 55500 00002", "hi", "karigar")
    assert [b["jeweller"] for b in service.balances(conn, karigar)] == ["Test Shop", "Other Shop"]
    assert [b["jeweller"] for b in service.balances(conn, karigar, jeweller)] == ["Test Shop"]


def test_ledger_rows_cannot_be_changed_or_deleted(conn):
    jeweller, _, job, _ = shop(conn)
    service.add_entry(conn, jeweller, job, "issue", 50_000, 0, 9990, "declared")
    for sql in ("UPDATE entry SET gross_mg = 1", "DELETE FROM entry", "UPDATE job SET wastage_bp = 0"):
        with pytest.raises(sqlite3.DatabaseError, match="never changed or deleted"):
            conn.execute(sql)


def test_dashboard_flags_overdue_work_and_silence(conn):
    jeweller, rel, job, karigar = shop(conn, due=TODAY - timedelta(days=3), occasion=TODAY - timedelta(days=5))
    service.add_entry(conn, jeweller, job, "issue", 50_000, 0, 9990, "declared")
    (row,) = service.dashboard(conn, jeweller, TODAY)
    assert (row["overdue"], row["days_to_due"], row["unanswered"], row["out_mg"]) == (True, -3, 1, 49_950)
    assert row["due_after_occasion"] and row["attention"]
    assert not service.dashboard(conn, jeweller, TODAY - timedelta(days=10))[0]["overdue"]
    assert service.dashboard(conn, jeweller, TODAY + timedelta(days=340))[0]["near_job_work_limit"]


# --- through the API ------------------------------------------------------------------------------

def test_the_api_needs_a_login(conn, client):
    shop(conn)
    assert client.get("/api/home").status_code == 401
    r = client.post("/api/login", json=dict(phone="5550000001", password="wrong"))
    assert r.status_code == 400 and r.json()["error"] == "Wrong phone number or password"
    assert client.get("/api/home").status_code == 401


def test_one_job_through_the_api(conn, client):
    jeweller, rel, _, _ = shop(conn)
    assert client.post("/api/login", json=dict(phone="5550000001", password="pw")).json()["name"] == "Test Shop"
    assert [k["name"] for k in client.get("/api/home").json()["karigars"]] == ["Ravi"]

    terms = dict(title="Bangles", work_type="plain", target_touch="91.6", wastage="2.5", basis="finished",
                 labour_basis="per_piece", labour="1200", due_date="2026-12-09", touch_method="declared")
    # A first lot above the limit is refused, and the job is not created either.
    r = client.post(f"/api/karigars/{rel}/jobs", json=dict(terms, gross="200", touch="99.9"))
    assert r.status_code == 400 and "above your limit" in r.json()["error"]
    assert conn.execute("SELECT COUNT(*) FROM job").fetchone()[0] == 1
    # A required box left out is refused with a message, not an error page; left empty, it is checked like any value.
    r = client.post(f"/api/karigars/{rel}/jobs", json=dict(terms, touch="99.9"))
    assert r.status_code == 422 and r.json() == {"error": "Fill in every required box."}
    r = client.post(f"/api/karigars/{rel}/jobs", json=dict(terms, gross="", touch="99.9"))
    assert r.status_code == 400 and r.json()["error"] == "Gross weight: enter a number"
    assert conn.execute("SELECT COUNT(*) FROM job").fetchone()[0] == 1

    job = client.post(f"/api/karigars/{rel}/jobs", json=dict(terms, gross="80", touch="99.9")).json()["id"]
    order = client.get(f"/api/orders/{job}").json()
    assert [(e["kind"], e["gross_mg"], e["ack"]) for e in order["entries"]] == [("issue", 80_000, None)]  # awaiting reply

    def answer_everything():
        for subject in db.CONFIRMABLE:
            for (sid,) in conn.execute(f"SELECT id FROM {subject}_live WHERE ack IS NULL").fetchall():
                r = client.post(f"/api/sim/{rel}/ack", json=dict(subject=subject, subject_id=sid, action="confirm"))
                assert r.json() == {"ok": True}

    phone = client.get(f"/api/sim/{rel}").json()
    assert phone["buttons"]["confirm"] == "सही है" and "80.000 ग्राम" in phone["feed"][0]["text"]
    answer_everything()
    assert client.get(f"/api/orders/{job}").json()["entries"][0]["ack"] == "confirm"
    client.post(f"/api/jobs/{job}/entries", json=dict(kind="receipt", gross="84.3", touch="91", touch_method="xrf", pieces="6"))
    client.post(f"/api/jobs/{job}/entries", json=dict(kind="scrap", gross="1.25", touch="91.6", touch_method="declared"))
    order = client.get(f"/api/orders/{job}").json()
    receipt, scrap = order["entries"][1:]
    assert receipt["touch_bp"] < order["job"]["target_touch_bp"] == 9160  # finished work came back below the agreed touch
    assert (receipt["pieces"], scrap["touch_method"]) == (6, "declared")  # the scrap was not tested
    answer_everything()

    assert client.post(f"/api/jobs/{job}/settlement", json=dict(bhav="7000")).status_code == 200
    order = client.get(f"/api/orders/{job}").json()
    assert order["status"] == "settlement_sent" and order["settlement"]["ack"] is None and order["upi"] is None
    answer_everything()
    order = client.get(f"/api/orders/{job}").json()
    assert order["status"] == "to_pay"
    assert order["upi"]["link"].startswith("upi://pay?pa=ravi%40upi")  # labour 7,200 less 0.144 g at 7,000 = 6,192
    assert "am=6192.00" in order["upi"]["link"] and order["upi"]["qr"].startswith("data:image/svg+xml")

    client.post("/api/settlements/1/payment", json=dict(mode="upi", ref="UTR42"))
    answer_everything()
    assert service.status(conn, job) == "done"
    assert "Bangles" not in [o["title"] for o in client.get("/api/home").json()["orders"]]  # finished jobs leave the home screen


def test_a_shop_cannot_open_another_shops_rows(conn, client):
    _, rel, job, _ = shop(conn)
    service.add_jeweller(conn, "Other Shop", "5550000009", "pw2")
    client.post("/api/login", json=dict(phone="5550000009", password="pw2"))
    for path in (f"/api/orders/{job}", f"/api/karigars/{rel}", f"/api/sim/{rel}"):
        r = client.get(path)
        assert r.status_code == 400 and "not found" in r.json()["error"], path
