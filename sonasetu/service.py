"""Everything that can be done to the ledger.

The jeweller's side takes a jeweller_id and checks that the row is his. The karigar's side (ack, feed,
balances) takes a karigar_id; the WhatsApp webhook and the simulator both reach it through channel.py.
Every line, settlement and payment the jeweller writes also queues a message to the karigar, in the same
transaction, so a refused write never sends anything.
"""
import hashlib
import hmac
import json
import re
import secrets
import sqlite3
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import db, gst, ledger, messages
from .ledger import Refused

IST = ZoneInfo("Asia/Kolkata")
JOB_WORK_DAYS = 365  # GST job work (CGST s.143): gold sent out must be back within a year


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def today() -> date:
    return datetime.now(IST).date()


def text(value: str | None, what: str, max_len: int, required: bool = True) -> str | None:
    """Trim free text from a form and keep it short enough for a WhatsApp message."""
    value = (value or "").strip()
    if required and not value:
        raise Refused(f"{what}: required")
    if len(value) > max_len:
        raise Refused(f"{what}: at most {max_len} characters")
    return value or None


def phone_id(text: str) -> str:
    """A phone number the way WhatsApp sends it: digits with the country code, no plus."""
    digits = re.sub(r"\D", "", text or "")
    if len(digits) == 10:
        digits = "91" + digits
    if len(digits) != 12 or not digits.startswith("91"):
        raise Refused("Enter a 10-digit Indian mobile number")
    return digits


DEMO_PREFIX = "91555"  # Indian mobile numbers start with 6-9, so 555... can never reach a real person


def is_demo(phone: str) -> bool:
    """A made-up number for the demo. Only these can be answered on the simulated phone, and none is ever messaged."""
    return phone.startswith(DEMO_PREFIX)


def mobile(text: str) -> str:
    phone = phone_id(text)
    if not (phone[2] in "6789" or is_demo(phone)):
        raise Refused("Enter a 10-digit Indian mobile number (it starts with 6, 7, 8 or 9)")
    return phone


def vpa(text: str | None) -> str | None:
    text = (text or "").strip()
    if not text:
        return None
    if not re.fullmatch(r"[\w.\-]{2,256}@[A-Za-z]{2,64}", text):
        raise Refused("A UPI ID looks like name@bank")
    return text


# --- jewellers -----------------------------------------------------------------------------------

def _hash(password: str, salt: bytes) -> str:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def add_jeweller(conn: sqlite3.Connection, name: str, phone: str, password: str, upi_vpa: str | None = None) -> int:
    if conn.execute("SELECT 1 FROM jeweller WHERE phone = ?", (phone_id(phone),)).fetchone():
        raise Refused("A shop with this phone number already exists")
    salt = secrets.token_bytes(16)
    return conn.execute("INSERT INTO jeweller (name, phone, pass_hash, upi_vpa) VALUES (?, ?, ?, ?)",
                        (text(name, "Shop name", 60), mobile(phone), f"{salt.hex()}:{_hash(password, salt)}",
                         vpa(upi_vpa))).lastrowid


_UNKNOWN = f"{'00' * 16}:{'00' * 64}"  # hashed against for unknown phones, so timing does not reveal which have accounts


def login(conn: sqlite3.Connection, phone: str, password: str) -> int | None:
    try:
        row = conn.execute("SELECT id, pass_hash FROM jeweller WHERE phone = ?", (phone_id(phone),)).fetchone()
    except Refused:
        row = None
    salt, digest = (row["pass_hash"] if row else _UNKNOWN).split(":")
    ok = hmac.compare_digest(_hash(password, bytes.fromhex(salt)), digest)
    return row["id"] if row and ok else None


def set_password(conn, jeweller_id: int, password: str) -> None:
    if len(password) < 10:
        raise Refused("Use a password of at least 10 characters")
    salt = secrets.token_bytes(16)
    conn.execute("UPDATE jeweller SET pass_hash = ?, session_epoch = session_epoch + 1 WHERE id = ?",
                 (f"{salt.hex()}:{_hash(password, salt)}", jeweller_id))


# --- karigars ------------------------------------------------------------------------------------

def add_karigar(conn, jeweller_id: int, name: str, phone: str, lang: str, party_type: str,
                cap_fine_mg: int | None = None, upi_vpa: str | None = None) -> int:
    """Add a karigar to this jeweller's list. The name, language and UPI ID are this jeweller's own record:
    another shop that works with the same phone number neither sees nor changes them."""
    name, phone, upi_vpa = text(name, "Karigar's name", 60), mobile(phone), vpa(upi_vpa)
    known = conn.execute("SELECT id FROM karigar WHERE phone = ?", (phone,)).fetchone()
    karigar_id = known["id"] if known else conn.execute("INSERT INTO karigar (phone) VALUES (?)", (phone,)).lastrowid
    if conn.execute("SELECT 1 FROM relationship WHERE jeweller_id = ? AND karigar_id = ?",
                    (jeweller_id, karigar_id)).fetchone():
        raise Refused("This phone number is already on your karigar list")
    return conn.execute(
        """INSERT INTO relationship (jeweller_id, karigar_id, name, lang, upi_vpa, party_type, cap_fine_mg)
           VALUES (?, ?, ?, ?, ?, ?, ?)""", (jeweller_id, karigar_id, name, lang, upi_vpa, party_type, cap_fine_mg)).lastrowid


def relationship(conn, jeweller_id: int, rel_id: int) -> sqlite3.Row:
    row = conn.execute("""SELECT r.*, k.phone, k.opted_out_at
                          FROM relationship r JOIN karigar k ON k.id = r.karigar_id
                          WHERE r.id = ? AND r.jeweller_id = ?""", (rel_id, jeweller_id)).fetchone()
    if not row:
        raise Refused("Karigar not found")
    return row


def relationships(conn, jeweller_id: int) -> list[dict]:
    rows = conn.execute("""SELECT r.*, k.phone FROM relationship r JOIN karigar k ON k.id = r.karigar_id
                           WHERE r.jeweller_id = ? ORDER BY r.name""", (jeweller_id,)).fetchall()
    return [dict(r, held=exposure(conn, r["id"])) for r in rows]


def update_karigar(conn, jeweller_id: int, rel_id: int, cap_fine_mg: int | None, gstin_value: str | None = None,
                   address: str | None = None, state_code: str | None = None, *, name: str | None = None,
                   lang: str | None = None, upi_vpa: str | None = None) -> None:
    """This jeweller's record of a karigar: name, language, UPI ID, gold limit, and challan details."""
    rel = relationship(conn, jeweller_id, rel_id)
    if state_code and state_code not in gst.STATES:
        raise Refused("Pick a state from the list")
    if lang is not None and lang not in db.LANGS:
        raise Refused("Pick a language from the list")
    conn.execute("""UPDATE relationship SET name = ?, lang = ?, upi_vpa = ?, cap_fine_mg = ?, gstin = ?, address = ?,
                    state_code = ? WHERE id = ?""",
                 (text(name, "Karigar's name", 60) if name is not None else rel["name"], lang or rel["lang"],
                  vpa(upi_vpa) if upi_vpa is not None else rel["upi_vpa"], cap_fine_mg, gst.gstin(gstin_value),
                  text(address, "Address", 300, required=False), state_code or None, rel_id))


def update_profile(conn, jeweller_id: int, upi_vpa: str | None, gstin_value: str | None, address: str | None) -> None:
    conn.execute("UPDATE jeweller SET upi_vpa = ?, gstin = ?, address = ? WHERE id = ?",
                 (vpa(upi_vpa), gst.gstin(gstin_value), text(address, "Address", 300, required=False), jeweller_id))


def exposure(conn, rel_id: int) -> int:
    """Fine gold the karigar holds or owes on this account, in mg. Negative: the jeweller owes him gold.

    Gold given and not yet back on unsettled jobs, plus what settled jobs left owed in gold.
    """
    out = conn.execute("""SELECT COALESCE(SUM(CASE e.kind WHEN 'issue' THEN e.fine_mg ELSE -e.fine_mg END), 0)
                          FROM entry_live e JOIN job_now j ON j.id = e.job_id
                          WHERE j.relationship_id = ? AND NOT EXISTS
                            (SELECT 1 FROM settlement_live s WHERE s.job_id = j.id AND s.ack = 'confirm')""",
                       (rel_id,)).fetchone()[0]
    carried = conn.execute("""SELECT COALESCE(SUM(s.shortfall_mg - s.earned_mg), 0)
                              FROM settlement_live s JOIN job_now j ON j.id = s.job_id
                              WHERE j.relationship_id = ? AND s.ack = 'confirm' AND s.bhav_paise_per_g IS NULL""",
                           (rel_id,)).fetchone()[0]
    handed_over = conn.execute(  # gold handed over since, in the direction that clears what was owed
        """SELECT COALESCE(SUM(CASE WHEN s.shortfall_mg >= s.earned_mg THEN p.amount ELSE -p.amount END), 0)
           FROM payment_live p JOIN settlement_live s ON s.id = p.settlement_id JOIN job_now j ON j.id = s.job_id
           WHERE j.relationship_id = ? AND p.mode = 'gold' AND p.ack = 'confirm'""", (rel_id,)).fetchone()[0]
    return out + carried - handed_over


# --- jobs and their lines ------------------------------------------------------------------------

def create_job(conn, jeweller_id: int, rel_id: int, title: str, work_type: str, target_touch_bp: int,
               wastage_bp: int, basis: str, labour_basis: str, labour_paise: int, due_date: date,
               occasion_date: date | None = None) -> int:
    relationship(conn, jeweller_id, rel_id)
    title = text(title, "Job name", 60)
    return conn.execute(
        """INSERT INTO job (relationship_id, title, work_type, target_touch_bp, wastage_bp, basis, labour_basis,
                            labour_paise, due_date, occasion_date, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (rel_id, title, work_type, target_touch_bp, wastage_bp, basis, labour_basis, labour_paise,
         due_date.isoformat(), occasion_date.isoformat() if occasion_date else None, now())).lastrowid


def _job(conn, jeweller_id: int, job_id: int) -> sqlite3.Row:
    row = conn.execute("""SELECT j.*, r.cap_fine_mg FROM job_now j JOIN relationship r ON r.id = j.relationship_id
                          WHERE j.id = ? AND r.jeweller_id = ?""", (job_id, jeweller_id)).fetchone()
    if not row:
        raise Refused("Job not found")
    return row


def owed(conn, s) -> dict:
    """What an accepted settlement still needs: cash in paise and fine gold in mg, after confirmed payments.

    Gold is owed only when the settlement kept it as gold (no rate). Payments can come in parts.
    """
    paid = dict(conn.execute("""SELECT CASE mode WHEN 'gold' THEN 'gold' ELSE 'cash' END, SUM(amount) FROM payment_live
                                WHERE settlement_id = ? AND ack = 'confirm' GROUP BY 1""", (s["id"],)).fetchall())
    gold_due = abs(s["shortfall_mg"] - s["earned_mg"]) if s["bhav_paise_per_g"] is None else 0
    return dict(cash=abs(s["net_paise"]) - paid.get("cash", 0), gold=gold_due - paid.get("gold", 0),
                cash_paid=paid.get("cash", 0), gold_paid=paid.get("gold", 0),
                karigar_pays=s["net_paise"] < 0, karigar_gives_gold=s["shortfall_mg"] > s["earned_mg"])


def status(conn, job_id: int) -> str:
    s = conn.execute("SELECT * FROM settlement_live WHERE job_id = ?", (job_id,)).fetchone()
    if not s:
        return "open"
    if s["ack"] != "confirm":
        return "settlement_disputed" if s["ack"] else "settlement_sent"
    left = owed(conn, s)
    if left["cash"] <= 0 and left["gold"] <= 0:
        return "done"
    last = conn.execute("SELECT ack FROM payment_live WHERE settlement_id = ? ORDER BY id DESC LIMIT 1",
                        (s["id"],)).fetchone()
    if last and last["ack"] is None:
        return "payment_sent"
    if last and last["ack"] == "dispute":
        return "payment_disputed"
    return "to_pay"


def summary(conn, job: sqlite3.Row) -> ledger.Summary:
    fine = dict(conn.execute("SELECT kind, SUM(fine_mg) FROM entry_live WHERE job_id = ? GROUP BY kind",
                             (job["id"],)).fetchall())
    return ledger.summarize(fine.get("issue", 0), fine.get("receipt", 0), fine.get("scrap", 0),
                            job["wastage_bp"], job["basis"])


def add_entry(conn, jeweller_id: int, job_id: int, kind: str, gross_mg: int, stone_mg: int, touch_bp: int,
              touch_method: str, pieces: int = 0, note: str | None = None, photo: str | None = None) -> int:
    """photo: the saved file of the jeweller's photo of the scale, sent to the karigar with the line."""
    job = _job(conn, jeweller_id, job_id)
    if status(conn, job_id) != "open":
        raise Refused("This job has a settlement. Cancel the settlement before adding lines.")
    fine = ledger.fine_mg(gross_mg, stone_mg, touch_bp)
    cap = job["cap_fine_mg"]
    if kind == "issue" and cap is not None:
        held = exposure(conn, job["relationship_id"])
        if held + fine > cap:
            raise Refused(f"Not given: he holds {ledger.g(held)} g fine gold now, and this lot of {ledger.g(fine)} g "
                          f"would take him above your limit of {ledger.g(cap)} g.")
    entry_id = conn.execute(
        """INSERT INTO entry (job_id, kind, gross_mg, stone_mg, touch_bp, touch_method, fine_mg, pieces, note, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (job_id, kind, gross_mg, stone_mg, touch_bp, touch_method, fine, pieces,
         text(note, "Note", 200, required=False), now())).lastrowid
    if photo:
        conn.execute("INSERT INTO photo (entry_id, file, created_at) VALUES (?, ?, ?)", (entry_id, photo, now()))
    notify(conn, "entry", entry_id)
    return entry_id


# --- cancelling, settling, paying ----------------------------------------------------------------

_TO_JOB = {  # how each confirmable row reaches its job
    "entry": "JOIN job_now j ON j.id = x.job_id",
    "settlement": "JOIN job_now j ON j.id = x.job_id",
    "payment": "JOIN settlement s ON s.id = x.settlement_id JOIN job_now j ON j.id = s.job_id",
}


def _owned(conn, subject: str, subject_id: int, jeweller_id: int | None = None, karigar_id: int | None = None):
    """The row, if it has not been cancelled and belongs to this jeweller and/or karigar."""
    return conn.execute(
        f"""SELECT x.*, j.id AS of_job FROM {subject}_live x {_TO_JOB[subject]}
            JOIN relationship r ON r.id = j.relationship_id
            WHERE x.id = ? AND (? IS NULL OR r.jeweller_id = ?) AND (? IS NULL OR r.karigar_id = ?)""",
        (subject_id, jeweller_id, jeweller_id, karigar_id, karigar_id)).fetchone()


def _void(conn, subject: str, subject_id: int, reason: str) -> None:
    reason = text(reason, "Reason (the karigar sees it)", 200)
    conn.execute("INSERT INTO void (subject, subject_id, reason, at) VALUES (?, ?, ?, ?)", (subject, subject_id, reason, now()))
    notify_void(conn, subject, subject_id)


def void_entry(conn, jeweller_id: int, entry_id: int, reason: str) -> int:
    e = _owned(conn, "entry", entry_id, jeweller_id=jeweller_id)
    if not e:
        raise Refused("Line not found, or already cancelled")
    if status(conn, e["of_job"]) != "open":
        raise Refused("This job has a settlement. Cancel the settlement before changing lines.")
    _void(conn, "entry", entry_id, reason)
    return e["of_job"]


def propose_settlement(conn, jeweller_id: int, job_id: int, bhav_paise_per_g: int | None = None) -> int:
    job = _job(conn, jeweller_id, job_id)
    if status(conn, job_id) != "open":
        raise Refused("This job already has a settlement")
    lines = conn.execute("""SELECT COUNT(*) AS n, COALESCE(SUM(ack IS NOT 'confirm'), 0) AS unconfirmed,
                                   COALESCE(SUM(CASE WHEN kind = 'receipt' THEN gross_mg - stone_mg END), 0) AS net_mg,
                                   COALESCE(SUM(CASE WHEN kind = 'receipt' THEN pieces END), 0) AS pieces
                            FROM entry_live WHERE job_id = ?""", (job_id,)).fetchone()
    if not lines["n"]:
        raise Refused("This job has no lines")
    if lines["unconfirmed"]:
        raise Refused(f"The karigar has not confirmed {lines['unconfirmed']} of the lines yet")
    s = summary(conn, job)
    labour = ledger.labour(job["labour_basis"], job["labour_paise"], lines["net_mg"], lines["pieces"])
    settlement_id = conn.execute(
        """INSERT INTO settlement (job_id, issued_mg, finished_mg, scrap_mg, allowance_mg, earned_mg, shortfall_mg,
                                   labour_paise, bhav_paise_per_g, net_paise, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (job_id, s.issued, s.finished, s.scrap, s.allowance, s.earned, s.shortfall, labour, bhav_paise_per_g,
         ledger.net_paise(s, labour, bhav_paise_per_g), now())).lastrowid
    notify(conn, "settlement", settlement_id)
    return settlement_id


def void_settlement(conn, jeweller_id: int, settlement_id: int, reason: str) -> int:
    s = _owned(conn, "settlement", settlement_id, jeweller_id=jeweller_id)
    if not s:
        raise Refused("Settlement not found, or already cancelled")
    if s["ack"] == "confirm":
        raise Refused("The karigar has accepted this settlement, so it cannot be cancelled")
    _void(conn, "settlement", settlement_id, reason)
    return s["of_job"]


def record_payment(conn, jeweller_id: int, settlement_id: int, mode: str, ref: str | None,
                   amount: int | None = None) -> int:
    """The jeweller records cash (paise) or fine gold (mg, mode 'gold') changing hands against an accepted settlement.
    Leaving out the amount records everything still owed. The karigar confirms it. Returns the job id."""
    s = _owned(conn, "settlement", settlement_id, jeweller_id=jeweller_id)
    if not s or s["ack"] != "confirm":
        raise Refused("The karigar has not accepted this settlement yet")
    if mode not in db.PAY_MODES:
        raise Refused("Pick how it was paid")
    last = conn.execute("SELECT ack FROM payment_live WHERE settlement_id = ? ORDER BY id DESC LIMIT 1",
                        (settlement_id,)).fetchone()
    if last and last["ack"] is None:
        raise Refused("He has not answered the last payment yet")
    if last and last["ack"] == "dispute":
        raise Refused("He says the last payment is wrong. Cancel it first, then record what really happened.")
    left = owed(conn, s)["gold" if mode == "gold" else "cash"]
    if left <= 0:
        raise Refused("No gold is owed on this settlement" if mode == "gold" else "No cash is due on this settlement")
    amount = left if amount is None else amount
    if not 0 < amount <= left:
        raise Refused(f"At most {ledger.g(left) + ' g' if mode == 'gold' else '₹' + ledger.rupees(left)} is still owed")
    ref = text(ref, "UPI reference number (UTR)", 40, required=mode == "upi")
    payment_id = conn.execute("INSERT INTO payment (settlement_id, mode, amount, ref, created_at) VALUES (?, ?, ?, ?, ?)",
                              (settlement_id, mode, amount, ref, now())).lastrowid
    notify(conn, "payment", payment_id)
    return s["of_job"]


def void_payment(conn, jeweller_id: int, payment_id: int, reason: str) -> int:
    p = _owned(conn, "payment", payment_id, jeweller_id=jeweller_id)
    if not p:
        raise Refused("Payment not found, or already cancelled")
    if p["ack"] == "confirm":
        raise Refused("The karigar has confirmed this payment, so it cannot be cancelled")
    _void(conn, "payment", payment_id, reason)
    return p["of_job"]


# --- the karigar's side --------------------------------------------------------------------------

def ack(conn, karigar_id: int, subject: str, subject_id: int, action: str, note: str | None = None,
        jeweller_id: int | None = None, via: str = "whatsapp") -> None:
    """The karigar's one answer to a line, a settlement or a payment.

    jeweller_id narrows it to one jeweller's rows: the simulator passes it, WhatsApp does not.
    via="sim" is only allowed for demo numbers, so no shop can answer for a real karigar.
    """
    row = _owned(conn, subject, subject_id, jeweller_id, karigar_id) if subject in _TO_JOB else None
    if not row:
        raise Refused("There is nothing to answer here. It may have been cancelled.")
    if row["ack"] == action:
        return  # a second tap, or WhatsApp delivering the same message twice
    if row["ack"]:
        raise Refused("This has already been answered. Ask the jeweller to cancel it and write it again.")
    if via == "sim" and not is_demo(conn.execute("SELECT phone FROM karigar WHERE id = ?", (karigar_id,)).fetchone()[0]):
        raise Refused("Only demo karigars can be answered on the simulated phone. A real karigar answers on WhatsApp.")
    conn.execute("INSERT INTO ack (subject, subject_id, action, note, via, at) VALUES (?, ?, ?, ?, ?, ?)",
                 (subject, subject_id, action, text(note, "Note", 200, required=False), via, now()))


_WHO = ", jw.name AS jeweller, r.lang, r.name AS karigar_name, k.phone AS karigar_phone, r.karigar_id, r.jeweller_id"
_FEED = {
    "entry": f"""SELECT x.*, j.title, j.wastage_bp, j.basis, j.labour_basis, j.labour_paise, j.due_date,
                        EXISTS (SELECT 1 FROM photo p WHERE p.entry_id = x.id) AS photo {_WHO}
                 FROM entry_all x """,
    "settlement": f"SELECT x.*, j.title {_WHO} FROM settlement_all x ",
    "payment": f"SELECT x.*, s.net_paise, s.shortfall_mg, s.earned_mg, s.job_id {_WHO} FROM payment_all x ",
}


def _feed_rows(conn, subject: str, where: str, params: tuple) -> list[sqlite3.Row]:
    return conn.execute(f"""{_FEED[subject]} {_TO_JOB[subject]} JOIN relationship r ON r.id = j.relationship_id
                            JOIN jeweller jw ON jw.id = r.jeweller_id JOIN karigar k ON k.id = r.karigar_id
                            WHERE {where} ORDER BY x.id""", params).fetchall()


def feed_row(conn, subject: str, subject_id: int) -> sqlite3.Row:
    """One line, settlement or payment with everything its message to the karigar needs, cancelled or not."""
    return _feed_rows(conn, subject, "x.id = ?", (subject_id,))[0]


def feed(conn, karigar_id: int, jeweller_id: int | None = None) -> list[dict]:
    """The karigar's conversation, oldest first: what each jeweller wrote and what he answered."""
    items = []
    for subject in _FEED:
        for row in _feed_rows(conn, subject, "r.karigar_id = ? AND (? IS NULL OR r.jeweller_id = ?)",
                              (karigar_id, jeweller_id, jeweller_id)):
            lang = row["lang"]  # each jeweller writes to him in the language that jeweller chose
            items.append(dict(at=row["created_at"], who="jeweller", subject=subject, id=row["id"], lang=lang,
                              text=getattr(messages, subject)(lang, row), photo=subject == "entry" and bool(row["photo"]),
                              open=not row["void_at"] and not row["ack"],
                              voided=messages.voided(lang, row["void_reason"]) if row["void_at"] else None))
            if row["ack"]:
                items.append(dict(at=row["ack_at"], who="karigar", text=messages.reply(lang, row["ack"], row["ack_note"])))
    return sorted(items, key=lambda m: m["at"])


def balances(conn, karigar_id: int, jeweller_id: int | None = None) -> list[dict]:
    """Per jeweller: fine gold the karigar holds, and money due to him (negative: he owes)."""
    rows = conn.execute("""SELECT r.id, jw.name AS jeweller FROM relationship r JOIN jeweller jw ON jw.id = r.jeweller_id
                           WHERE r.karigar_id = ? AND (? IS NULL OR r.jeweller_id = ?) ORDER BY r.id""",
                        (karigar_id, jeweller_id, jeweller_id)).fetchall()
    settled = """SELECT COALESCE(SUM(s.net_paise), 0) FROM settlement_live s JOIN job_now j ON j.id = s.job_id
                 WHERE j.relationship_id = ? AND s.ack = 'confirm'"""
    paid = """SELECT COALESCE(SUM(CASE WHEN s.net_paise >= 0 THEN p.amount ELSE -p.amount END), 0)
              FROM payment_live p JOIN settlement_live s ON s.id = p.settlement_id JOIN job_now j ON j.id = s.job_id
              WHERE j.relationship_id = ? AND s.ack = 'confirm' AND p.mode != 'gold' AND p.ack = 'confirm'"""
    return [dict(jeweller=r["jeweller"], gold_mg=exposure(conn, r["id"]),
                 due_paise=conn.execute(settled, (r["id"],)).fetchone()[0] - conn.execute(paid, (r["id"],)).fetchone()[0])
            for r in rows]


# --- messages to the karigar -------------------------------------------------------------------

def queue(conn, *, phone: str, kind: str, body: str | None, channel: str = "whatsapp", direction: str = "out",
          karigar_id: int | None = None, jeweller_id: int | None = None, buttons: list | None = None,
          subject: str | None = None, subject_id: int | None = None, media: str | None = None,
          wamid: str | None = None, dedupe_key: str | None = None, lang: str | None = None) -> int | None:
    """Write a message row. Returns None if one with the same dedupe_key exists (a reminder already sent today).
    lang: the language body is written in, so the voice note reads it in that language."""
    if dedupe_key and conn.execute("SELECT 1 FROM message WHERE dedupe_key = ?", (dedupe_key,)).fetchone():
        return None
    status = "received" if direction == "in" else "pending" if channel == "whatsapp" else "shown"
    return conn.execute(
        """INSERT INTO message (phone, karigar_id, jeweller_id, channel, direction, kind, body, buttons, subject,
                                subject_id, media, wamid, dedupe_key, status, created_at, lang)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (phone, karigar_id, jeweller_id, channel, direction, kind, body, json.dumps(buttons) if buttons else None,
         subject, subject_id, media, wamid, dedupe_key, status, now(), lang)).lastrowid


def ack_buttons(lang: str, subject: str, subject_id: int) -> list[list[str]]:
    b = messages.buttons(lang)
    return [[f"ack:{subject}:{subject_id}:{action}", b[action]] for action in ("confirm", "dispute")]


def notify(conn, subject: str, subject_id: int, prefix: str = "", dedupe_key: str | None = None) -> int | None:
    """Send the karigar a line, settlement or payment, with buttons to answer it."""
    row = feed_row(conn, subject, subject_id)
    return queue(conn, phone=row["karigar_phone"], karigar_id=row["karigar_id"], jeweller_id=row["jeweller_id"],
                 kind="ledger" if not prefix else "reminder", body=prefix + getattr(messages, subject)(row["lang"], row),
                 buttons=ack_buttons(row["lang"], subject, subject_id), subject=subject, subject_id=subject_id,
                 dedupe_key=dedupe_key, lang=row["lang"])


def notify_void(conn, subject: str, subject_id: int) -> None:
    """Tell the karigar the jeweller cancelled something, and why."""
    row = feed_row(conn, subject, subject_id)
    original = getattr(messages, subject)(row["lang"], row).rsplit("\n", 1)[0]  # without "Is this correct?"
    queue(conn, phone=row["karigar_phone"], karigar_id=row["karigar_id"], jeweller_id=row["jeweller_id"],
          kind="ledger", body=messages.voided(row["lang"], row["void_reason"]) + "\n" + original,
          subject=subject, subject_id=subject_id, lang=row["lang"])


def lang_for(conn, karigar_id: int, jeweller_id: int | None = None) -> str:
    """The language to write to a karigar in: this jeweller's choice, or the most recent jeweller's."""
    row = conn.execute("""SELECT lang FROM relationship WHERE karigar_id = ? AND (? IS NULL OR jeweller_id = ?)
                          ORDER BY id DESC LIMIT 1""", (karigar_id, jeweller_id, jeweller_id)).fetchone()
    return row["lang"] if row else "en"


def change_due_date(conn, jeweller_id: int, job_id: int, due_date: date, reason: str) -> None:
    """A new due date agreed with the karigar. Recorded, not edited, and the karigar is told."""
    job = _job(conn, jeweller_id, job_id)
    if status(conn, job_id) != "open":
        raise Refused("This job has a settlement, so its due date no longer matters")
    if due_date.isoformat() == job["due_date"]:
        raise Refused("That is already the due date")
    reason = text(reason, "Reason (the karigar sees it)", 200)
    conn.execute("INSERT INTO due_change (job_id, due_date, reason, created_at) VALUES (?, ?, ?, ?)",
                 (job_id, due_date.isoformat(), reason, now()))
    rel = conn.execute("""SELECT r.*, k.phone, jw.name AS jeweller FROM relationship r JOIN karigar k ON k.id = r.karigar_id
                          JOIN jeweller jw ON jw.id = r.jeweller_id WHERE r.id = ?""", (job["relationship_id"],)).fetchone()
    queue(conn, phone=rel["phone"], karigar_id=rel["karigar_id"], jeweller_id=jeweller_id, kind="ledger",
          body=messages.due_changed(rel["lang"], dict(job, jeweller=rel["jeweller"]), due_date.isoformat(), reason),
          lang=rel["lang"])


def last_heard(conn, karigar_id: int) -> datetime | None:
    """When the karigar last answered anything or sent any message."""
    acks = " UNION ALL ".join(
        f"""SELECT a.at FROM ack a JOIN {subject} x ON a.subject = '{subject}' AND a.subject_id = x.id {join}
            JOIN relationship r ON r.id = j.relationship_id WHERE r.karigar_id = :k""" for subject, join in _TO_JOB.items())
    at = conn.execute(f"""SELECT MAX(at) FROM ({acks} UNION ALL
                          SELECT created_at FROM message WHERE karigar_id = :k AND direction = 'in')""",
                      {"k": karigar_id}).fetchone()[0]
    return datetime.fromisoformat(at) if at else None


def silent_since(conn, karigar_id: int, day: str) -> bool:
    """True if nothing has been heard from the karigar on or after this date (India time)."""
    heard = last_heard(conn, karigar_id)
    return heard is None or heard.astimezone(IST).date() < date.fromisoformat(day)


def karigar_job(conn, karigar_id: int, job_id: int, jeweller_id: int | None = None) -> dict | None:
    """One of the karigar's own orders, for answering 'where is order 12?'."""
    j = conn.execute("""SELECT j.*, jw.name AS jeweller FROM job_now j JOIN relationship r ON r.id = j.relationship_id
                        JOIN jeweller jw ON jw.id = r.jeweller_id
                        WHERE j.id = ? AND r.karigar_id = ? AND (? IS NULL OR r.jeweller_id = ?)""",
                     (job_id, karigar_id, jeweller_id, jeweller_id)).fetchone()
    if not j:
        return None
    return dict(job_id=j["id"], title=j["title"], jeweller=j["jeweller"], due_date=j["due_date"],
                status=status(conn, j["id"]), out_mg=summary(conn, j).out)


def sim_messages(conn, karigar_id: int, jeweller_id: int) -> list[dict]:
    """What the karigar's phone shows besides ledger rows: questions, answers, reminders and dispute reasons."""
    return [dict(at=m["created_at"], who="karigar" if m["direction"] == "in" else "bot", text=m["body"] or "",
                 subject="message", id=m["id"], lang=m["lang"], audio=m["id"] if m["media"] and not m["media"].startswith("wa:") else None)
            for m in conn.execute("""SELECT * FROM message WHERE karigar_id = ? AND jeweller_id = ?
                                     AND kind NOT IN ('ledger', 'escalation', 'button') ORDER BY id""",
                                  (karigar_id, jeweller_id))]


# --- what the jeweller's pages show --------------------------------------------------------------

def dashboard(conn, jeweller_id: int, on: date, include_done: bool = False) -> list[dict]:
    """The shop's orders that have gold on them, with what the screens flag: late, gone quiet, near the year limit."""
    jobs = []
    # shortcut: one status() query per job; fold into the SQL if a shop ever has hundreds of open jobs.
    for j in conn.execute(
            """SELECT j.*, r.name AS karigar, r.karigar_id,
                      SUM(CASE e.kind WHEN 'issue' THEN e.fine_mg ELSE -e.fine_mg END) AS out_mg,
                      SUM(e.ack IS NULL) AS unanswered, COALESCE(SUM(e.ack = 'dispute'), 0) AS disputed,
                      MIN(CASE WHEN e.kind = 'issue' THEN e.created_at END) AS first_issue
               FROM job_now j JOIN relationship r ON r.id = j.relationship_id JOIN karigar k ON k.id = r.karigar_id
               JOIN entry_live e ON e.job_id = j.id
               WHERE r.jeweller_id = ? GROUP BY j.id ORDER BY j.due_date, j.id""", (jeweller_id,)).fetchall():
        st = status(conn, j["id"])
        if st == "done" and not include_done:
            continue
        days_to_due = (date.fromisoformat(j["due_date"]) - on).days
        days_out = (on - datetime.fromisoformat(j["first_issue"]).astimezone(IST).date()).days if j["first_issue"] else 0
        facts = dict(
            j, status=st, days_to_due=days_to_due, days_out=days_out,
            overdue=st == "open" and days_to_due < 0,
            near_job_work_limit=st == "open" and j["out_mg"] > 0 and days_out >= JOB_WORK_DAYS - 30,
            due_after_occasion=bool(j["occasion_date"]) and j["due_date"] > j["occasion_date"])
        facts["silent"] = facts["overdue"] and silent_since(conn, j["karigar_id"], j["due_date"])
        facts["attention"] = (facts["overdue"] or facts["near_job_work_limit"] or facts["due_after_occasion"]
                              or j["disputed"] > 0 or st.endswith("_disputed"))
        jobs.append(facts)
    return jobs


def _talk(conn, job_id: int) -> tuple[dict, dict]:
    """Per 'subject:id' on this job: the WhatsApp delivery of its message, and what the karigar said about it."""
    delivery, reasons = {}, {}
    for m in conn.execute(
            """SELECT * FROM message WHERE (subject = 'entry' AND subject_id IN (SELECT id FROM entry WHERE job_id = :j))
                  OR (subject = 'settlement' AND subject_id IN (SELECT id FROM settlement WHERE job_id = :j))
                  OR (subject = 'payment' AND subject_id IN
                      (SELECT p.id FROM payment p JOIN settlement s ON s.id = p.settlement_id WHERE s.job_id = :j))
               ORDER BY id""", {"j": job_id}):
        key = f"{m['subject']}:{m['subject_id']}"
        if m["kind"] == "ledger" and m["channel"] == "whatsapp":
            delivery[key] = m  # the latest one wins: a cancellation notice replaces the original
        elif m["kind"] == "reason":
            reasons.setdefault(key, []).append(m)
    return delivery, reasons


def job_view(conn, jeweller_id: int, job_id: int) -> dict:
    job = _job(conn, jeweller_id, job_id)
    settlement = conn.execute("SELECT * FROM settlement_live WHERE job_id = ?", (job_id,)).fetchone()
    delivery, reasons = _talk(conn, job_id)
    return dict(
        delivery=delivery, reasons=reasons,
        job=job, rel=relationship(conn, jeweller_id, job["relationship_id"]), status=status(conn, job_id),
        entries=conn.execute("""SELECT e.*, EXISTS (SELECT 1 FROM photo p WHERE p.entry_id = e.id) AS photo
                                FROM entry_all e WHERE job_id = ? ORDER BY id""", (job_id,)).fetchall(),
        rec=summary(conn, job), settlement=settlement,
        payments=conn.execute("SELECT * FROM payment_all WHERE settlement_id = ? ORDER BY id",
                              (settlement["id"],)).fetchall() if settlement else [],
        left=owed(conn, settlement) if settlement and settlement["ack"] == "confirm" else None)


# --- job-work records -----------------------------------------------------------------------------

def challan(conn, jeweller_id: int, entry_id: int) -> dict:
    """Everything a delivery challan for one lot of gold given needs."""
    e = conn.execute("""SELECT e.*, j.title, j.work_type, j.due_date, j.relationship_id FROM entry_all e
                        JOIN job_now j ON j.id = e.job_id JOIN relationship r ON r.id = j.relationship_id
                        WHERE e.id = ? AND r.jeweller_id = ? AND e.kind = 'issue'""", (entry_id, jeweller_id)).fetchone()
    if not e:
        raise Refused("Challans are for gold given. Line not found.")
    rel = relationship(conn, jeweller_id, e["relationship_id"])
    me = conn.execute("SELECT * FROM jeweller WHERE id = ?", (jeweller_id,)).fetchone()
    mine, theirs = gst.state_of(me["gstin"], None), gst.state_of(rel["gstin"], rel["state_code"])
    return dict(entry=e, rel=rel, shop=me, hsn=gst.hsn(e["work_type"]), number=challan_numbers(conn, jeweller_id)[entry_id],
                inter_state=bool(mine and theirs and mine != theirs), state=gst.STATES.get(theirs or "", ""),
                return_by=(datetime.fromisoformat(e["created_at"]).astimezone(IST).date()
                           + timedelta(days=JOB_WORK_DAYS)).isoformat())


def challan_numbers(conn, jeweller_id: int) -> dict[int, str]:
    """Each lot of gold given gets the next number in this shop's series for the financial year (April to March),
    SS/2026-27/0001 onwards. Cancelled lots keep their number, so no number is ever used twice."""
    numbers, counts = {}, {}
    for e in conn.execute("""SELECT e.id, e.created_at FROM entry e JOIN job j ON j.id = e.job_id
                             JOIN relationship r ON r.id = j.relationship_id
                             WHERE r.jeweller_id = ? AND e.kind = 'issue' ORDER BY e.id""", (jeweller_id,)):
        day = datetime.fromisoformat(e["created_at"]).astimezone(IST).date()
        start = day.year if day.month >= 4 else day.year - 1
        fy = f"{start}-{(start + 1) % 100:02d}"
        counts[fy] = counts.get(fy, 0) + 1
        numbers[e["id"]] = f"SS/{fy}/{counts[fy]:04d}"
    return numbers


def job_work_rows(conn, jeweller_id: int, start: date, end: date) -> list[dict]:
    """Gold sent and received back between two dates (India time), not counting cancelled lines."""
    numbers = challan_numbers(conn, jeweller_id)
    rows = conn.execute(
        """SELECT e.*, j.title, j.work_type, r.name AS karigar, r.gstin AS k_gstin, r.state_code
           FROM entry_live e JOIN job_now j ON j.id = e.job_id JOIN relationship r ON r.id = j.relationship_id
           WHERE r.jeweller_id = ? ORDER BY e.id""", (jeweller_id,)).fetchall()
    issued: dict[int, list[str]] = {}
    for r in rows:
        if r["kind"] == "issue":
            issued.setdefault(r["job_id"], []).append(numbers[r["id"]])
    picked = []
    for r in rows:
        day = datetime.fromisoformat(r["created_at"]).astimezone(IST).date()
        if start <= day <= end:
            picked.append(dict(r, date=day.strftime("%d-%m-%Y"), challan=numbers.get(r["id"], ""),
                               issue_challans="; ".join(issued.get(r["job_id"], []))))
    return picked
