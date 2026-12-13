"""Production behaviour: retries, the 24-hour window, locking, backups, limits and data kept private."""
import http.client
import http.cookiejar
import inspect
import socket
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import pytest

from sonasetu import admin, app as app_module, channel, db, net, seed, service, whatsapp
from sonasetu.ledger import Refused
from test_channel import KARIGAR, REAL, SHOP, body_of, heard_from, incoming, post, sent_to, tap, text, voice, wa  # noqa: F401
from test_flow import TODAY, confirm_all, returned_job, shop
from test_gst import FY
from test_web import login


def later(minutes=0, days=0):
    return datetime.now(timezone.utc) + timedelta(minutes=minutes, days=days)


# --- WhatsApp's 24-hour window -------------------------------------------------------------------

def test_outside_the_window_messages_wait_and_one_template_a_day_asks_him_to_open_the_chat(conn, wa, monkeypatch):
    monkeypatch.setenv("WHATSAPP_TEMPLATE", "sonasetu_update")
    jeweller, _, job, _ = shop(conn, **REAL)
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    service.add_entry(conn, jeweller, job, "issue", 2_000, 0, 9160, "declared")
    channel.flush()
    assert [r[0] for r in conn.execute("SELECT status FROM message WHERE kind = 'ledger'")] == ["held", "held"]
    (template,) = sent_to(wa)
    assert template["type"] == "template" and template["template"]["name"] == "sonasetu_update"
    assert template["template"]["language"]["code"] == "hi"
    assert template["template"]["components"][0]["parameters"][0]["text"] == "Test Shop"
    service.add_entry(conn, jeweller, job, "issue", 3_000, 0, 9160, "declared")
    channel.flush()
    assert len(sent_to(wa)) == 1  # one template a day, not one per message


def test_his_next_message_sends_what_was_waiting(conn, client, wa):
    jeweller, _, job, _ = shop(conn, **REAL)
    entry = service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    channel.flush()
    assert sent_to(wa) == []  # held, and no template configured
    post(client, incoming(tap(whatsapp.SHOW, "wamid.t", sender=KARIGAR) | {}))
    held = sent_to(wa)
    assert len(held) == 1 and held[0]["interactive"]["action"]["buttons"][0]["reply"]["id"] == f"ack:entry:{entry}:confirm"
    assert "STOP" in body_of(held[0])  # the first message he ever gets says how to stop them


# --- answering for a karigar ---------------------------------------------------------------------

def test_the_simulated_phone_cannot_answer_for_a_real_karigar(conn, client):
    jeweller, rel, job, _ = shop(conn, **REAL)
    entry = service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    login(client, "9812345678")
    for r in (client.post(f"/api/sim/{rel}/ack", json=dict(subject="entry", subject_id=entry, action="confirm")),
              client.post(f"/api/sim/{rel}/send", data=dict(text="it was 40 g"))):
        assert r.status_code == 400 and "Only he can answer, on WhatsApp" in r.json()["error"]
    assert client.get(f"/api/sim/{rel}").json()["demo"] is False  # the app shows him no buttons to tap
    assert conn.execute("SELECT COUNT(*) FROM ack").fetchone()[0] == 0
    assert conn.execute("SELECT COUNT(*) FROM message WHERE direction = 'in'").fetchone()[0] == 0
    with pytest.raises(Refused, match="demo karigars"):
        service.ack(conn, 1, "entry", entry, "confirm", via="sim")


def test_answers_record_where_they_came_from(conn, client, wa):
    jeweller, _, job, _ = shop(conn, **REAL)
    entry = service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    post(client, incoming(tap(f"ack:entry:{entry}:confirm", "wamid.1")))
    assert conn.execute("SELECT via FROM ack").fetchone()[0] == "whatsapp"


# --- incoming messages are never lost ------------------------------------------------------------

def test_a_tap_left_by_a_crash_is_handled_by_the_sweep(conn, wa):
    jeweller, _, job, _ = shop(conn, **REAL)
    entry = service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    with db.write(conn):  # what the webhook stores before the process dies
        channel.receive(conn, KARIGAR, channel="whatsapp", kind="button", body=f"ack:entry:{entry}:confirm", wamid="w1")
    assert channel.sweep(now=later(minutes=1))["reprocessed"] == 1
    assert conn.execute("SELECT ack FROM entry_live").fetchone()[0] == "confirm"


def test_a_failure_while_handling_is_retried_then_given_up(conn, wa, monkeypatch):
    jeweller, _, job, _ = shop(conn, **REAL)
    entry = service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    with db.write(conn):
        mid = channel.receive(conn, KARIGAR, channel="whatsapp", kind="button", body=f"ack:entry:{entry}:confirm", wamid="w1")
    real_answer, calls = channel._answer, []

    def flaky(*args):
        calls.append(1)
        if len(calls) == 1:
            raise sqlite3.OperationalError("database is locked")
        real_answer(*args)
    monkeypatch.setattr(channel, "_answer", flaky)
    channel.process([mid])
    assert conn.execute("SELECT status, attempts FROM message WHERE id = ?", (mid,)).fetchone()[:] == ("received", 1)
    channel.sweep(now=later(minutes=1))
    assert conn.execute("SELECT ack FROM entry_live").fetchone()[0] == "confirm"

    monkeypatch.setattr(channel, "_answer", lambda *a: (_ for _ in ()).throw(RuntimeError("always")))
    with db.write(conn):
        mid = channel.receive(conn, KARIGAR, channel="whatsapp", kind="text", body="hisaab", wamid="w2")
    for _ in range(channel.MAX_TRIES):
        channel.process([mid])
    assert conn.execute("SELECT status FROM message WHERE id = ?", (mid,)).fetchone()[0] == "error"


# --- outgoing messages are retried ---------------------------------------------------------------

def test_a_temporary_send_failure_is_retried_and_a_permanent_one_is_not(conn, wa):
    jeweller, _, job, _ = shop(conn, **REAL)
    heard_from(conn)
    wa.routes["/123/messages"] = net.Failed(0, "IncompleteRead(0 bytes read)")
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    channel.flush()
    assert conn.execute("SELECT status, attempts FROM message WHERE kind = 'ledger'").fetchone()[:] == ("retry", 1)
    wa.routes["/123/messages"] = lambda body: {"messages": [{"id": "wamid.ok"}]}
    channel.sweep(now=later(minutes=1))
    assert conn.execute("SELECT status, wamid FROM message WHERE kind = 'ledger'").fetchone()[:] == ("sent", "wamid.ok")


def test_a_send_cut_off_by_a_crash_is_sent_again(conn, wa):
    jeweller, _, job, _ = shop(conn, **REAL)
    heard_from(conn)
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    conn.execute("UPDATE message SET status = 'sending' WHERE kind = 'ledger'")  # the process died mid-send
    channel.sweep(now=later(minutes=3))
    assert conn.execute("SELECT status FROM message WHERE kind = 'ledger'").fetchone()[0] == "sending"  # maybe in flight
    channel.recover()  # the server starting again
    channel.flush()
    assert conn.execute("SELECT status FROM message WHERE kind = 'ledger'").fetchone()[0] == "sent"


def test_the_sweep_never_sends_again_what_is_being_sent(conn, wa):
    jeweller, _, job, _ = shop(conn, **REAL)
    heard_from(conn)
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    old = later(minutes=-5).isoformat(timespec="seconds")
    conn.execute("UPDATE message SET created_at = ? WHERE kind = 'ledger'", (old,))  # held for a while, now going out
    sends = []

    def send(body):
        sends.append(body)
        if len(sends) == 1:
            channel.sweep()  # the minute's sweep runs while this send is still in flight
        return {"messages": [{"id": f"wamid.{len(sends)}"}]}
    wa.routes["/123/messages"] = send
    channel.flush()
    assert len(sends) == 1


def test_a_dropped_connection_counts_as_temporary(monkeypatch):
    def cut_off(*args, **kwargs):
        raise http.client.IncompleteRead(b"")
    monkeypatch.undo()  # the real net.request, with urlopen faked
    monkeypatch.setattr(net.urllib.request, "urlopen", cut_off)
    with pytest.raises(net.Failed) as failure:
        net.request("POST", "https://example.invalid/")
    assert failure.value.transient


def test_demo_numbers_are_never_messaged(conn, wa):
    jeweller, _, job, _ = shop(conn)  # 555 numbers
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    channel.flush()
    assert sent_to(wa, "915550000002") == []
    assert conn.execute("SELECT status, error FROM message").fetchone()[:] == ("not_sent", "Demo number: never sent")


def test_delivery_status_never_moves_backwards(conn, client, wa):
    jeweller, _, job, _ = shop(conn, **REAL)
    heard_from(conn)
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    channel.flush()
    wamid = conn.execute("SELECT wamid FROM message WHERE kind = 'ledger'").fetchone()[0]
    post(client, incoming(statuses=[{"id": wamid, "status": "read"}, {"id": wamid, "status": "delivered"}]))
    assert conn.execute("SELECT status FROM message WHERE kind = 'ledger'").fetchone()[0] == "read"


# --- load ----------------------------------------------------------------------------------------

def test_sixty_simultaneous_requests_all_succeed(conn, monkeypatch):
    """45+ simultaneous saves used to fail with 500s, and outsiders could cause it."""
    import uvicorn
    monkeypatch.setenv("CRON_TOKEN", "c" * 32)
    shop(conn)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    server = uvicorn.Server(uvicorn.Config(app_module.app, host="127.0.0.1", port=port, log_level="critical", lifespan="off"))
    threading.Thread(target=server.run, daemon=True).start()
    while not server.started:
        time.sleep(0.05)
    try:
        jar = http.cookiejar.CookieJar()
        urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar)).open(
            urllib.request.Request(f"http://127.0.0.1:{port}/api/login", data=b'{"phone": "5550000001", "password": "pw"}',
                                   headers={"content-type": "application/json"}))
        cookie = "; ".join(f"{c.name}={c.value}" for c in jar)

        def call(i):
            save = i % 2 == 0
            url = f"http://127.0.0.1:{port}/api/karigars/1" if save else f"http://127.0.0.1:{port}/tasks/deadline-scan"
            request = urllib.request.Request(url, data=b'{"address": "x"}' if save else b"",
                                             headers={"cookie": cookie, "content-type": "application/json"} if save else {})
            try:
                return urllib.request.urlopen(request, timeout=60).status
            except urllib.error.HTTPError as e:
                return e.code
        with ThreadPoolExecutor(60) as pool:
            codes = list(pool.map(call, range(60)))
        assert codes.count(200) == 30 and codes.count(403) == 30  # every save is accepted; scans lack the token
        assert conn.execute("SELECT address FROM relationship WHERE id = 1").fetchone()[0] == "x"
    finally:
        server.should_exit = True


# --- each shop's own record ----------------------------------------------------------------------

def test_each_shop_keeps_its_own_name_language_and_upi_id(conn, client):
    a = service.add_jeweller(conn, "Shop A", "9800000001", "pw")
    service.add_karigar(conn, a, "Ravi Kumar (A's record)", "9876543210", "en", "karigar", None, "shopa.owner@upi")
    b = service.add_jeweller(conn, "Shop B", "9800000002", "pwb")
    rel_b = service.add_karigar(conn, b, "Ravi", "9876543210", "hi", "karigar", None, "ravi.real@okaxis")
    job = service.create_job(conn, b, rel_b, "Ring", "plain", 9160, 300, "issued", "fixed", 100_000, TODAY)
    service.add_entry(conn, b, job, "issue", 1_000, 0, 9160, "declared")
    service.ack(conn, conn.execute("SELECT id FROM karigar").fetchone()[0], "entry", 1, "confirm")
    service.ack(conn, 1, "settlement", service.propose_settlement(conn, b, job), "confirm")
    login(client, "9800000002", "pwb")
    r = client.get(f"/api/orders/{job}")
    assert "ravi.real%40okaxis" in r.json()["upi"]["link"] and "shopa.owner" not in r.text and "A's record" not in r.text
    assert client.get(f"/api/karigars/{rel_b}").json()["karigar"]["lang"] == "hi"


# --- accounts and backups ------------------------------------------------------------------------

def test_admin_adds_a_shop_and_resets_its_password(conn, monkeypatch, client):
    answers = iter(["first-password", "first-password", "second-password", "second-password"])
    monkeypatch.setattr(admin.getpass, "getpass", lambda prompt: next(answers))
    admin.main(["add-shop", "Lakshmi Jewellers", "9845012345"])
    login(client, "9845012345", "first-password")
    assert client.get("/api/home").status_code == 200
    admin.main(["set-password", "9845012345"])
    assert client.get("/api/home").status_code == 401  # the reset logged every session out
    login(client, "9845012345", "second-password")
    assert client.get("/api/home").status_code == 200
    with pytest.raises(SystemExit, match="already exists"):
        monkeypatch.setattr(admin.getpass, "getpass", lambda prompt: "x" * 12)
        admin.main(["add-shop", "Again", "9845012345"])


def test_the_demo_shop_needs_its_own_password_in_production(conn, monkeypatch):
    monkeypatch.setattr(seed, "PASSWORD", "")
    with pytest.raises(SystemExit, match="DEMO_PASSWORD"):
        seed.main()


def test_the_sweep_backs_up_the_database_once_a_day_and_keeps_fourteen(conn):
    returned_job(conn)
    backups = db.path().parent / "backups"
    for day in range(20):
        channel.sweep(now=later(days=day))
    copies = sorted(backups.glob("sonasetu-*.db"))
    assert len(copies) == channel.BACKUPS_KEPT
    copy = sqlite3.connect(copies[-1])
    assert copy.execute("SELECT COUNT(*) FROM entry").fetchone()[0] == 3
    copy.close()
    assert "backup" not in channel.sweep(now=later(days=19))  # already done today


# --- requests, sessions, headers -----------------------------------------------------------------

def test_oversized_requests_are_refused_before_they_are_read(conn, client):
    r = client.post("/webhook/whatsapp", content=b"x", headers={"content-length": str(7 * 1024 * 1024)})
    assert r.status_code == 413
    chunks = (b"x" * 1024 * 1024 for _ in range(7))  # sent in pieces, with no size stated up front
    assert client.post("/webhook/whatsapp", content=chunks).status_code == 411


def test_security_headers_and_no_inline_script(conn, client):
    for path in ("/api/me", "/", "/health"):  # refused, the app, and public: every response carries them
        headers = client.get(path).headers
        assert headers["x-frame-options"] == "DENY" and "script-src 'self'" in headers["content-security-policy"], path
    index = app_module.HERE.parent / "web" / "index.html"
    if index.is_file():  # the CSP allows no inline script, event handler or style attribute
        source = index.read_text()
        assert "onclick=" not in source and 'style="' not in source and "<script>" not in source


def test_logging_out_ends_the_shops_other_sessions(conn):
    from fastapi.testclient import TestClient
    shop(conn)
    phone, laptop = TestClient(app_module.app, follow_redirects=False), TestClient(app_module.app, follow_redirects=False)
    login(phone)
    login(laptop)
    phone.post("/api/logout")
    assert laptop.get("/api/home").status_code == 401


def test_a_stranger_guessing_cannot_lock_the_owner_out(conn, client):
    from fastapi.testclient import TestClient
    shop(conn)
    stranger = TestClient(app_module.app, follow_redirects=False, client=("203.0.113.9", 5000))
    for _ in range(6):
        login(stranger, password="guess")
    login(client)
    assert client.get("/api/home").status_code == 200


def test_old_wrong_passwords_are_forgotten(conn, client, monkeypatch):
    shop(conn)
    for phone in ("5550000101", "5550000102"):
        login(client, phone=phone, password="guess")
    clock = time.monotonic() + app_module.LOCKOUT_SECONDS + 1
    monkeypatch.setattr(app_module.time, "monotonic", lambda: clock)
    login(client, phone="5550000103", password="guess")
    assert set(app_module.FAILED_LOGINS) == {"testclient:5550000103", "*:5550000103"}


def test_guessing_from_ever_new_addresses_still_locks_the_phone(conn, client):
    """Behind a proxy the caller can write his own address, so each guess may seem to come from somewhere new."""
    from fastapi.testclient import TestClient
    shop(conn)
    for i in range(app_module.PHONE_TRIES):
        guesser = TestClient(app_module.app, follow_redirects=False, client=(f"198.51.100.{i}", 5000))
        assert "Wrong" in login(guesser, password="guess").json()["error"]
    r = login(client)
    assert r.status_code == 400 and "Too many wrong passwords" in r.json()["error"]


def test_every_write_route_opens_its_own_transaction():
    """Each write must sit inside db.write() in the route's own code (see db.write for why)."""
    exempt = {"login", "webhook", "sim_ack", "sim_send"}  # login writes nothing; the others use their own transactions
    for route in app_module.app.routes:
        if "POST" in getattr(route, "methods", ()) and route.endpoint.__name__ not in exempt:
            assert "db.write(conn)" in inspect.getsource(route.endpoint), route.path


# --- disputes, resends, due dates, challans, privacy ---------------------------------------------

def test_a_voice_note_reason_is_kept_even_if_it_cannot_be_transcribed(conn, client, wa):
    wa.routes.update({"/media-9": {"url": "https://lookaside.example/m9", "mime_type": "audio/ogg"},
                      "lookaside.example/m9": b"OggS"})
    jeweller, _, job, _ = shop(conn, **REAL)
    entry = service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    post(client, incoming(tap(f"ack:entry:{entry}:dispute", "wamid.1")))
    post(client, incoming(voice("media-9", "wamid.2")))  # no Sarvam key: no transcript
    m = conn.execute("SELECT kind, subject_id, media FROM message WHERE wamid = 'wamid.2'").fetchone()
    assert (m["kind"], m["subject_id"]) == ("reason", entry) and m["media"].endswith(".ogg")
    assert "आपका मैसेज देखेंगे" in body_of(sent_to(wa)[-1])


def test_at_most_three_unanswered_items_are_resent_a_day(conn):
    jeweller, _, job, _ = shop(conn, cap_mg=None)
    for _ in range(12):
        service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    assert channel.scan(conn, TODAY, now=later(days=2))["resent"] == channel.RESENDS_PER_DAY
    # The 5 PM check and the dashboard button run it again the same day: nothing more goes to him.
    assert channel.scan(conn, TODAY, now=later(days=2))["resent"] == 0
    assert channel.scan(conn, TODAY + timedelta(days=1), now=later(days=3))["resent"] == channel.RESENDS_PER_DAY


def test_changing_the_due_date_tells_him_and_moves_the_reminders(conn, client):
    jeweller, rel, job, _ = shop(conn, due=TODAY - timedelta(days=1))
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    login(client)
    r = client.post(f"/api/jobs/{job}/due-date", json=dict(due_date=str(TODAY + timedelta(days=10)), reason="Customer moved the wedding"))
    assert r.json() == {"job_id": job}
    assert client.get(f"/api/orders/{job}").json()["due_changes"][0]["reason"] == "Customer moved the wedding"
    assert "Customer moved the wedding" in conn.execute("SELECT body FROM message ORDER BY id DESC").fetchone()[0]
    assert channel.scan(conn, TODAY)["reminders"] == 0
    assert not service.dashboard(conn, jeweller, TODAY)[0]["overdue"]


def test_challans_are_numbered_per_shop_with_the_year_and_cancellations_print(conn, client):
    other = service.add_jeweller(conn, "Other", "9800000009", "pw2")
    other_rel = service.add_karigar(conn, other, "X", "5550000008", "en", "karigar")
    other_job = service.create_job(conn, other, other_rel, "Ring", "plain", 9160, 300, "issued", "fixed", 0, TODAY)
    service.add_entry(conn, other, other_job, "issue", 1_000, 0, 9160, "declared")
    jeweller, rel, job, _ = shop(conn)
    entry = service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    service.void_entry(conn, jeweller, entry, "Wrong bar")
    login(client)
    c = client.get(f"/api/entries/{entry}/challan").json()
    assert c["number"] == f"SS/{FY}/0001"  # this shop's first, though the other shop wrote first
    assert c["entry"]["void_at"] and c["entry"]["void_reason"] == "Wrong bar"  # printed as CANCELLED


def test_stop_and_start(conn, client, wa):
    jeweller, _, job, _ = shop(conn, **REAL)
    post(client, incoming(text("STOP", "wamid.s")))
    assert "START" in body_of(sent_to(wa)[-1])
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    channel.flush()
    assert conn.execute("SELECT status, error FROM message WHERE kind = 'ledger'").fetchone()[:] == ("not_sent", "He sent STOP")
    post(client, incoming(text("start", "wamid.t")))
    assert conn.execute("SELECT opted_out_at FROM karigar").fetchone()[0] is None


def test_old_voice_notes_and_strangers_messages_are_deleted(conn, client, wa, monkeypatch):
    monkeypatch.setenv("SARVAM_API_KEY", "s")
    wa.routes.update({"/media-1": {"url": "https://lookaside.example/f", "mime_type": "audio/ogg"},
                      "lookaside.example/f": b"OggS", "sarvam": {"transcript": "hisaab"}})
    shop(conn, **REAL)
    post(client, incoming(voice("media-1", "wamid.v"), text("hello", "wamid.x", sender="919999999999")))
    note = conn.execute("SELECT media FROM message WHERE wamid = 'wamid.v'").fetchone()[0]
    assert (channel.media_dir() / note).exists()
    channel.sweep(now=later(days=91))
    assert not (channel.media_dir() / note).exists()
    assert conn.execute("SELECT media FROM message WHERE wamid = 'wamid.v'").fetchone()[0] is None
    assert conn.execute("SELECT COUNT(*) FROM message WHERE phone = '919999999999'").fetchone()[0] == 0


def test_an_unexpected_error_while_sending_is_retried_and_does_not_stop_the_rest(conn, wa, monkeypatch):
    jeweller, _, job, _ = shop(conn, **REAL)
    heard_from(conn)
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")
    service.add_entry(conn, jeweller, job, "issue", 2_000, 0, 9160, "declared")
    real_send, calls = whatsapp.send, []

    def first_one_breaks(*args):
        calls.append(1)
        if len(calls) == 1:
            raise http.client.IncompleteRead(b"")
        return real_send(*args)
    monkeypatch.setattr(whatsapp, "send", first_one_breaks)
    channel.flush()
    assert [r[0] for r in conn.execute("SELECT status FROM message WHERE kind = 'ledger' ORDER BY id")] == ["retry", "sent"]
