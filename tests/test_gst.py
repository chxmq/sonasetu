"""Job-work challans and the CA's CSV."""
import csv
import io

import pytest

from sonasetu import gst, service
from sonasetu.ledger import Refused
from test_flow import TODAY, returned_job, shop
from test_web import login

KA, MH = "29AAGCB7383J1Z4", "27AAPFU0939F1ZV"
FY = f"{TODAY.year if TODAY.month >= 4 else TODAY.year - 1}-{(TODAY.year + (1 if TODAY.month >= 4 else 0)) % 100:02d}"  # GSTINs with valid check characters, Karnataka and Maharashtra


def test_gstin_check():
    assert gst.gstin(" 27aapfu0939f1zv ") == MH
    assert gst.gstin("") is None
    for bad in ("27AAPFU0939F1ZW", "27AAPFU0939F1Z", "99AAPFU0939F1ZV", "27AAPFU0939F0ZV", "hello"):
        with pytest.raises(Refused):
            gst.gstin(bad)


def test_hsn_by_work():
    assert gst.hsn("plain")[0] == "7108" and gst.hsn("repair")[0] == "7113"


def test_challan_for_a_lot_of_gold(conn, client):
    jeweller, rel, job, karigar = returned_job(conn)
    service.update_profile(conn, jeweller, "shop@upi", KA, "12 Avenue Road, Bengaluru")
    service.update_karigar(conn, jeweller, rel, 120_000, None, "Kempanna Lane", "19")
    login(client)
    c = client.get("/api/entries/1/challan?rate=7000").json()
    assert c["number"] == f"SS/{FY}/0001"
    assert (c["shop"]["gstin"], c["shop"]["address"]) == (KA, "12 Avenue Road, Bengaluru")
    assert (c["rel"]["gstin"], c["rel"]["address"], c["state"]) == (None, "Kempanna Lane", "West Bengal")  # unregistered
    assert c["inter_state"] and c["hsn"][0] == "7108"
    assert (c["entry"]["fine_mg"], c["value"]) == (99_900, 6_99_300_00)
    r = client.get("/api/entries/2/challan")  # finished work coming back has no challan
    assert r.status_code == 400 and "Challans are for gold given" in r.json()["error"]
    service.update_karigar(conn, jeweller, rel, 120_000, None, None, "29")
    assert not client.get("/api/entries/1/challan").json()["inter_state"]


def test_challan_shows_which_shop_details_are_missing(conn, client):
    returned_job(conn)
    login(client)
    shop_details = client.get("/api/entries/1/challan").json()["shop"]
    assert (shop_details["gstin"], shop_details["address"]) == (None, None)  # the app asks for them before printing


def test_another_shop_cannot_print_my_challan(conn, client):
    returned_job(conn)
    service.add_jeweller(conn, "Other", "5550000009", "pw2")
    login(client, "5550000009", "pw2")
    r = client.get("/api/entries/1/challan")
    assert r.status_code == 400 and "shop" not in r.json()


def test_csv_for_the_ca(conn, client):
    jeweller, rel, job, karigar = returned_job(conn)
    service.update_karigar(conn, jeweller, rel, 120_000, MH)
    service.void_entry(conn, jeweller, 3, "Weighed twice")
    login(client)
    r = client.get(f"/api/exports/job-work.csv?start={TODAY}&end={TODAY}&rate=7000")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert r.headers["content-type"].startswith("text/csv")
    assert [row["Direction"] for row in rows] == ["Sent to job worker", "Received back"]  # the cancelled line is left out
    sent, back = rows
    assert (sent["Challan no."], sent["Fine gold"], sent["Value (Rs)"], sent["Job worker GSTIN"]) == (f"SS/{FY}/0001", "99.900", "699300.00", MH)
    assert (back["Original challan no(s)."], back["Fine gold"], back["Value (Rs)"]) == (f"SS/{FY}/0001", "93.730", "")
    empty = client.get(f"/api/exports/job-work.csv?start=2020-01-01&end=2020-12-31").text
    assert len(empty.strip().splitlines()) == 1


def test_bad_profile_details_are_refused(conn, client):
    shop(conn)
    login(client)
    r = client.post("/api/profile", json=dict(gstin="27AAPFU0939F1ZW"))
    assert r.status_code == 400 and "does not match" in r.json()["error"]
    assert client.get("/api/me").json()["gstin"] is None
    r = client.post("/api/karigars/1", json=dict(state_code="99"))
    assert r.status_code == 400 and "Pick a state" in r.json()["error"]
    assert client.post("/api/profile", json=dict(gstin=MH)).json()["gstin"] == MH
