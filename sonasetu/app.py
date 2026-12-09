"""The web app: the jeweller's pages, the WhatsApp webhook, and a simulated phone for demo karigars."""
import asyncio
import hmac
import json
import logging
import os
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import quote, urlencode, urlsplit

import segno
from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from starlette.middleware.sessions import SessionMiddleware

from . import assistant, channel, db, gst, ledger, messages, seed, service, whatsapp
from .ledger import Refused, parse_g, parse_pct, parse_rupees

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("sonasetu")

HERE = Path(__file__).parent
PROD = os.environ.get("SONASETU_ENV") == "prod"
SECRET = os.environ.get("SESSION_SECRET")
if PROD and not SECRET:
    raise RuntimeError("Set SESSION_SECRET in production")
MAX_BODY = 6 * 1024 * 1024  # the largest request accepted: a 5 MB voice note and its form
SWEEP_SECONDS = 60


async def _sweeper():
    """Retries and recovery (channel.sweep), every minute, for as long as the server runs."""
    while True:
        try:
            await asyncio.to_thread(channel.sweep)
        except Exception:
            log.exception("Sweep failed")
        await asyncio.sleep(SWEEP_SECONDS)


@asynccontextmanager
async def lifespan(_app):
    db.init()
    if os.environ.get("SEED_DEMO"):
        seed.main()  # loads the demo shop only into an empty database
    task = asyncio.create_task(_sweeper())
    yield
    task.cancel()


app = FastAPI(title="SonaSetu", lifespan=lifespan)
# Without SESSION_SECRET the key is new on every start, so restarting the server logs everyone out.
# same_site=lax keeps the login cookie off form posts made from other sites.
app.add_middleware(SessionMiddleware, secret_key=SECRET or secrets.token_hex(32), same_site="lax", https_only=PROD)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                               "media-src 'self'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
}


@app.middleware("http")
async def guard(request: Request, call_next):
    """Refuse oversized requests before reading them, and send security headers with every response."""
    length = request.headers.get("content-length", "")
    if length.isdecimal() and int(length) > MAX_BODY:
        return PlainTextResponse("Request too large", 413)
    response = await call_next(request)
    response.headers.update(SECURITY_HEADERS)
    if PROD:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


templates = Jinja2Templates(directory=HERE / "templates")
templates.env.filters.update(
    g=ledger.g, pct=ledger.pct, rupees=ledger.rupees, dmy=messages.dmy,
    when=lambda ts: datetime.fromisoformat(ts).astimezone(service.IST).strftime("%d %b, %H:%M"),
    when_full=lambda ts: datetime.fromisoformat(ts).astimezone(service.IST).strftime("%d-%m-%Y %H:%M"))
templates.env.globals.update(
    STATUS={"open": "With the karigar", "settlement_sent": "Settlement sent", "settlement_disputed": "Settlement disputed",
            "to_pay": "Payment due", "payment_sent": "Payment awaiting confirmation",
            "payment_disputed": "Payment disputed", "done": "Done"},
    KIND={"issue": "Gold given", "receipt": "Finished work back", "scrap": "Scrap or unused gold back"},
    WORK={"plain": "Plain", "studded": "Studded", "antique": "Antique", "repair": "Repair", "polish": "Polish"},
    BASIS={"issued": "fine gold given", "finished": "fine gold in the finished pieces"},
    LABOUR={"per_gram": "per gram", "per_piece": "per piece", "fixed": "for the whole job"},
    METHOD={"declared": "declared, not tested", "touchstone": "touchstone", "karat_meter": "karat meter",
            "xrf": "XRF machine", "hallmark": "hallmarking centre", "refiner": "refiner's report"},
    PARTY={"karigar": "Karigar", "workshop": "Workshop"},
    LANG={"hi": "Hindi", "en": "English"},
    MODE={"upi": "UPI", "cash": "Cash"},
    STATES=gst.STATES,
    DELIVERY={"sent": "sent", "delivered": "delivered", "read": "read", "failed": "not delivered",
              "held": "waiting for him to message (WhatsApp's 24-hour window)", "retry": "will try again",
              "pending": "sending", "sending": "sending"},
    is_demo=service.is_demo,
)


class NotLoggedIn(Exception):
    pass


def get_conn(background: BackgroundTasks):
    """A connection for the request. It holds no lock: write routes open their own transaction with db.write()."""
    conn = db.connect()
    try:
        yield conn
    finally:
        conn.close()
    background.add_task(channel.flush)  # send whatever the request queued; cheap when nothing is waiting


# scope="function": the connection closes before the response is sent.
Conn = Annotated[sqlite3.Connection, Depends(get_conn, scope="function")]


def _jeweller(conn, session) -> sqlite3.Row | None:
    return conn.execute("""SELECT id, name, phone, upi_vpa, gstin, address FROM jeweller
                           WHERE id = ? AND session_epoch = ?""", (session.get("jid"), session.get("epoch", -1))).fetchone()


def current(request: Request, conn: Conn) -> sqlite3.Row:
    me = _jeweller(conn, request.session)
    if not me:
        raise NotLoggedIn
    return me


Me = Annotated[sqlite3.Row, Depends(current)]


def page(request: Request, name: str, me=None, **context):
    return templates.TemplateResponse(request, name, {"me": me, "flash": request.session.pop("flash", None), **context})


def to(path: str) -> RedirectResponse:
    return RedirectResponse(path, 303)


def back(request: Request, message: str) -> RedirectResponse:
    """Return to the page the form was on, with the message shown at the top."""
    request.session["flash"] = message
    path = urlsplit(request.headers.get("referer", "")).path
    # The path only, and never a '//host' one: a crafted Referer must not send anyone off-site.
    safe = path.startswith("/") and not path.startswith("//") and path != request.url.path
    return to(path if safe else "/")


app.add_exception_handler(NotLoggedIn, lambda request, exc: to("/login"))
app.add_exception_handler(Refused, lambda request, exc: back(request, str(exc)))
app.add_exception_handler(RequestValidationError, lambda request, exc: back(request, "Fill in every required box."))
app.add_exception_handler(sqlite3.IntegrityError,
                          lambda request, exc: back(request, "That was not accepted. Check the values and try again."))


def _date(text: str, what: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise Refused(f"{what}: pick a date") from None


def _count(text: str) -> int:
    if not text.strip():
        return 0
    if not text.strip().isdecimal():
        raise Refused("Pieces: enter a whole number")
    return int(text)


def _cap(text: str) -> int | None:
    return parse_g(text, "Gold limit") if text.strip() else None


def _weighing(gross: str, stone: str, touch: str) -> tuple[int, int, int]:
    return parse_g(gross, "Gross weight"), parse_g(stone or "0", "Stone weight", lo=0), parse_pct(touch, "Touch", lo=1)


# --- login ---------------------------------------------------------------------------------------

@app.get("/login")
def login_form(request: Request):
    return page(request, "login.html")


# shortcut: wrong-password counts live in memory, so they reset on restart and assume one server process.
# Counted per phone and address, so a stranger guessing elsewhere cannot lock the shop owner out.
FAILED_LOGINS: dict[str, list[float]] = {}
LOCKOUT_SECONDS, LOCKOUT_TRIES = 15 * 60, 5


@app.post("/login")
def login(request: Request, conn: Conn, phone: Annotated[str, Form()], password: Annotated[str, Form()]):
    key = f"{request.client.host if request.client else ''}:{''.join(c for c in phone if c.isdigit())[-10:]}"
    recent = [t for t in FAILED_LOGINS.get(key, []) if time.monotonic() - t < LOCKOUT_SECONDS]
    if len(recent) >= LOCKOUT_TRIES:
        raise Refused("Too many wrong passwords. Try again in 15 minutes.")
    jid = service.login(conn, phone, password)
    if not jid:
        FAILED_LOGINS[key] = recent + [time.monotonic()]
        raise Refused("Wrong phone number or password")
    FAILED_LOGINS.pop(key, None)
    request.session.clear()
    request.session.update(jid=jid, epoch=conn.execute("SELECT session_epoch FROM jeweller WHERE id = ?", (jid,)).fetchone()[0])
    return to("/")


@app.post("/logout")
def logout(request: Request, conn: Conn):
    """Ends every open session for this shop, on every device."""
    if me := _jeweller(conn, request.session):
        with db.write(conn):
            conn.execute("UPDATE jeweller SET session_epoch = session_epoch + 1 WHERE id = ?", (me["id"],))
    request.session.clear()
    return to("/login")


# --- the jeweller's pages ------------------------------------------------------------------------

@app.get("/")
def dashboard(request: Request, conn: Conn, me: Me):
    return page(request, "dashboard.html", me, **service.dashboard(conn, me["id"], service.today()))


@app.post("/karigars")
def add_karigar(conn: Conn, me: Me, name: Annotated[str, Form()], phone: Annotated[str, Form()],
                lang: Annotated[str, Form()], party_type: Annotated[str, Form()],
                cap: Annotated[str, Form()] = "", upi_vpa: Annotated[str, Form()] = ""):
    with db.write(conn):
        rel_id = service.add_karigar(conn, me["id"], name, phone, lang, party_type, _cap(cap), upi_vpa)
    return to(f"/karigars/{rel_id}")


@app.get("/karigars/{rel_id}")
def karigar(request: Request, rel_id: int, conn: Conn, me: Me):
    return page(request, "karigar.html", me, **service.karigar_view(conn, me["id"], rel_id))


@app.post("/karigars/{rel_id}")
def update_karigar(request: Request, rel_id: int, conn: Conn, me: Me, name: Annotated[str, Form()] = "",
                   lang: Annotated[str, Form()] = "", upi_vpa: Annotated[str, Form()] = "",
                   cap: Annotated[str, Form()] = "", gstin: Annotated[str, Form()] = "",
                   address: Annotated[str, Form()] = "", state_code: Annotated[str, Form()] = ""):
    with db.write(conn):
        service.update_karigar(conn, me["id"], rel_id, _cap(cap), gstin, address, state_code,
                               name=name or None, lang=lang or None, upi_vpa=upi_vpa)
    request.session["flash"] = "Saved."
    return to(f"/karigars/{rel_id}")


@app.get("/profile")
def profile(request: Request, me: Me):
    return page(request, "profile.html", me)


@app.post("/profile")
def save_profile(request: Request, conn: Conn, me: Me, upi_vpa: Annotated[str, Form()] = "",
                 gstin: Annotated[str, Form()] = "", address: Annotated[str, Form()] = ""):
    with db.write(conn):
        service.update_profile(conn, me["id"], upi_vpa, gstin, address)
    request.session["flash"] = "Saved."
    return to("/profile")


def _rate(text: str) -> int | None:
    return parse_rupees(text, "Gold rate", lo=1) if text.strip() else None


@app.get("/entries/{entry_id}/challan")
def challan(request: Request, entry_id: int, conn: Conn, me: Me, rate: str = ""):
    data = service.challan(conn, me["id"], entry_id)
    value = gst.value_paise(data["entry"]["fine_mg"], _rate(rate))
    return page(request, "challan.html", me, rate=rate, value=value, copies=("Original for the job worker",
                "Duplicate for the transporter", "Triplicate for the jeweller"), **data)


@app.get("/exports/job-work.csv")
def job_work_csv(conn: Conn, me: Me, start: str, end: str, rate: str = ""):
    rows = service.job_work_rows(conn, me["id"], _date(start, "From"), _date(end, "To"))
    return PlainTextResponse(gst.ca_csv(rows, _rate(rate)), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="sonasetu-job-work-{start}-to-{end}.csv"'})


@app.post("/karigars/{rel_id}/jobs")
def new_job(rel_id: int, conn: Conn, me: Me,
            title: Annotated[str, Form()], work_type: Annotated[str, Form()], target_touch: Annotated[str, Form()],
            wastage: Annotated[str, Form()], basis: Annotated[str, Form()], labour_basis: Annotated[str, Form()],
            labour: Annotated[str, Form()], due_date: Annotated[str, Form()], gross: Annotated[str, Form()],
            touch: Annotated[str, Form()], touch_method: Annotated[str, Form()],
            occasion_date: Annotated[str, Form()] = "", stone: Annotated[str, Form()] = ""):
    """A job starts with its first lot of gold. If the lot is refused, the job is not created either."""
    with db.write(conn):
        job_id = service.create_job(
            conn, me["id"], rel_id, title, work_type, parse_pct(target_touch, "Finished touch", lo=1),
            parse_pct(wastage, "Wastage"), basis, labour_basis, parse_rupees(labour, "Labour"),
            _date(due_date, "Due date"), _date(occasion_date, "Occasion date") if occasion_date else None)
        service.add_entry(conn, me["id"], job_id, "issue", *_weighing(gross, stone, touch), touch_method)
    return to(f"/jobs/{job_id}")


def _upi(view: dict, me: sqlite3.Row) -> dict | None:
    """A UPI link and QR for whoever owes the money. It goes bank to bank; this app never holds it."""
    s, left = view["settlement"], view["left"]
    if view["status"] != "to_pay" or left["cash"] <= 0:
        return None
    payee_vpa, payee = (me["upi_vpa"], me["name"]) if left["karigar_pays"] else (view["rel"]["upi_vpa"], view["rel"]["name"])
    if not payee_vpa:
        return None
    amount = left["cash"]
    link = "upi://pay?" + urlencode(
        {"pa": payee_vpa, "pn": payee, "am": f"{amount // 100}.{amount % 100:02d}", "cu": "INR",
         "tn": f"SonaSetu order {view['job']['id']}", "tr": f"SS{s['id']}"}, quote_via=quote)
    return {"link": link, "qr": Markup(segno.make(link, error="m").svg_inline(scale=4))}


@app.get("/jobs/{job_id}")
def job(request: Request, job_id: int, conn: Conn, me: Me):
    view = service.job_view(conn, me["id"], job_id)
    return page(request, "job.html", me, upi=_upi(view, me), numbers=service.challan_numbers(conn, me["id"]), **view)


@app.post("/jobs/{job_id}/entries")
def add_entry(job_id: int, conn: Conn, me: Me, kind: Annotated[str, Form()], gross: Annotated[str, Form()],
              touch: Annotated[str, Form()], touch_method: Annotated[str, Form()],
              stone: Annotated[str, Form()] = "", pieces: Annotated[str, Form()] = "", note: Annotated[str, Form()] = ""):
    with db.write(conn):
        service.add_entry(conn, me["id"], job_id, kind, *_weighing(gross, stone, touch), touch_method, _count(pieces), note)
    return to(f"/jobs/{job_id}")


@app.post("/jobs/{job_id}/due-date")
def change_due_date(job_id: int, conn: Conn, me: Me, due_date: Annotated[str, Form()], reason: Annotated[str, Form()]):
    with db.write(conn):
        service.change_due_date(conn, me["id"], job_id, _date(due_date, "New due date"), reason)
    return to(f"/jobs/{job_id}")


@app.post("/entries/{entry_id}/void")
def void_entry(entry_id: int, conn: Conn, me: Me, reason: Annotated[str, Form()]):
    with db.write(conn):
        job_id = service.void_entry(conn, me["id"], entry_id, reason)
    return to(f"/jobs/{job_id}")


@app.post("/jobs/{job_id}/settlement")
def propose_settlement(job_id: int, conn: Conn, me: Me, bhav: Annotated[str, Form()] = ""):
    with db.write(conn):
        service.propose_settlement(conn, me["id"], job_id, parse_rupees(bhav, "Gold rate", lo=1) if bhav.strip() else None)
    return to(f"/jobs/{job_id}")


@app.post("/settlements/{settlement_id}/void")
def void_settlement(settlement_id: int, conn: Conn, me: Me, reason: Annotated[str, Form()]):
    with db.write(conn):
        job_id = service.void_settlement(conn, me["id"], settlement_id, reason)
    return to(f"/jobs/{job_id}")


@app.post("/settlements/{settlement_id}/payment")
def record_payment(settlement_id: int, conn: Conn, me: Me, mode: Annotated[str, Form()], ref: Annotated[str, Form()] = "",
                   amount: Annotated[str, Form()] = ""):
    parsed = None
    if amount.strip():
        parsed = parse_g(amount, "Gold") if mode == "gold" else parse_rupees(amount, "Amount", lo=1)
    with db.write(conn):
        job_id = service.record_payment(conn, me["id"], settlement_id, mode, ref, parsed)
    return to(f"/jobs/{job_id}")


@app.post("/payments/{payment_id}/void")
def void_payment(payment_id: int, conn: Conn, me: Me, reason: Annotated[str, Form()]):
    with db.write(conn):
        job_id = service.void_payment(conn, me["id"], payment_id, reason)
    return to(f"/jobs/{job_id}")


# --- the simulated phone, for demo karigars only -------------------------------------------------
# Taps, typed questions and voice notes go through channel.receive() and channel.process(), exactly like
# WhatsApp, but scoped to the logged-in jeweller. Only demo karigars (555... numbers, which no real phone can
# have) can be answered here, so no shop can confirm a line on a real karigar's behalf.

def _sim_rel(request: Request, rel_id: int) -> tuple[int, sqlite3.Row]:
    conn = db.connect()
    try:
        me = _jeweller(conn, request.session)
        if not me:
            raise NotLoggedIn
        rel = service.relationship(conn, me["id"], rel_id)
        if not service.is_demo(rel["phone"]):
            raise Refused("This is a real karigar. Only he can answer, on WhatsApp.")
        return me["id"], rel
    finally:
        conn.close()


def _sim_receive(jid: int, rel: sqlite3.Row, **message) -> int:
    conn = db.connect()
    try:
        with db.write(conn):
            return channel.receive(conn, rel["phone"], channel="sim", scope=jid, **message)
    finally:
        conn.close()


@app.get("/sim")
def sim_home(request: Request, conn: Conn, me: Me):
    rels = service.relationships(conn, me["id"])
    return to(f"/sim/{rels[0]['id']}") if rels else page(request, "sim.html", me, rels=[], rel=None)


@app.get("/sim/{rel_id}")
def sim(request: Request, rel_id: int, conn: Conn, me: Me):
    rel = service.relationship(conn, me["id"], rel_id)
    feed = service.feed(conn, rel["karigar_id"], me["id"]) + service.sim_messages(conn, rel["karigar_id"], me["id"])
    return page(request, "sim.html", me, rels=service.relationships(conn, me["id"]), rel=rel,
                feed=sorted(feed, key=lambda m: m["at"]), buttons=messages.buttons(rel["lang"]),
                demo=service.is_demo(rel["phone"]), whatsapp_on=whatsapp.configured(),
                assistant=" then ".join(name.capitalize() for name, _, ready in assistant.BACKENDS if ready()) or "keyword rules",
                balance=[messages.balance(rel["lang"], **b) for b in service.balances(conn, rel["karigar_id"], me["id"])])


@app.post("/sim/{rel_id}/ack")
def sim_ack(request: Request, rel_id: int, subject: Annotated[str, Form()], subject_id: Annotated[int, Form()],
            action: Annotated[str, Form()]):
    jid, rel = _sim_rel(request, rel_id)
    channel.process([_sim_receive(jid, rel, kind="button", body=f"ack:{subject}:{subject_id}:{action}")])
    return to(f"/sim/{rel_id}")


@app.post("/sim/{rel_id}/send")
def sim_send(request: Request, rel_id: int, text: Annotated[str, Form()] = "",
             audio: Annotated[UploadFile | None, File()] = None):
    jid, rel = _sim_rel(request, rel_id)
    if audio is not None and audio.filename:
        name = channel.save_audio(audio.file.read(channel.MAX_AUDIO + 1), audio.content_type)
        message_id = _sim_receive(jid, rel, kind="audio", media=name)
    else:
        message_id = _sim_receive(jid, rel, kind="text", body=service.text(text, "Message", 500))
    channel.process([message_id])
    return to(f"/sim/{rel_id}")


@app.get("/media/{message_id}")
def media(message_id: int, conn: Conn, me: Me):
    """A karigar's voice note, only for the jeweller it concerns."""
    m = conn.execute("SELECT media FROM message WHERE id = ? AND jeweller_id = ?", (message_id, me["id"])).fetchone()
    if not m or not m["media"] or m["media"].startswith("wa:") or Path(m["media"]).name != m["media"]:
        raise Refused("Voice note not found")
    return FileResponse(channel.media_dir() / m["media"])


# --- reminders, WhatsApp, health -----------------------------------------------------------------

@app.post("/reminders")
def run_reminders(request: Request, conn: Conn, me: Me):
    with db.write(conn):
        counts = channel.scan(conn, service.today(), me["id"])

    def n(count: int, thing: str) -> str:
        return f"{count} {thing}{'' if count == 1 else 's'}"
    request.session["flash"] = (f"Reminder check done: {n(counts['reminders'], 'reminder')} and "
                                f"{n(counts['resent'], 'unanswered message')} sent to karigars, "
                                f"{n(counts['escalations'], 'alert')} to you. Each goes out at most once a day.")
    return to("/")


@app.post("/tasks/deadline-scan")
def deadline_scan(request: Request, conn: Conn):
    """For the scheduler (GitHub Actions cron), with the X-Cron-Token header. The token is checked before any lock."""
    token = os.environ.get("CRON_TOKEN")
    if not token or not hmac.compare_digest(token, request.headers.get("x-cron-token", "")):
        return JSONResponse({"error": "forbidden"}, 403)
    with db.write(conn):
        return channel.scan(conn, service.today())


@app.get("/webhook/whatsapp")
def webhook_verify(request: Request):
    """Meta calls this once, when the webhook is set up."""
    q = request.query_params
    token = os.environ.get("WHATSAPP_VERIFY_TOKEN")
    if token and q.get("hub.mode") == "subscribe" and hmac.compare_digest(token, q.get("hub.verify_token", "")):
        return PlainTextResponse(q.get("hub.challenge", ""))
    return PlainTextResponse("forbidden", 403)


def _store_webhook(inbound: list[dict], statuses: list[dict]) -> list[int]:
    conn = db.connect()
    try:
        with db.write(conn):
            ids = [i for m in inbound if (i := channel.receive(conn, m["phone"], channel="whatsapp", kind=m["kind"],
                                                               body=m.get("body"), media=m.get("media"), wamid=m["wamid"]))]
            channel.record_statuses(conn, statuses)
        return ids
    finally:
        conn.close()


@app.post("/webhook/whatsapp")
async def webhook(request: Request, background: BackgroundTasks):
    """Store what WhatsApp sent and reply 200 at once. Answers are worked out in the background; anything that
    fails there stays stored and is retried by the sweep, so Meta never needs to send it again."""
    body = await request.body()  # at most MAX_BODY, enforced by the guard middleware
    if not whatsapp.verify_signature(body, request.headers.get("x-hub-signature-256")):
        return PlainTextResponse("bad signature", 403)
    try:
        inbound, statuses = whatsapp.parse(json.loads(body))
    except ValueError:
        return PlainTextResponse("ok")  # not JSON: nothing to do, and a retry would not help
    ids = await asyncio.to_thread(_store_webhook, inbound, statuses)  # off the event loop: SQLite may wait for a lock
    if ids:
        background.add_task(channel.process, ids)
    return PlainTextResponse("ok")


@app.get("/health")
def health(conn: Conn):
    conn.execute("SELECT 1 FROM jeweller LIMIT 1")
    return {"ok": True}
