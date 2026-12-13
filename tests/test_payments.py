"""Paying a settlement in parts, clearing gold owed with gold, and bringing an older database up to date."""
import sqlite3
from pathlib import Path

import pytest

from sonasetu import db, service
from sonasetu.ledger import Refused
from test_flow import confirm_all, returned_job
from test_web import login


def accepted(conn, bhav=700_000):
    """The returned job settled and accepted: with a rate, Rs 43,375 due to the karigar; without one,
    Rs 46,350 labour due and 0.425 g fine gold owed by him."""
    jeweller, rel, job, karigar = returned_job(conn)
    confirm_all(conn, karigar)
    settlement = service.propose_settlement(conn, jeweller, job, bhav_paise_per_g=bhav)
    service.ack(conn, karigar, "settlement", settlement, "confirm")
    return jeweller, rel, job, karigar, settlement


def last_payment(conn):
    return conn.execute("SELECT id FROM payment ORDER BY id DESC").fetchone()[0]


def test_a_settlement_can_be_paid_in_parts(conn):
    jeweller, rel, job, karigar, settlement = accepted(conn)
    service.record_payment(conn, jeweller, settlement, "upi", "UTR1", 20_000_00)
    with pytest.raises(Refused, match="not answered the last payment"):
        service.record_payment(conn, jeweller, settlement, "cash", None, 1_00)
    service.ack(conn, karigar, "payment", last_payment(conn), "confirm")
    assert service.status(conn, job) == "to_pay"
    assert service.balances(conn, karigar)[0]["due_paise"] == 43_375_00 - 20_000_00
    with pytest.raises(Refused, match="At most ₹23,375.00"):
        service.record_payment(conn, jeweller, settlement, "cash", None, 30_000_00)
    service.record_payment(conn, jeweller, settlement, "cash", None)  # the rest
    service.ack(conn, karigar, "payment", last_payment(conn), "confirm")
    assert service.status(conn, job) == "done"
    assert service.balances(conn, karigar)[0]["due_paise"] == 0


def test_a_disputed_part_payment_is_cancelled_and_recorded_again(conn):
    jeweller, rel, job, karigar, settlement = accepted(conn)
    service.record_payment(conn, jeweller, settlement, "upi", "UTR1", 10_000_00)
    service.ack(conn, karigar, "payment", last_payment(conn), "dispute", "I got 9,000")
    assert service.status(conn, job) == "payment_disputed"
    with pytest.raises(Refused, match="Cancel it first"):
        service.record_payment(conn, jeweller, settlement, "upi", "UTR2", 9_000_00)
    service.void_payment(conn, jeweller, last_payment(conn), "Wrong amount")
    service.record_payment(conn, jeweller, settlement, "upi", "UTR1", 9_000_00)
    service.ack(conn, karigar, "payment", last_payment(conn), "confirm")
    assert service.balances(conn, karigar)[0]["due_paise"] == 43_375_00 - 9_000_00


def test_gold_owed_after_a_settlement_is_cleared_with_gold(conn):
    jeweller, rel, job, karigar, settlement = accepted(conn, bhav=None)
    assert service.exposure(conn, rel) == 425  # he owes 0.425 g, kept as gold
    with pytest.raises(Refused, match="At most 0.425 g"):
        service.record_payment(conn, jeweller, settlement, "gold", None, 500)
    service.record_payment(conn, jeweller, settlement, "gold", None, 300)
    service.ack(conn, karigar, "payment", last_payment(conn), "confirm")
    assert service.exposure(conn, rel) == 125
    service.record_payment(conn, jeweller, settlement, "cash", None)  # the labour
    service.ack(conn, karigar, "payment", last_payment(conn), "confirm")
    assert service.status(conn, job) == "to_pay"  # 0.125 g still owed
    service.record_payment(conn, jeweller, settlement, "gold", None)
    service.ack(conn, karigar, "payment", last_payment(conn), "confirm")
    assert service.status(conn, job) == "done" and service.exposure(conn, rel) == 0
    with pytest.raises(Refused, match="No gold is owed"):
        service.record_payment(conn, jeweller, settlement, "gold", None, 1)


def test_the_karigars_message_for_a_gold_payment(conn):
    jeweller, rel, job, karigar, settlement = accepted(conn, bhav=None)
    service.record_payment(conn, jeweller, settlement, "gold", None, 300)
    assert "आपसे 0.300 ग्राम शुद्ध सोना मिल गया है" in conn.execute(
        "SELECT body FROM message ORDER BY id DESC").fetchone()[0]


def test_paying_in_parts_from_the_order_screen(conn, client):
    jeweller, rel, job, karigar, settlement = accepted(conn)
    login(client)
    order = client.get(f"/api/orders/{job}").json()
    assert order["karigar"]["name"] == "Ravi" and "am=43375.00" in order["upi"]["link"]
    assert (order["left"]["cash"], order["left"]["karigar_pays"]) == (43_375_00, False)  # still owed: Rs 43,375 to Ravi
    r = client.post(f"/api/settlements/{settlement}/payment", json=dict(mode="upi", ref="UTR9", amount="5000"))
    assert r.json() == {"job_id": job}
    service.ack(conn, karigar, "payment", last_payment(conn), "confirm")
    order = client.get(f"/api/orders/{job}").json()
    assert [(p["mode"], p["amount"], p["ref"], p["ack"]) for p in order["payments"]] == [("upi", 5_000_00, "UTR9", "confirm")]
    assert order["left"]["cash"] == 38_375_00 and "am=38375.00" in order["upi"]["link"]
    r = client.post(f"/api/settlements/{settlement}/payment", json=dict(mode="cash", amount="50000"))
    assert r.status_code == 400 and "At most ₹38,375.00" in r.json()["error"]


def test_an_older_database_is_brought_up_to_date_with_a_backup(tmp_path, monkeypatch):
    old = tmp_path / "old.db"
    monkeypatch.setenv("SONASETU_DB", str(old))
    seed = sqlite3.connect(old)
    seed.executescript(Path(__file__).with_name("fixtures").joinpath("schema_v3.sql").read_text())
    seed.execute("PRAGMA user_version = 3")
    seed.close()
    db.init()
    conn = db.connect()
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    payment = conn.execute("SELECT mode, amount, ref FROM payment_live").fetchone()
    assert payment[:] == ("upi", 43_375_00, "UTR123")  # the old payment was for the whole amount
    assert service.status(conn, 1) == "payment_sent"
    with pytest.raises(sqlite3.DatabaseError, match="never changed"):
        conn.execute("UPDATE payment SET amount = 1")  # the append-only rule came back with the new table
    conn.execute("UPDATE relationship SET lang = 'kn'")  # schema 5: Kannada is allowed, and the jobs still point home
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == [] and service.status(conn, 1) == "payment_sent"
    assert list((tmp_path / "backups").glob("before-schema-*.db"))


def test_a_database_from_a_newer_version_is_left_alone(conn):
    conn.execute(f"PRAGMA user_version = {db.SCHEMA_VERSION + 1}")
    with pytest.raises(db.StaleDatabase, match="matching version"):
        db.init()


def test_a_karigars_data_can_be_exported_and_his_messages_forgotten(conn, client, capsys, monkeypatch):
    import json as json_module

    from sonasetu import admin, channel
    from test_channel import KARIGAR, REAL, incoming, post, voice
    from test_flow import shop
    monkeypatch.setenv("WHATSAPP_APP_SECRET", "app-secret")
    jeweller, rel, job, _ = shop(conn, **REAL)
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    with db.write(conn):
        channel.receive(conn, KARIGAR, channel="whatsapp", kind="text", body="mera hisaab", wamid="w1")
    note = channel.save_audio(b"OggS", "audio/ogg")
    with db.write(conn):
        channel.receive(conn, KARIGAR, channel="whatsapp", kind="audio", media=note, wamid="w2")

    admin.main(["export-karigar", "9876543210"])
    exported = json_module.loads(capsys.readouterr().out)
    assert exported["shops"][0]["name"] == "Ravi" and len(exported["records"]) == 1
    assert any(m["body"] == "mera hisaab" for m in exported["messages"])

    admin.main(["forget-karigar", "9876543210"])
    assert not (channel.media_dir() / note).exists()
    assert conn.execute("SELECT COUNT(*) FROM message WHERE body = 'mera hisaab'").fetchone()[0] == 0
    assert conn.execute("SELECT opted_out_at FROM karigar").fetchone()[0] is not None
    assert conn.execute("SELECT COUNT(*) FROM entry").fetchone()[0] == 1  # the gold record stays
