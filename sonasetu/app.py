"""The web app: the jeweller's pages, and a stand-in for the karigar's phone until WhatsApp is connected."""
import os
import secrets
import sqlite3
from contextlib import asynccontextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Annotated
from urllib.parse import quote, urlencode, urlsplit

import segno
from fastapi import Depends, FastAPI, Form, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from starlette.middleware.sessions import SessionMiddleware

from . import db, ledger, messages, service
from .ledger import Refused, parse_g, parse_pct, parse_rupees

HERE = Path(__file__).parent
PROD = os.environ.get("SONASETU_ENV") == "prod"
SECRET = os.environ.get("SESSION_SECRET")
if PROD and not SECRET:
    raise RuntimeError("Set SESSION_SECRET in production")


@asynccontextmanager
async def lifespan(_app):
    db.init()
    yield


app = FastAPI(title="SonaSetu", lifespan=lifespan)
# Without SESSION_SECRET the key is new on every start, so restarting the server logs everyone out.
# same_site=lax keeps the login cookie off form posts made from other sites.
app.add_middleware(SessionMiddleware, secret_key=SECRET or secrets.token_hex(32), same_site="lax", https_only=PROD)
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")

templates = Jinja2Templates(directory=HERE / "templates")
templates.env.filters.update(
    g=ledger.g, pct=ledger.pct, rupees=ledger.rupees, dmy=messages.dmy,
    when=lambda ts: datetime.fromisoformat(ts).astimezone(service.IST).strftime("%d %b, %H:%M"))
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
)


class NotLoggedIn(Exception):
    pass


def get_conn(request: Request):
    conn = db.connect()
    try:
        if request.method != "GET":
            conn.execute("BEGIN IMMEDIATE")  # one transaction per write request: a refusal undoes all of it
        yield conn
        if conn.in_transaction:
            conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    finally:
        conn.close()


# scope="function": commit before the redirect is sent, so the next page always sees the write.
Conn = Annotated[sqlite3.Connection, Depends(get_conn, scope="function")]


def current(request: Request, conn: Conn) -> sqlite3.Row:
    me = conn.execute("SELECT id, name, upi_vpa FROM jeweller WHERE id = ?", (request.session.get("jid"),)).fetchone()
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


@app.post("/login")
def login(request: Request, conn: Conn, phone: Annotated[str, Form()], password: Annotated[str, Form()]):
    # shortcut: no limit on wrong passwords; add one before real shops log in.
    jid = service.login(conn, phone, password)
    if not jid:
        raise Refused("Wrong phone number or password")
    request.session["jid"] = jid
    return to("/")


@app.post("/logout")
def logout(request: Request):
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
    return to(f"/karigars/{service.add_karigar(conn, me['id'], name, phone, lang, party_type, _cap(cap), upi_vpa)}")


@app.get("/karigars/{rel_id}")
def karigar(request: Request, rel_id: int, conn: Conn, me: Me):
    return page(request, "karigar.html", me, **service.karigar_view(conn, me["id"], rel_id))


@app.post("/karigars/{rel_id}")
def set_cap(rel_id: int, conn: Conn, me: Me, cap: Annotated[str, Form()] = ""):
    service.set_cap(conn, me["id"], rel_id, _cap(cap))
    return to(f"/karigars/{rel_id}")


@app.post("/karigars/{rel_id}/jobs")
def new_job(rel_id: int, conn: Conn, me: Me,
            title: Annotated[str, Form()], work_type: Annotated[str, Form()], target_touch: Annotated[str, Form()],
            wastage: Annotated[str, Form()], basis: Annotated[str, Form()], labour_basis: Annotated[str, Form()],
            labour: Annotated[str, Form()], due_date: Annotated[str, Form()], gross: Annotated[str, Form()],
            touch: Annotated[str, Form()], touch_method: Annotated[str, Form()],
            occasion_date: Annotated[str, Form()] = "", stone: Annotated[str, Form()] = ""):
    """A job starts with its first lot of gold. If the lot is refused, the job is not created either."""
    job_id = service.create_job(
        conn, me["id"], rel_id, title, work_type, parse_pct(target_touch, "Finished touch", lo=1),
        parse_pct(wastage, "Wastage"), basis, labour_basis, parse_rupees(labour, "Labour"),
        _date(due_date, "Due date"), _date(occasion_date, "Occasion date") if occasion_date else None)
    service.add_entry(conn, me["id"], job_id, "issue", *_weighing(gross, stone, touch), touch_method)
    return to(f"/jobs/{job_id}")


def _upi(view: dict, me: sqlite3.Row) -> dict | None:
    """A UPI link and QR for whoever owes the money. It goes bank to bank; this app never holds it."""
    s = view["settlement"]
    if view["status"] != "to_pay":
        return None
    payee_vpa, payee = (view["rel"]["upi_vpa"], view["rel"]["name"]) if s["net_paise"] > 0 else (me["upi_vpa"], me["name"])
    if not payee_vpa:
        return None
    amount = abs(s["net_paise"])
    link = "upi://pay?" + urlencode(
        {"pa": payee_vpa, "pn": payee, "am": f"{amount // 100}.{amount % 100:02d}", "cu": "INR",
         "tn": f"SonaSetu order {view['job']['id']}", "tr": f"SS{s['id']}"}, quote_via=quote)
    return {"link": link, "qr": Markup(segno.make(link, error="m").svg_inline(scale=4))}


@app.get("/jobs/{job_id}")
def job(request: Request, job_id: int, conn: Conn, me: Me):
    view = service.job_view(conn, me["id"], job_id)
    return page(request, "job.html", me, upi=_upi(view, me), **view)


@app.post("/jobs/{job_id}/entries")
def add_entry(job_id: int, conn: Conn, me: Me, kind: Annotated[str, Form()], gross: Annotated[str, Form()],
              touch: Annotated[str, Form()], touch_method: Annotated[str, Form()],
              stone: Annotated[str, Form()] = "", pieces: Annotated[str, Form()] = "", note: Annotated[str, Form()] = ""):
    service.add_entry(conn, me["id"], job_id, kind, *_weighing(gross, stone, touch), touch_method, _count(pieces), note)
    return to(f"/jobs/{job_id}")


@app.post("/entries/{entry_id}/void")
def void_entry(entry_id: int, conn: Conn, me: Me, reason: Annotated[str, Form()]):
    return to(f"/jobs/{service.void_entry(conn, me['id'], entry_id, reason)}")


@app.post("/jobs/{job_id}/settlement")
def propose_settlement(job_id: int, conn: Conn, me: Me, bhav: Annotated[str, Form()] = ""):
    service.propose_settlement(conn, me["id"], job_id, parse_rupees(bhav, "Gold rate", lo=1) if bhav.strip() else None)
    return to(f"/jobs/{job_id}")


@app.post("/settlements/{settlement_id}/void")
def void_settlement(settlement_id: int, conn: Conn, me: Me, reason: Annotated[str, Form()]):
    return to(f"/jobs/{service.void_settlement(conn, me['id'], settlement_id, reason)}")


@app.post("/settlements/{settlement_id}/payment")
def record_payment(settlement_id: int, conn: Conn, me: Me, mode: Annotated[str, Form()], ref: Annotated[str, Form()] = ""):
    return to(f"/jobs/{service.record_payment(conn, me['id'], settlement_id, mode, ref)}")


@app.post("/payments/{payment_id}/void")
def void_payment(payment_id: int, conn: Conn, me: Me, reason: Annotated[str, Form()]):
    return to(f"/jobs/{service.void_payment(conn, me['id'], payment_id, reason)}")


# --- the karigar's phone, simulated --------------------------------------------------------------
# It only ever shows and answers the logged-in jeweller's own rows for that karigar.

@app.get("/sim")
def sim_home(request: Request, conn: Conn, me: Me):
    rels = service.relationships(conn, me["id"])
    return to(f"/sim/{rels[0]['id']}") if rels else page(request, "sim.html", me, rels=[], rel=None)


@app.get("/sim/{rel_id}")
def sim(request: Request, rel_id: int, conn: Conn, me: Me):
    rel = service.relationship(conn, me["id"], rel_id)
    return page(request, "sim.html", me, rels=service.relationships(conn, me["id"]), rel=rel,
                feed=service.feed(conn, rel["karigar_id"], me["id"]), buttons=messages.buttons(rel["lang"]),
                balance=[messages.balance(rel["lang"], **b) for b in service.balances(conn, rel["karigar_id"], me["id"])])


@app.post("/sim/{rel_id}/ack")
def sim_ack(rel_id: int, conn: Conn, me: Me, subject: Annotated[str, Form()], subject_id: Annotated[int, Form()],
            action: Annotated[str, Form()], note: Annotated[str, Form()] = ""):
    rel = service.relationship(conn, me["id"], rel_id)
    service.ack(conn, rel["karigar_id"], subject, subject_id, action, note, jeweller_id=me["id"])
    return to(f"/sim/{rel_id}")
