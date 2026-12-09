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
    page = client.get("/entries/1/challan?rate=7000").text
    for expected in (f"SS/{FY}/0001", "Original for the job worker", "Triplicate for the jeweller", KA, "12 Avenue Road",
                     "Unregistered, West Bengal", "West Bengal (inter-state)", "7108", "99.900", "6,99,300.00"):
        assert expected in page, expected
    assert client.get("/entries/2/challan").status_code == 303  # finished work coming back has no challan
    service.update_karigar(conn, jeweller, rel, 120_000, None, None, "29")
    assert "inter-state" not in client.get("/entries/1/challan").text


def test_challan_asks_for_missing_details(conn, client):
    returned_job(conn)
    login(client)
    assert "Add your GSTIN and address" in client.get("/entries/1/challan").text


def test_another_shop_cannot_print_my_challan(conn, client):
    returned_job(conn)
    service.add_jeweller(conn, "Other", "5550000009", "pw2")
    login(client, "5550000009", "pw2")
    assert client.get("/entries/1/challan").status_code == 303


def test_csv_for_the_ca(conn, client):
    jeweller, rel, job, karigar = returned_job(conn)
    service.update_karigar(conn, jeweller, rel, 120_000, MH)
    service.void_entry(conn, jeweller, 3, "Weighed twice")
    login(client)
    r = client.get(f"/exports/job-work.csv?start={TODAY}&end={TODAY}&rate=7000")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert r.headers["content-type"].startswith("text/csv")
    assert [row["Direction"] for row in rows] == ["Sent to job worker", "Received back"]  # the cancelled line is left out
    sent, back = rows
    assert (sent["Challan no."], sent["Fine gold"], sent["Value (Rs)"], sent["Job worker GSTIN"]) == (f"SS/{FY}/0001", "99.900", "699300.00", MH)
    assert (back["Original challan no(s)."], back["Fine gold"], back["Value (Rs)"]) == (f"SS/{FY}/0001", "93.730", "")
    empty = client.get(f"/exports/job-work.csv?start=2020-01-01&end=2020-12-31").text
    assert len(empty.strip().splitlines()) == 1


def test_bad_profile_details_are_refused(conn, client):
    shop(conn)
    login(client)
    client.post("/profile", data=dict(gstin="27AAPFU0939F1ZW"), headers={"referer": "http://testserver/profile"})
    assert "does not match" in client.get("/profile").text
    client.post("/karigars/1", data=dict(state_code="99"), headers={"referer": "http://testserver/karigars/1"})
    assert "Pick a state" in client.get("/karigars/1").text
