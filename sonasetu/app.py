"""The server: the JSON API behind the jeweller's app, the WhatsApp webhook, and the simulated phone for demo karigars.

The app itself is the React build in web/dist, served from here so everything is one origin and one deploy.
"""
import asyncio
import base64
import binascii
import dataclasses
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
from urllib.parse import quote, urlencode

import segno
from fastapi import BackgroundTasks, Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from starlette.middleware.sessions import SessionMiddleware

from . import assistant, channel, db, gst, messages, seed, service, voice, whatsapp
from .ledger import Refused, parse_g, parse_pct, parse_rupees

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("sonasetu")

HERE = Path(__file__).parent
DIST = HERE.parent / "web" / "dist"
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
    channel.recover()
    task = asyncio.create_task(_sweeper())
    yield
    task.cancel()


app = FastAPI(title="SonaSetu", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
# Without SESSION_SECRET the key is new on every start, so restarting the server logs everyone out.
# same_site=lax keeps the login cookie off requests that other sites start.
app.add_middleware(SessionMiddleware, secret_key=SECRET or secrets.token_hex(32), same_site="lax", https_only=PROD)

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
                               "media-src 'self' blob:; form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
}


@app.middleware("http")
async def guard(request: Request, call_next):
    """Refuse oversized requests before reading them, and send security headers with every response."""
    length = request.headers.get("content-length", "")
    if request.method == "POST" and not length.isdecimal():
        return PlainTextResponse("Length required", 411)  # a body sent in chunks states no size, so it could be any size
    if length.isdecimal() and int(length) > MAX_BODY:
        return PlainTextResponse("Request too large", 413)
    response = await call_next(request)
    response.headers.update(SECURITY_HEADERS)
    if PROD:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    return response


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


def _error(status: int, message: str) -> JSONResponse:
    return JSONResponse({"error": message}, status)


app.add_exception_handler(NotLoggedIn, lambda request, exc: _error(401, "Log in to continue."))
app.add_exception_handler(Refused, lambda request, exc: _error(400, str(exc)))
app.add_exception_handler(RequestValidationError, lambda request, exc: _error(422, "Fill in every required box."))
app.add_exception_handler(sqlite3.IntegrityError,
                          lambda request, exc: _error(400, "That was not accepted. Check the values and try again."))


def plain(x):
    """Database rows, dataclasses and the containers holding them, as JSON-ready values."""
    if isinstance(x, sqlite3.Row):
        return {k: x[k] for k in x.keys()}
    if isinstance(x, dict):
        return {k: plain(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [plain(v) for v in x]
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        return dataclasses.asdict(x)
    return x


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
    if len(text.strip()) > 6:
        raise Refused("Pieces: at most 999999")
    return int(text)


def _cap(text: str) -> int | None:
    return parse_g(text, "Gold limit") if text.strip() else None


def _rate(text: str) -> int | None:
    return parse_rupees(text, "Gold rate", lo=1) if text.strip() else None


def _weighing(gross: str, stone: str, touch: str) -> tuple[int, int, int]:
    return parse_g(gross, "Gross weight"), parse_g(stone or "0", "Stone weight", lo=0), parse_pct(touch, "Touch", lo=1)


# Amounts arrive as the text the jeweller typed ("24.360"), never as floats, and are parsed exactly here.

class LoginIn(BaseModel):
    phone: str
    password: str


class KarigarIn(BaseModel):
    name: str
    phone: str
    lang: str
    party_type: str
    cap: str = ""
    upi_vpa: str = ""


class KarigarEdit(BaseModel):
    name: str = ""
    lang: str = ""
    upi_vpa: str = ""
    cap: str = ""
    gstin: str = ""
    address: str = ""
    state_code: str = ""


class ProfileIn(BaseModel):
    upi_vpa: str = ""
    gstin: str = ""
    address: str = ""


class Weighing(BaseModel):
    gross: str
    touch: str
    touch_method: str
    stone: str = ""
    photo: str = ""  # the photo of the scale, as a data: URL


def _photo(data_url: str) -> str | None:
    """Save the photo of the scale and return its file name, or None if there is none.
    shortcut: saved before the line is written, so a refused line leaves an unused file behind; harmless."""
    if not data_url:
        return None
    head, _, data = data_url.partition(",")
    try:
        if not (head.startswith("data:image/") and head.endswith(";base64")):
            raise ValueError
        return channel.save_photo(base64.b64decode(data, validate=True))
    except (ValueError, binascii.Error):
        raise Refused("That is not a photo. Take one, or pick a JPEG or PNG.") from None


class JobIn(Weighing):
    title: str
    work_type: str
    target_touch: str
    wastage: str
    basis: str
    labour_basis: str
    labour: str
    due_date: str
    occasion_date: str = ""


class EntryIn(Weighing):
    kind: str
    pieces: str = ""
    note: str = ""


class DueIn(BaseModel):
    due_date: str
    reason: str


class ReasonIn(BaseModel):
    reason: str


class SettlementIn(BaseModel):
    bhav: str = ""


class PaymentIn(BaseModel):
    mode: str
    ref: str = ""
    amount: str = ""


class AckIn(BaseModel):
    subject: str
    subject_id: int
    action: str


# --- login ---------------------------------------------------------------------------------------

# shortcut: wrong-password counts live in memory, so they reset on restart and assume one server process.
# Counted per phone and address, so a stranger guessing elsewhere cannot lock the shop owner out. Also counted per
# phone from every address, with a higher limit: behind a proxy the caller can write his own address, so that
# count is what stops guessing without end. Its cost: 30 wrong tries lock the owner out too, for 15 minutes.
FAILED_LOGINS: dict[str, list[float]] = {}
LOCKOUT_SECONDS, LOCKOUT_TRIES, PHONE_TRIES = 15 * 60, 5, 30


def _me(me: sqlite3.Row) -> dict:
    return dict(plain(me), today=service.today().isoformat(), states=gst.STATES)


@app.post("/api/login")
def login(request: Request, conn: Conn, body: LoginIn):
    phone = "".join(c for c in body.phone if c.isdigit())[-10:]
    key, everywhere = f"{request.client.host if request.client else ''}:{phone}", f"*:{phone}"
    clock = time.monotonic()
    recent, anywhere = ([t for t in FAILED_LOGINS.get(k, []) if clock - t < LOCKOUT_SECONDS] for k in (key, everywhere))
    if len(recent) >= LOCKOUT_TRIES or len(anywhere) >= PHONE_TRIES:
        raise Refused("Too many wrong passwords. Try again in 15 minutes.")
    jid = service.login(conn, body.phone, body.password)
    if not jid:
        for k, tries in list(FAILED_LOGINS.items()):  # list(): other requests may change it meanwhile
            if clock - tries[-1] >= LOCKOUT_SECONDS:
                FAILED_LOGINS.pop(k, None)  # tries older than the lockout no longer count, so the list cannot grow without end
        FAILED_LOGINS[key], FAILED_LOGINS[everywhere] = recent + [clock], anywhere + [clock]
        raise Refused("Wrong phone number or password")
    FAILED_LOGINS.pop(key, None)
    request.session.clear()
    request.session.update(jid=jid, epoch=conn.execute("SELECT session_epoch FROM jeweller WHERE id = ?", (jid,)).fetchone()[0])
    return _me(_jeweller(conn, request.session))


@app.post("/api/logout")
def logout(request: Request, conn: Conn):
    """Ends every open session for this shop, on every device."""
    if me := _jeweller(conn, request.session):
        with db.write(conn):
            conn.execute("UPDATE jeweller SET session_epoch = session_epoch + 1 WHERE id = ?", (me["id"],))
    request.session.clear()
    return {"ok": True}


@app.get("/api/me")
def whoami(me: Me):
    return _me(me)


# --- what the jeweller's screens show ------------------------------------------------------------

def _left(conn, job_id: int) -> dict | None:
    """What an accepted settlement still needs, or None before the karigar accepts one."""
    s = conn.execute("SELECT * FROM settlement_live WHERE job_id = ?", (job_id,)).fetchone()
    return service.owed(conn, s) if s and s["ack"] == "confirm" else None


def _orders(conn, me_id: int, include_done: bool) -> list[dict]:
    jobs = service.dashboard(conn, me_id, service.today(), include_done)
    return [dict(j, left=_left(conn, j["id"]) if j["status"] in ("to_pay", "payment_sent", "payment_disputed") else None)
            for j in jobs]


def _karigars(conn, me_id: int, orders: list[dict]) -> list[dict]:
    rows = []
    for k in service.relationships(conn, me_id):
        mine = [o for o in orders if o["relationship_id"] == k["id"]]
        heard = service.last_heard(conn, k["karigar_id"])
        rows.append(dict(k, open_orders=len(mine), late=sum(o["overdue"] for o in mine), silent=any(o["silent"] for o in mine),
                         last_heard=heard.isoformat() if heard else None, demo=service.is_demo(k["phone"])))
    return rows


@app.get("/api/home")
def home(conn: Conn, me: Me):
    orders = _orders(conn, me["id"], include_done=False)
    karigars = _karigars(conn, me["id"], orders)
    owe = [o["left"] for o in orders if o["left"]]
    return dict(
        today=service.today().isoformat(), orders=orders, karigars=karigars,
        gold_out_mg=sum(k["held"] for k in karigars if k["held"] > 0),
        late=sum(o["overdue"] for o in orders), late_mg=sum(o["out_mg"] for o in orders if o["overdue"]),
        you_owe_paise=sum(left["cash"] for left in owe if not left["karigar_pays"] and left["cash"] > 0),
        owed_to_you_paise=sum(left["cash"] for left in owe if left["karigar_pays"] and left["cash"] > 0))


@app.get("/api/orders")
def orders(conn: Conn, me: Me):
    return dict(today=service.today().isoformat(), orders=_orders(conn, me["id"], include_done=True))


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
    return {"link": link, "qr": segno.make(link, error="m").svg_data_uri(scale=4)}


@app.get("/api/orders/{job_id}")
def order(job_id: int, conn: Conn, me: Me):
    v = service.job_view(conn, me["id"], job_id)
    numbers = service.challan_numbers(conn, me["id"])
    return dict(
        today=service.today().isoformat(), status=v["status"], job=plain(v["job"]), karigar=plain(v["rel"]),
        demo=service.is_demo(v["rel"]["phone"]),
        entries=[dict(plain(e), challan=numbers.get(e["id"]) if e["kind"] == "issue" else None) for e in v["entries"]],
        rec=plain(v["rec"]), settlement=plain(v["settlement"]), payments=plain(v["payments"]), left=v["left"],
        upi=_upi(v, me),
        due_changes=plain(conn.execute("SELECT due_date, reason, created_at FROM due_change WHERE job_id = ? ORDER BY id",
                                       (job_id,)).fetchall()),
        delivery={k: dict(status=m["status"], error=m["error"]) for k, m in v["delivery"].items()},
        said={k: [dict(id=m["id"], text=m["body"] or "", audio=bool(m["media"]) and not m["media"].startswith("wa:"))
                  for m in ms] for k, ms in v["reasons"].items()})


@app.get("/api/karigars")
def karigars(conn: Conn, me: Me):
    return dict(karigars=_karigars(conn, me["id"], _orders(conn, me["id"], include_done=False)))


@app.post("/api/karigars")
def add_karigar(conn: Conn, me: Me, body: KarigarIn):
    with db.write(conn):
        rel_id = service.add_karigar(conn, me["id"], body.name, body.phone, body.lang, body.party_type, _cap(body.cap),
                                     body.upi_vpa)
    return {"id": rel_id}


@app.get("/api/karigars/{rel_id}")
def karigar(rel_id: int, conn: Conn, me: Me):
    rel = service.relationship(conn, me["id"], rel_id)
    open_orders = {o["id"]: o for o in _orders(conn, me["id"], include_done=False) if o["relationship_id"] == rel_id}
    jobs = [dict(j, out_mg=service.summary(conn, j).out, overdue=open_orders.get(j["id"], {}).get("overdue", False))
            for j in conn.execute("SELECT * FROM job_now WHERE relationship_id = ? ORDER BY id DESC", (rel_id,)).fetchall()]
    for j in jobs:
        j["status"] = service.status(conn, j["id"])
    answers = dict(conn.execute(
        """SELECT COALESCE(e.ack, 'waiting'), COUNT(*) FROM entry_live e JOIN job j ON j.id = e.job_id
           WHERE j.relationship_id = ? GROUP BY 1""", (rel_id,)).fetchall())
    heard = service.last_heard(conn, rel["karigar_id"])
    return dict(karigar=dict(plain(rel), held=service.exposure(conn, rel_id), demo=service.is_demo(rel["phone"]),
                             last_heard=heard.isoformat() if heard else None),
                orders=jobs, today=service.today().isoformat(),
                record=dict(orders=len(jobs), done=sum(j["status"] == "done" for j in jobs),
                            late=sum(j["overdue"] for j in jobs), confirmed=answers.get("confirm", 0),
                            disputed=answers.get("dispute", 0), waiting=answers.get("waiting", 0)))


@app.post("/api/karigars/{rel_id}")
def update_karigar(rel_id: int, conn: Conn, me: Me, body: KarigarEdit):
    with db.write(conn):
        service.update_karigar(conn, me["id"], rel_id, _cap(body.cap), body.gstin, body.address, body.state_code,
                               name=body.name or None, lang=body.lang or None, upi_vpa=body.upi_vpa)
    return {"ok": True}


@app.post("/api/profile")
def save_profile(conn: Conn, me: Me, body: ProfileIn):
    with db.write(conn):
        service.update_profile(conn, me["id"], body.upi_vpa, body.gstin, body.address)
    return _me(conn.execute("SELECT id, name, phone, upi_vpa, gstin, address FROM jeweller WHERE id = ?",
                            (me["id"],)).fetchone())


# --- job-work records -----------------------------------------------------------------------------

@app.get("/api/challans")
def challans(conn: Conn, me: Me):
    numbers = service.challan_numbers(conn, me["id"])
    rows = conn.execute("""SELECT e.id, e.created_at, e.gross_mg, e.fine_mg, e.void_at, j.id AS job_id, j.title,
                                  r.name AS karigar FROM entry_all e JOIN job j ON j.id = e.job_id
                           JOIN relationship r ON r.id = j.relationship_id
                           WHERE r.jeweller_id = ? AND e.kind = 'issue' ORDER BY e.id DESC""", (me["id"],)).fetchall()
    return dict(challans=[dict(plain(r), number=numbers[r["id"]]) for r in rows], today=service.today().isoformat())


@app.get("/api/entries/{entry_id}/challan")
def challan(entry_id: int, conn: Conn, me: Me, rate: str = ""):
    data = service.challan(conn, me["id"], entry_id)
    shop = {k: data["shop"][k] for k in ("name", "phone", "gstin", "address")}  # never the password hash
    return dict(plain({k: v for k, v in data.items() if k != "shop"}), shop=shop,
                value=gst.value_paise(data["entry"]["fine_mg"], _rate(rate)))


@app.get("/api/exports/job-work.csv")
def job_work_csv(conn: Conn, me: Me, start: str, end: str, rate: str = ""):
    rows = service.job_work_rows(conn, me["id"], _date(start, "From"), _date(end, "To"))
    return PlainTextResponse(gst.ca_csv(rows, _rate(rate)), media_type="text/csv", headers={
        "Content-Disposition": f'attachment; filename="sonasetu-job-work-{start}-to-{end}.csv"'})


# --- writing to the ledger -----------------------------------------------------------------------

@app.post("/api/karigars/{rel_id}/jobs")
def new_job(rel_id: int, conn: Conn, me: Me, body: JobIn):
    """A job starts with its first lot of gold. If the lot is refused, the job is not created either."""
    photo = _photo(body.photo)
    with db.write(conn):
        job_id = service.create_job(
            conn, me["id"], rel_id, body.title, body.work_type, parse_pct(body.target_touch, "Finished touch", lo=1),
            parse_pct(body.wastage, "Wastage"), body.basis, body.labour_basis, parse_rupees(body.labour, "Labour"),
            _date(body.due_date, "Due date"), _date(body.occasion_date, "Occasion date") if body.occasion_date else None)
        service.add_entry(conn, me["id"], job_id, "issue", *_weighing(body.gross, body.stone, body.touch), body.touch_method,
                          photo=photo)
    return {"id": job_id}


@app.post("/api/jobs/{job_id}/entries")
def add_entry(job_id: int, conn: Conn, me: Me, body: EntryIn):
    photo = _photo(body.photo)
    with db.write(conn):
        entry_id = service.add_entry(conn, me["id"], job_id, body.kind, *_weighing(body.gross, body.stone, body.touch),
                                     body.touch_method, _count(body.pieces), body.note, photo)
    return {"id": entry_id, "job_id": job_id}


@app.get("/api/entries/{entry_id}/photo")
def photo(entry_id: int, conn: Conn, me: Me):
    """The photo of the scale for one line, only for the shop that wrote it."""
    p = conn.execute("""SELECT p.file FROM photo p JOIN entry e ON e.id = p.entry_id JOIN job j ON j.id = e.job_id
                        JOIN relationship r ON r.id = j.relationship_id WHERE p.entry_id = ? AND r.jeweller_id = ?""",
                     (entry_id, me["id"])).fetchone()
    if not p:
        raise Refused("Photo not found")
    return FileResponse(channel.media_dir() / p["file"])


@app.post("/api/jobs/{job_id}/due-date")
def change_due_date(job_id: int, conn: Conn, me: Me, body: DueIn):
    with db.write(conn):
        service.change_due_date(conn, me["id"], job_id, _date(body.due_date, "New due date"), body.reason)
    return {"job_id": job_id}


@app.post("/api/entries/{entry_id}/void")
def void_entry(entry_id: int, conn: Conn, me: Me, body: ReasonIn):
    with db.write(conn):
        return {"job_id": service.void_entry(conn, me["id"], entry_id, body.reason)}


@app.post("/api/jobs/{job_id}/settlement")
def propose_settlement(job_id: int, conn: Conn, me: Me, body: SettlementIn):
    with db.write(conn):
        settlement_id = service.propose_settlement(conn, me["id"], job_id, _rate(body.bhav))
    return {"id": settlement_id, "job_id": job_id}


@app.post("/api/settlements/{settlement_id}/void")
def void_settlement(settlement_id: int, conn: Conn, me: Me, body: ReasonIn):
    with db.write(conn):
        return {"job_id": service.void_settlement(conn, me["id"], settlement_id, body.reason)}


@app.post("/api/settlements/{settlement_id}/payment")
def record_payment(settlement_id: int, conn: Conn, me: Me, body: PaymentIn):
    amount = None
    if body.amount.strip():
        amount = parse_g(body.amount, "Gold") if body.mode == "gold" else parse_rupees(body.amount, "Amount", lo=1)
    with db.write(conn):
        return {"job_id": service.record_payment(conn, me["id"], settlement_id, body.mode, body.ref, amount)}


@app.post("/api/payments/{payment_id}/void")
def void_payment(payment_id: int, conn: Conn, me: Me, body: ReasonIn):
    with db.write(conn):
        return {"job_id": service.void_payment(conn, me["id"], payment_id, body.reason)}


@app.post("/api/reminders")
def run_reminders(conn: Conn, me: Me):
    """The home screen's 'Check now'. Each reminder goes out at most once a day."""
    with db.write(conn):
        counts = channel.scan(conn, service.today(), me["id"])
    return dict(counts, whatsapp_on=whatsapp.configured())  # so the screen never says "sent" when nothing can be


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


@app.get("/api/sim/{rel_id}")
def sim(rel_id: int, conn: Conn, me: Me):
    rel = service.relationship(conn, me["id"], rel_id)
    feed = service.feed(conn, rel["karigar_id"], me["id"]) + service.sim_messages(conn, rel["karigar_id"], me["id"])
    latest = conn.execute("SELECT MAX(id) FROM job WHERE relationship_id = ?", (rel_id,)).fetchone()[0]
    return dict(
        karigar=dict(id=rel["id"], name=rel["name"], lang=rel["lang"], phone=rel["phone"], latest_order=latest),
        feed=sorted(feed, key=lambda m: m["at"]), buttons=messages.buttons(rel["lang"]),
        demo=service.is_demo(rel["phone"]), whatsapp_on=whatsapp.configured(), voice_on=voice.configured(),
        assistant=" then ".join(name.capitalize() for name, _, ready in assistant.BACKENDS if ready()) or "keyword rules",
        balance=[messages.balance(rel["lang"], **b) for b in service.balances(conn, rel["karigar_id"], me["id"])])


@app.post("/api/sim/{rel_id}/ack")
def sim_ack(request: Request, rel_id: int, body: AckIn):
    jid, rel = _sim_rel(request, rel_id)
    channel.process([_sim_receive(jid, rel, kind="button", body=f"ack:{body.subject}:{body.subject_id}:{body.action}")])
    return {"ok": True}


@app.post("/api/sim/{rel_id}/send")
def sim_send(request: Request, rel_id: int, text: Annotated[str, Form()] = "",
             audio: Annotated[UploadFile | None, File()] = None):
    jid, rel = _sim_rel(request, rel_id)
    if audio is not None and audio.filename:
        name = channel.save_audio(audio.file.read(channel.MAX_AUDIO + 1), audio.content_type)
        message_id = _sim_receive(jid, rel, kind="audio", media=name)
    else:
        message_id = _sim_receive(jid, rel, kind="text", body=service.text(text, "Message", 500))
    channel.process([message_id])
    return {"ok": True}


@app.get("/api/sim/{rel_id}/speech")
def sim_speech(rel_id: int, conn: Conn, me: Me, subject: str, id: int):
    """A message on the demo phone read aloud: the voice note WhatsApp would send with it."""
    rel = service.relationship(conn, me["id"], rel_id)
    feed = service.feed(conn, rel["karigar_id"], me["id"]) + service.sim_messages(conn, rel["karigar_id"], me["id"])
    said = next((m for m in feed if m["who"] != "karigar" and m.get("subject") == subject and m.get("id") == id), None)
    if not said or not said["text"]:
        raise Refused("Message not found")
    try:
        return _audio(voice.speak(said["text"], channel.media_dir() / "speech", said["lang"] or rel["lang"]))
    except voice.Unavailable as e:
        raise Refused(f"Could not make the voice note: {e}") from None


@app.get("/api/media/{message_id}")
def media(message_id: int, conn: Conn, me: Me):
    """A karigar's voice note, only for the jeweller it concerns."""
    m = conn.execute("SELECT media FROM message WHERE id = ? AND jeweller_id = ?", (message_id, me["id"])).fetchone()
    if not m or not m["media"] or m["media"].startswith("wa:") or Path(m["media"]).name != m["media"]:
        raise Refused("Voice note not found")
    return _audio(channel.media_dir() / m["media"])


def _audio(path: Path) -> FileResponse:
    """Typed from the file's ending: the server image has no system list of file types, and with nosniff set a
    browser may refuse to play audio sent as application/octet-stream."""
    return FileResponse(path, media_type=voice.MIME.get(path.suffix, "application/octet-stream"))


# --- the scheduler, WhatsApp, health -------------------------------------------------------------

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
    body = await request.body()  # at most MAX_BODY: the guard middleware refuses anything larger or of unstated size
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


# --- the app itself ------------------------------------------------------------------------------
# Registered last: every path the API does not claim gets the React app, which routes on the client.

if (DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def spa(path: str):
    if path.startswith(("api/", "tasks/", "webhook/")):
        raise HTTPException(404)
    file = (DIST / path).resolve()
    if path and file.is_file() and DIST.resolve() in file.parents:
        return FileResponse(file)
    index = DIST / "index.html"
    if not index.is_file():
        return PlainTextResponse("The app is not built yet. Run: pnpm --dir web install && pnpm --dir web build", 503)
    return FileResponse(index, headers={"Cache-Control": "no-cache"})
