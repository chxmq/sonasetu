"""The web app from the outside: every route needs a login unless it is meant to be public, input is checked, output escaped."""
import re

import pytest
from fastapi.routing import APIRoute

from sonasetu import service
from sonasetu.app import app
from test_flow import TODAY, shop

PUBLIC = {"/login", "/webhook/whatsapp", "/health", "/tasks/deadline-scan"}
TABLES = ("jeweller", "karigar", "relationship", "job", "entry", "settlement", "payment", "ack", "void", "message")


def counts(conn):
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}


def login(client, phone="5550000001", password="pw"):
    client.post("/login", data=dict(phone=phone, password=password))


@pytest.mark.parametrize("route", [r for r in app.routes if isinstance(r, APIRoute) and r.path not in PUBLIC],
                         ids=lambda r: f"{sorted(r.methods)[0]} {r.path}")
def test_every_private_route_needs_a_login(conn, client, route):
    shop(conn)
    before = counts(conn)
    path = re.sub(r"\{[^}]+\}", "1", route.path)
    for method in route.methods:
        r = client.request(method, path, data=dict(subject="entry", subject_id="1", action="confirm", text="hi",
                                                   name="x", phone="5550000005", lang="hi", party_type="karigar"))
        assert r.status_code == 303 and r.headers["location"] in ("/login", "/"), (method, path, r.status_code)
    assert counts(conn) == before


def test_health(conn, client):
    assert client.get("/health").json() == {"ok": True}


def test_names_and_notes_are_escaped(conn, client):
    jeweller, rel, job, _ = shop(conn)
    login(client)
    client.post("/karigars", data=dict(name="<script>alert(1)</script>", phone="5550000005", lang="en", party_type="karigar"))
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared", note="<img src=x onerror=alert(1)>")
    for path in ("/", f"/jobs/{job}", f"/sim/{rel}"):
        page = client.get(path).text
        assert "<script>alert" not in page and "<img src=x" not in page
    assert "&lt;script&gt;" in client.get("/").text


@pytest.mark.parametrize("field,value,message", [
    ("gross", "-5", "Gross weight"), ("gross", "1e9", "Gross weight"), ("gross", "12.3456", "3 decimal places"),
    ("gross", "abc", "enter a number"), ("touch", "101", "Touch"), ("touch", "0", "Touch"), ("stone", "999", "Stone weight"),
    ("wastage", "-1", "Wastage"), ("labour", "1" * 20, "Labour"), ("due_date", "tomorrow", "pick a date"),
    ("title", "T" * 61, "at most 60"), ("title", "   ", "required"), ("work_type", "gold", "not accepted"),
])
def test_bad_input_is_refused_with_a_message(conn, client, field, value, message):
    _, rel, _, _ = shop(conn)
    login(client)
    form = dict(title="Ring", work_type="plain", target_touch="91.6", wastage="3", basis="issued", labour_basis="fixed",
                labour="100", due_date=str(TODAY), gross="10", touch="99.9", touch_method="declared", stone="")
    form[field] = value
    before = counts(conn)
    r = client.post(f"/karigars/{rel}/jobs", data=form, headers={"referer": f"http://testserver/karigars/{rel}"})
    assert r.status_code == 303
    assert message in client.get(f"/karigars/{rel}").text
    assert counts(conn) == before


def test_wrong_passwords_and_bad_phones_do_not_log_in(conn, client):
    shop(conn)
    for phone, password in (("5550000001", "nope"), ("1234", "pw"), ("", ""), ("5550000001' OR 1=1 --", "pw")):
        client.post("/login", data=dict(phone=phone, password=password))
        assert client.get("/").headers["location"] == "/login"


def test_the_scheduler_needs_its_token(conn, client, monkeypatch):
    shop(conn)
    assert client.post("/tasks/deadline-scan").status_code == 403  # no token configured: always refused
    monkeypatch.setenv("CRON_TOKEN", "c" * 32)
    assert client.post("/tasks/deadline-scan", headers={"x-cron-token": "wrong"}).status_code == 403
    r = client.post("/tasks/deadline-scan", headers={"x-cron-token": "c" * 32})
    assert r.json() == dict(reminders=0, escalations=0, resent=0)


def test_reminder_button_reports_what_it_did(conn, client):
    jeweller, _, job, _ = shop(conn, due=TODAY)
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    login(client)
    client.post("/reminders")
    assert "1 reminder and 0 unanswered messages" in client.get("/").text
    assert "याद दिलाना" in client.get("/sim/1").text  # the reminder shows on the karigar's phone


def test_simulator_answers_typed_questions_and_voice_notes(conn, client, monkeypatch, fake_net):
    jeweller, rel, job, _ = shop(conn)
    service.add_entry(conn, jeweller, job, "issue", 24_360, 0, 9160, "declared")
    login(client)
    client.post(f"/sim/{rel}/send", data=dict(text="mere paas kitna sona hai"))
    assert "आपके पास 22.314 ग्राम शुद्ध सोना है" in client.get(f"/sim/{rel}").text

    client.post(f"/sim/{rel}/send", files=dict(audio=("note.ogg", b"OggS", "audio/ogg")))
    assert "वॉइस नोट काम नहीं कर रहे" in client.get(f"/sim/{rel}").text  # no Sarvam key in tests

    monkeypatch.setenv("SARVAM_API_KEY", "s")
    fake_net({"sarvam": {"transcript": "order 1 ka kya hua"}})
    client.post(f"/sim/{rel}/send", files=dict(audio=("note.ogg", b"OggS", "audio/ogg")))
    page = client.get(f"/sim/{rel}").text
    assert "order 1 ka kya hua" in page and "काम चल रहा है" in page and '<audio controls' in page


def test_simulator_refuses_files_that_are_not_voice_notes(conn, client):
    _, rel, _, _ = shop(conn)
    login(client)
    headers = {"referer": f"http://testserver/sim/{rel}"}
    client.post(f"/sim/{rel}/send", files=dict(audio=("x.exe", b"MZ", "application/octet-stream")), headers=headers)
    assert "not a voice note" in client.get(f"/sim/{rel}").text
    client.post(f"/sim/{rel}/send", files=dict(audio=("big.ogg", b"0" * (5 * 1024 * 1024 + 1), "audio/ogg")), headers=headers)
    assert "up to 5 MB" in client.get(f"/sim/{rel}").text
    assert conn.execute("SELECT COUNT(*) FROM message WHERE direction = 'in'").fetchone()[0] == 0


def test_voice_notes_are_private_to_their_jeweller(conn, client, monkeypatch, fake_net):
    _, rel, _, _ = shop(conn)
    login(client)
    client.post(f"/sim/{rel}/send", files=dict(audio=("note.ogg", b"OggS private", "audio/ogg")))
    note = conn.execute("SELECT id FROM message WHERE kind = 'audio'").fetchone()[0]
    assert client.get(f"/media/{note}").content == b"OggS private"
    service.add_jeweller(conn, "Other Shop", "5550000009", "pw2")
    login(client, "5550000009", "pw2")
    assert client.get(f"/media/{note}").status_code == 303


def test_five_wrong_passwords_lock_the_phone_for_15_minutes(conn, client, monkeypatch):
    shop(conn)
    for _ in range(5):
        login(client, password="guess")
    login(client)  # the right password, too late
    assert client.get("/").headers["location"] == "/login"
    assert "Too many wrong passwords" in client.get("/login").text
    from sonasetu import app as app_module
    clock = __import__("time").monotonic() + 15 * 60 + 1
    monkeypatch.setattr(app_module.time, "monotonic", lambda: clock)
    login(client)
    assert client.get("/").status_code == 200
