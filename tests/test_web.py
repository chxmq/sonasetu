"""The JSON API from the outside: every route needs a login unless it is meant to be public, input is checked,
names come back as data (never as HTML), and the home screen's totals add up."""
import re
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.routing import APIRoute

from sonasetu import service
from sonasetu.app import app
from test_flow import TODAY, confirm_all, returned_job, shop

PUBLIC = {"/api/login", "/webhook/whatsapp", "/health", "/tasks/deadline-scan", "/{path:path}",
          "/api/logout"}  # logging out with no session is a harmless no-op: test_logging_out_without_a_login
TABLES = ("jeweller", "karigar", "relationship", "job", "entry", "settlement", "payment", "ack", "void", "message")
WEB_SRC = Path(__file__).parent.parent / "web" / "src"
# Valid for every request model in app.py, so a refusal below is about the login, not about the body.
ANY_BODY = dict(phone="5550000005", password="pw", name="x", lang="hi", party_type="karigar", title="Ring",
                work_type="plain", target_touch="91.6", wastage="3", basis="issued", labour_basis="fixed", labour="100",
                due_date=str(TODAY), gross="1", touch="91.6", touch_method="declared", kind="issue", reason="r",
                mode="cash", subject="entry", subject_id=1, action="confirm")


def counts(conn):
    return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in TABLES}


def login(client, phone="5550000001", password="pw"):
    return client.post("/api/login", json=dict(phone=phone, password=password))


def said(client, rel):
    """Everything on the karigar's simulated phone, as one text."""
    return "\n".join(m["text"] for m in client.get(f"/api/sim/{rel}").json()["feed"])


@pytest.mark.parametrize("route", [r for r in app.routes if isinstance(r, APIRoute) and r.path not in PUBLIC],
                         ids=lambda r: f"{sorted(r.methods)[0]} {r.path}")
def test_every_private_route_needs_a_login(conn, client, route):
    shop(conn)
    service.add_entry(conn, 1, 1, "issue", 1_000, 0, 9160, "declared")  # entry 1 exists, so ids of 1 point at real rows
    before = counts(conn)
    path = re.sub(r"\{[^}]+\}", "1", route.path)
    for method in route.methods:
        if path.endswith("/send"):  # the simulated phone's message box is a form, for the voice-note upload
            r = client.request(method, path, data=dict(text="hi"))
        else:
            r = client.request(method, path, json=ANY_BODY, params=dict(start=str(TODAY), end=str(TODAY)))
        assert r.status_code == 401 and r.json() == {"error": "Log in to continue."}, (method, path, r.status_code)
    assert counts(conn) == before


def test_logging_out_without_a_login(conn, client):
    shop(conn)
    before = counts(conn), conn.execute("SELECT session_epoch FROM jeweller").fetchone()[0]
    assert client.post("/api/logout").json() == {"ok": True}
    assert (counts(conn), conn.execute("SELECT session_epoch FROM jeweller").fetchone()[0]) == before


def test_health(conn, client):
    assert client.get("/health").json() == {"ok": True}


def test_names_and_notes_come_back_as_json_data_never_as_html(conn, client):
    jeweller, rel, job, _ = shop(conn)
    login(client)
    script, img = "<script>alert(1)</script>", "<img src=x onerror=alert(1)>"
    new = client.post("/api/karigars", json=dict(name=script, phone="5550000005", lang="en", party_type="karigar")).json()
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared", note=img)
    assert script in [k["name"] for k in client.get("/api/home").json()["karigars"]]
    assert client.get(f"/api/karigars/{new['id']}").json()["karigar"]["name"] == script
    assert client.get(f"/api/orders/{job}").json()["entries"][0]["note"] == img
    assert img in said(client, rel)  # the karigar's copy of the line carries the note too

    pass_hash = conn.execute("SELECT pass_hash FROM jeweller").fetchone()[0]
    for route in app.routes:
        if isinstance(route, APIRoute) and route.path.startswith("/api/") and "GET" in route.methods:
            r = client.get(re.sub(r"\{[^}]+\}", "1", route.path), params=dict(start=str(TODAY), end=str(TODAY)))
            expected = "text/csv" if route.path.endswith(".csv") else "application/json"
            assert r.headers["content-type"].startswith(expected), (route.path, r.headers["content-type"])
            assert pass_hash.split(":")[1] not in r.text and "pass_hash" not in r.text, route.path


def test_the_react_app_never_writes_raw_html():
    if not WEB_SRC.is_dir():
        pytest.skip("web/src is not written yet")
    for source in WEB_SRC.rglob("*"):
        if source.is_file() and source.suffix in (".ts", ".tsx", ".js", ".jsx"):
            text = source.read_text()
            assert "dangerouslySetInnerHTML" not in text and "innerHTML" not in text, source


@pytest.mark.parametrize("field,value,message", [
    ("gross", "-5", "Gross weight"), ("gross", "1e9", "Gross weight"), ("gross", "12.3456", "3 decimal places"),
    ("gross", "abc", "enter a number"), ("touch", "101", "Touch"), ("touch", "0", "Touch"), ("stone", "999", "Stone weight"),
    ("wastage", "-1", "Wastage"), ("labour", "1" * 20, "Labour"), ("due_date", "tomorrow", "pick a date"),
    ("title", "T" * 61, "at most 60"), ("title", "   ", "required"), ("work_type", "gold", "not accepted"),
])
def test_bad_input_is_refused_with_a_message(conn, client, field, value, message):
    _, rel, _, _ = shop(conn)
    login(client)
    body = dict(title="Ring", work_type="plain", target_touch="91.6", wastage="3", basis="issued", labour_basis="fixed",
                labour="100", due_date=str(TODAY), gross="10", touch="99.9", touch_method="declared", stone="")
    body[field] = value
    before = counts(conn)
    r = client.post(f"/api/karigars/{rel}/jobs", json=body)
    assert r.status_code == 400 and message in r.json()["error"]
    assert counts(conn) == before


def test_a_huge_piece_count_is_refused_with_a_message(conn, client):
    _, _, job, _ = shop(conn)
    login(client)
    r = client.post(f"/api/jobs/{job}/entries", json=dict(kind="receipt", gross="10", touch="91.6", touch_method="declared",
                                                         pieces="9" * 20))
    assert r.status_code == 400 and r.json()["error"] == "Pieces: at most 999999"


def test_wrong_passwords_and_bad_phones_do_not_log_in(conn, client):
    shop(conn)
    for phone, password in (("5550000001", "nope"), ("1234", "pw"), ("", ""), ("5550000001' OR 1=1 --", "pw")):
        r = login(client, phone, password)
        assert r.status_code == 400 and r.json()["error"] == "Wrong phone number or password"
        assert client.get("/api/home").status_code == 401


def test_the_scheduler_needs_its_token(conn, client, monkeypatch):
    shop(conn)
    assert client.post("/tasks/deadline-scan").status_code == 403  # no token configured: always refused
    monkeypatch.setenv("CRON_TOKEN", "c" * 32)
    assert client.post("/tasks/deadline-scan", headers={"x-cron-token": "wrong"}).status_code == 403
    r = client.post("/tasks/deadline-scan", headers={"x-cron-token": "c" * 32})
    assert r.json() == dict(reminders=0, escalations=0, resent=0)


def test_reminder_button_reports_what_it_did(conn, client):
    jeweller, rel, job, _ = shop(conn, due=TODAY)
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    login(client)
    assert client.post("/api/reminders").json() == dict(reminders=1, escalations=0, resent=0, whatsapp_on=False)
    assert "याद दिलाना" in said(client, rel)  # the reminder shows on the karigar's phone


def test_simulator_answers_typed_questions_and_voice_notes(conn, client, monkeypatch, fake_net):
    jeweller, rel, job, _ = shop(conn)
    service.add_entry(conn, jeweller, job, "issue", 24_360, 0, 9160, "declared")
    login(client)
    assert client.post(f"/api/sim/{rel}/send", data=dict(text="mere paas kitna sona hai")).json() == {"ok": True}
    assert "आपके पास 22.314 ग्राम शुद्ध सोना है" in said(client, rel)

    client.post(f"/api/sim/{rel}/send", files=dict(audio=("note.ogg", b"OggS", "audio/ogg")))
    assert "वॉइस नोट काम नहीं कर रहे" in said(client, rel)  # no Sarvam key in tests

    monkeypatch.setenv("SARVAM_API_KEY", "s")
    fake_net({"sarvam": {"transcript": "order 1 ka kya hua"}})
    client.post(f"/api/sim/{rel}/send", files=dict(audio=("note.ogg", b"OggS", "audio/ogg")))
    phone = said(client, rel)
    assert "order 1 ka kya hua" in phone and "काम चल रहा है" in phone
    notes = [m["audio"] for m in client.get(f"/api/sim/{rel}").json()["feed"] if m.get("audio")]
    note = client.get(f"/api/media/{notes[-1]}")
    assert len(notes) == 2 and note.content == b"OggS" and note.headers["content-type"] == "audio/ogg"  # the voice notes play back


def test_simulator_refuses_files_that_are_not_voice_notes(conn, client):
    _, rel, _, _ = shop(conn)
    login(client)
    r = client.post(f"/api/sim/{rel}/send", files=dict(audio=("x.exe", b"MZ", "application/octet-stream")))
    assert r.status_code == 400 and "not a voice note" in r.json()["error"]
    r = client.post(f"/api/sim/{rel}/send", files=dict(audio=("big.ogg", b"0" * (5 * 1024 * 1024 + 1), "audio/ogg")))
    assert r.status_code == 400 and "up to 5 MB" in r.json()["error"]
    assert conn.execute("SELECT COUNT(*) FROM message WHERE direction = 'in'").fetchone()[0] == 0


def test_voice_notes_are_private_to_their_jeweller(conn, client, monkeypatch, fake_net):
    _, rel, _, _ = shop(conn)
    login(client)
    client.post(f"/api/sim/{rel}/send", files=dict(audio=("note.ogg", b"OggS private", "audio/ogg")))
    note = conn.execute("SELECT id FROM message WHERE kind = 'audio'").fetchone()[0]
    assert client.get(f"/api/media/{note}").content == b"OggS private"
    service.add_jeweller(conn, "Other Shop", "5550000009", "pw2")
    login(client, "5550000009", "pw2")
    r = client.get(f"/api/media/{note}")
    assert r.status_code == 400 and r.json() == {"error": "Voice note not found"}


def test_five_wrong_passwords_lock_the_phone_for_15_minutes(conn, client, monkeypatch):
    shop(conn)
    for _ in range(5):
        assert login(client, password="guess").status_code == 400
    r = login(client)  # the right password, too late
    assert r.status_code == 400 and "Too many wrong passwords" in r.json()["error"]
    assert client.get("/api/home").status_code == 401
    from sonasetu import app as app_module
    clock = __import__("time").monotonic() + 15 * 60 + 1
    monkeypatch.setattr(app_module.time, "monotonic", lambda: clock)
    assert login(client).json()["name"] == "Test Shop"
    assert client.get("/api/home").status_code == 200


# --- the new screens' data -----------------------------------------------------------------------

def test_home_totals_count_gold_out_and_late_orders(conn, client):
    jeweller, rel, late_job, _ = shop(conn, due=TODAY - timedelta(days=2))
    service.add_entry(conn, jeweller, late_job, "issue", 50_000, 0, 9990, "declared")  # 49.950 g out, late
    on_time = service.create_job(conn, jeweller, rel, "Ring", "plain", 9160, 300, "issued", "fixed", 0, TODAY + timedelta(days=3))
    service.add_entry(conn, jeweller, on_time, "issue", 1_000, 0, 9160, "declared")  # 0.916 g out, not late
    # Another karigar brought back more fine gold than he was given: the shop owes him, which is not gold out.
    rel2 = service.add_karigar(conn, jeweller, "Suresh", "5550000007", "en", "karigar")
    job2 = service.create_job(conn, jeweller, rel2, "Chain", "plain", 9160, 300, "issued", "fixed", 0, TODAY + timedelta(days=3))
    service.add_entry(conn, jeweller, job2, "issue", 10_000, 0, 9990, "declared")
    service.add_entry(conn, jeweller, job2, "receipt", 12_000, 0, 9160, "declared")
    login(client)
    home = client.get("/api/home").json()
    held = {k["name"]: k["held"] for k in home["karigars"]}
    assert held == {"Ravi": 50_866, "Suresh": -1_002}
    assert home["gold_out_mg"] == 50_866 == sum(h for h in held.values() if h > 0)
    late = [o for o in home["orders"] if o["overdue"]]
    assert [o["id"] for o in late] == [late_job]
    assert (home["late"], home["late_mg"]) == (1, 49_950)
    assert home["you_owe_paise"] == home["owed_to_you_paise"] == 0


def test_home_shows_what_you_owe_and_finished_orders_move_to_the_orders_list(conn, client):
    jeweller, rel, job, karigar = returned_job(conn)
    confirm_all(conn, karigar)
    settlement = service.propose_settlement(conn, jeweller, job, bhav_paise_per_g=700_000)
    login(client)
    assert client.get("/api/home").json()["you_owe_paise"] == 0  # nothing is owed until he accepts
    service.ack(conn, karigar, "settlement", settlement, "confirm")
    home = client.get("/api/home").json()
    assert (home["you_owe_paise"], home["owed_to_you_paise"]) == (43_375_00, 0)
    assert home["orders"][0]["left"]["cash"] == 43_375_00

    client.post(f"/api/settlements/{settlement}/payment", json=dict(mode="cash"))
    service.ack(conn, karigar, "payment", conn.execute("SELECT MAX(id) FROM payment").fetchone()[0], "confirm")
    home, orders = client.get("/api/home").json(), client.get("/api/orders").json()["orders"]
    assert home["orders"] == [] and home["you_owe_paise"] == 0
    assert [(o["id"], o["status"]) for o in orders] == [(job, "done")]


def test_a_karigars_record(conn, client):
    jeweller, rel, late_job, karigar = shop(conn, due=TODAY - timedelta(days=1))
    # One order settled with nothing owed either way, so it is done: two confirmed lines.
    done_job = service.create_job(conn, jeweller, rel, "Ring", "plain", 9160, 0, "issued", "fixed", 0, TODAY + timedelta(days=3))
    service.add_entry(conn, jeweller, done_job, "issue", 1_000, 0, 9160, "declared")
    service.add_entry(conn, jeweller, done_job, "receipt", 1_000, 0, 9160, "declared")
    confirm_all(conn, karigar)
    service.ack(conn, karigar, "settlement", service.propose_settlement(conn, jeweller, done_job), "confirm")
    assert service.status(conn, done_job) == "done"
    # One late order: a line confirmed, one disputed, one waiting, and one cancelled, which waits for nothing.
    confirmed, disputed, _, cancelled = (service.add_entry(conn, jeweller, late_job, "issue", 1_000, 0, 9160, "declared")
                                         for _ in range(4))
    service.ack(conn, karigar, "entry", confirmed, "confirm")
    service.ack(conn, karigar, "entry", disputed, "dispute")
    service.void_entry(conn, jeweller, cancelled, "Weighed twice")
    login(client)
    view = client.get(f"/api/karigars/{rel}").json()
    assert view["record"] == dict(orders=2, done=1, late=1, confirmed=3, disputed=1, waiting=1)
    assert [(o["id"], o["status"], o["overdue"]) for o in view["orders"]] == [(done_job, "done", False), (late_job, "open", True)]


def test_the_challan_list_uses_the_shops_numbering(conn, client):
    other = service.add_jeweller(conn, "Other", "5550000009", "pw2")
    other_rel = service.add_karigar(conn, other, "X", "5550000008", "en", "karigar")
    other_job = service.create_job(conn, other, other_rel, "Ring", "plain", 9160, 300, "issued", "fixed", 0, TODAY)
    service.add_entry(conn, other, other_job, "issue", 1_000, 0, 9160, "declared")
    jeweller, rel, job, _ = returned_job(conn)  # one lot given, work and scrap back
    cancelled = service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    service.void_entry(conn, jeweller, cancelled, "Wrong bar")
    login(client)
    challans = client.get("/api/challans").json()["challans"]
    numbers = service.challan_numbers(conn, jeweller)
    assert {c["id"]: c["number"] for c in challans} == numbers  # gold given only, cancelled lots keep their number
    assert [c["id"] for c in challans] == sorted(numbers, reverse=True)
    assert [c["number"][-4:] for c in challans] == ["0002", "0001"]
    assert challans[0]["void_at"] and challans[0]["karigar"] == "Ravi"


def test_the_challan_never_carries_the_password_hash(conn, client):
    returned_job(conn)
    login(client)
    r = client.get("/api/entries/1/challan")
    pass_hash = conn.execute("SELECT pass_hash FROM jeweller").fetchone()[0]
    assert r.json()["shop"]["name"] == "Test Shop"
    assert "pass_hash" not in r.text and pass_hash.split(":")[1] not in r.text


def test_unknown_api_paths_get_404_and_other_paths_get_the_app(conn, client):
    for path in ("/api/unknown", "/api/orders/1/nothing", "/tasks/unknown", "/webhook/unknown"):
        assert client.get(path).status_code == 404, path
    page = client.get("/orders/1")  # a client-side route: the React app, or a note that it is not built
    assert page.status_code in (200, 503)
    assert "[project]" not in client.get("/..%2f..%2fpyproject.toml").text  # nothing outside web/dist
