"""Everything that can be done to the ledger.

The jeweller's side takes a jeweller_id and checks that the row is his. The karigar's side (ack, feed,
balances) takes a karigar_id; the simulator calls it now and the WhatsApp webhook will call it later.
"""
import hashlib
import hmac
import re
import secrets
import sqlite3
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from . import ledger, messages
from .ledger import Refused

IST = ZoneInfo("Asia/Kolkata")
JOB_WORK_DAYS = 365  # GST job work (CGST s.143): gold sent out must be back within a year


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def today() -> date:
    return datetime.now(IST).date()


def phone_id(text: str) -> str:
    """A phone number the way WhatsApp sends it: digits with the country code, no plus."""
    digits = re.sub(r"\D", "", text or "")
    if len(digits) == 10:
        digits = "91" + digits
    if len(digits) != 12 or not digits.startswith("91"):
        raise Refused("Enter a 10-digit Indian mobile number")
    return digits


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
    salt = secrets.token_bytes(16)
    return conn.execute("INSERT INTO jeweller (name, phone, pass_hash, upi_vpa) VALUES (?, ?, ?, ?)",
                        (name, phone_id(phone), f"{salt.hex()}:{_hash(password, salt)}", vpa(upi_vpa))).lastrowid


def login(conn: sqlite3.Connection, phone: str, password: str) -> int | None:
    try:
        row = conn.execute("SELECT id, pass_hash FROM jeweller WHERE phone = ?", (phone_id(phone),)).fetchone()
    except Refused:
        return None
    if not row:
        return None
    salt, digest = row["pass_hash"].split(":")
    return row["id"] if hmac.compare_digest(_hash(password, bytes.fromhex(salt)), digest) else None


# --- karigars ------------------------------------------------------------------------------------

def add_karigar(conn, jeweller_id: int, name: str, phone: str, lang: str, party_type: str,
                cap_fine_mg: int | None = None, upi_vpa: str | None = None) -> int:
    name = name.strip()
    if not name:
        raise Refused("Enter the karigar's name")
    phone = phone_id(phone)
    known = conn.execute("SELECT id FROM karigar WHERE phone = ?", (phone,)).fetchone()
    karigar_id = known["id"] if known else conn.execute(
        "INSERT INTO karigar (name, phone, lang, upi_vpa) VALUES (?, ?, ?, ?)", (name, phone, lang, vpa(upi_vpa))).lastrowid
    if conn.execute("SELECT 1 FROM relationship WHERE jeweller_id = ? AND karigar_id = ?",
                    (jeweller_id, karigar_id)).fetchone():
        raise Refused("This phone number is already on your karigar list")
    return conn.execute("INSERT INTO relationship (jeweller_id, karigar_id, party_type, cap_fine_mg) VALUES (?, ?, ?, ?)",
                        (jeweller_id, karigar_id, party_type, cap_fine_mg)).lastrowid


def relationship(conn, jeweller_id: int, rel_id: int) -> sqlite3.Row:
    row = conn.execute("""SELECT r.*, k.name, k.phone, k.lang, k.upi_vpa
                          FROM relationship r JOIN karigar k ON k.id = r.karigar_id
                          WHERE r.id = ? AND r.jeweller_id = ?""", (rel_id, jeweller_id)).fetchone()
    if not row:
        raise Refused("Karigar not found")
    return row


def relationships(conn, jeweller_id: int) -> list[dict]:
    rows = conn.execute("""SELECT r.*, k.name, k.phone, k.lang FROM relationship r JOIN karigar k ON k.id = r.karigar_id
                           WHERE r.jeweller_id = ? ORDER BY k.name""", (jeweller_id,)).fetchall()
    return [dict(r, held=exposure(conn, r["id"])) for r in rows]


def set_cap(conn, jeweller_id: int, rel_id: int, cap_fine_mg: int | None) -> None:
    relationship(conn, jeweller_id, rel_id)
    conn.execute("UPDATE relationship SET cap_fine_mg = ? WHERE id = ?", (cap_fine_mg, rel_id))


def exposure(conn, rel_id: int) -> int:
    """Fine gold the karigar holds or owes on this account, in mg. Negative: the jeweller owes him gold.

    Gold given and not yet back on unsettled jobs, plus what settled jobs left owed in gold.
    """
    out = conn.execute("""SELECT COALESCE(SUM(CASE e.kind WHEN 'issue' THEN e.fine_mg ELSE -e.fine_mg END), 0)
                          FROM entry_live e JOIN job j ON j.id = e.job_id
                          WHERE j.relationship_id = ? AND NOT EXISTS
                            (SELECT 1 FROM settlement_live s WHERE s.job_id = j.id AND s.ack = 'confirm')""",
                       (rel_id,)).fetchone()[0]
    carried = conn.execute("""SELECT COALESCE(SUM(s.shortfall_mg - s.earned_mg), 0)
                              FROM settlement_live s JOIN job j ON j.id = s.job_id
                              WHERE j.relationship_id = ? AND s.ack = 'confirm' AND s.bhav_paise_per_g IS NULL""",
                           (rel_id,)).fetchone()[0]
    return out + carried


# --- jobs and their lines ------------------------------------------------------------------------

def create_job(conn, jeweller_id: int, rel_id: int, title: str, work_type: str, target_touch_bp: int,
               wastage_bp: int, basis: str, labour_basis: str, labour_paise: int, due_date: date,
               occasion_date: date | None = None) -> int:
    relationship(conn, jeweller_id, rel_id)
    title = title.strip()
    if not title:
        raise Refused("Give the job a name, such as 'Bridal necklace set'")
    return conn.execute(
        """INSERT INTO job (relationship_id, title, work_type, target_touch_bp, wastage_bp, basis, labour_basis,
                            labour_paise, due_date, occasion_date, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (rel_id, title, work_type, target_touch_bp, wastage_bp, basis, labour_basis, labour_paise,
         due_date.isoformat(), occasion_date.isoformat() if occasion_date else None, now())).lastrowid


def _job(conn, jeweller_id: int, job_id: int) -> sqlite3.Row:
    row = conn.execute("""SELECT j.*, r.cap_fine_mg FROM job j JOIN relationship r ON r.id = j.relationship_id
                          WHERE j.id = ? AND r.jeweller_id = ?""", (job_id, jeweller_id)).fetchone()
    if not row:
        raise Refused("Job not found")
    return row


def status(conn, job_id: int) -> str:
    s = conn.execute("SELECT id, ack, net_paise FROM settlement_live WHERE job_id = ?", (job_id,)).fetchone()
    if not s:
        return "open"
    if s["ack"] != "confirm":
        return "settlement_disputed" if s["ack"] else "settlement_sent"
    if s["net_paise"] == 0:
        return "done"
    p = conn.execute("SELECT ack FROM payment_live WHERE settlement_id = ?", (s["id"],)).fetchone()
    if not p:
        return "to_pay"
    return {None: "payment_sent", "dispute": "payment_disputed", "confirm": "done"}[p["ack"]]


def summary(conn, job: sqlite3.Row) -> ledger.Summary:
    fine = dict(conn.execute("SELECT kind, SUM(fine_mg) FROM entry_live WHERE job_id = ? GROUP BY kind",
                             (job["id"],)).fetchall())
    return ledger.summarize(fine.get("issue", 0), fine.get("receipt", 0), fine.get("scrap", 0),
                            job["wastage_bp"], job["basis"])


def add_entry(conn, jeweller_id: int, job_id: int, kind: str, gross_mg: int, stone_mg: int, touch_bp: int,
              touch_method: str, pieces: int = 0, note: str | None = None) -> int:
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
    return conn.execute(
        """INSERT INTO entry (job_id, kind, gross_mg, stone_mg, touch_bp, touch_method, fine_mg, pieces, note, created_at)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (job_id, kind, gross_mg, stone_mg, touch_bp, touch_method, fine, pieces, (note or "").strip() or None, now())).lastrowid


# --- cancelling, settling, paying ----------------------------------------------------------------

_TO_JOB = {  # how each confirmable row reaches its job
    "entry": "JOIN job j ON j.id = x.job_id",
    "settlement": "JOIN job j ON j.id = x.job_id",
    "payment": "JOIN settlement s ON s.id = x.settlement_id JOIN job j ON j.id = s.job_id",
}


def _owned(conn, subject: str, subject_id: int, jeweller_id: int | None = None, karigar_id: int | None = None):
    """The row, if it has not been cancelled and belongs to this jeweller and/or karigar."""
    return conn.execute(
        f"""SELECT x.*, j.id AS of_job FROM {subject}_live x {_TO_JOB[subject]}
            JOIN relationship r ON r.id = j.relationship_id
            WHERE x.id = ? AND (? IS NULL OR r.jeweller_id = ?) AND (? IS NULL OR r.karigar_id = ?)""",
        (subject_id, jeweller_id, jeweller_id, karigar_id, karigar_id)).fetchone()


def _void(conn, subject: str, subject_id: int, reason: str) -> None:
    reason = (reason or "").strip()
    if not reason:
        raise Refused("Give a reason. The karigar will see it.")
    conn.execute("INSERT INTO void (subject, subject_id, reason, at) VALUES (?, ?, ?, ?)", (subject, subject_id, reason, now()))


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
    return conn.execute(
        """INSERT INTO settlement (job_id, issued_mg, finished_mg, scrap_mg, allowance_mg, earned_mg, shortfall_mg,
                                   labour_paise, bhav_paise_per_g, net_paise, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        (job_id, s.issued, s.finished, s.scrap, s.allowance, s.earned, s.shortfall, labour, bhav_paise_per_g,
         ledger.net_paise(s, labour, bhav_paise_per_g), now())).lastrowid


def void_settlement(conn, jeweller_id: int, settlement_id: int, reason: str) -> int:
    s = _owned(conn, "settlement", settlement_id, jeweller_id=jeweller_id)
    if not s:
        raise Refused("Settlement not found, or already cancelled")
    if s["ack"] == "confirm":
        raise Refused("The karigar has accepted this settlement, so it cannot be cancelled")
    _void(conn, "settlement", settlement_id, reason)
    return s["of_job"]


def record_payment(conn, jeweller_id: int, settlement_id: int, mode: str, ref: str | None) -> int:
    """The jeweller records that the settlement's money moved. Returns the job id."""
    s = _owned(conn, "settlement", settlement_id, jeweller_id=jeweller_id)
    if not s or s["ack"] != "confirm":
        raise Refused("The karigar has not accepted this settlement yet")
    if s["net_paise"] == 0:
        raise Refused("No cash is due on this settlement")
    if conn.execute("SELECT 1 FROM payment_live WHERE settlement_id = ?", (settlement_id,)).fetchone():
        raise Refused("A payment is already recorded for this settlement")
    ref = (ref or "").strip() or None
    if mode == "upi" and not ref:
        raise Refused("Enter the UPI reference number (UTR) shown in the payment app")
    conn.execute("INSERT INTO payment (settlement_id, mode, ref, created_at) VALUES (?, ?, ?, ?)",
                 (settlement_id, mode, ref, now()))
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
        jeweller_id: int | None = None) -> None:
    """The karigar's one answer to a line, a settlement or a payment.

    jeweller_id narrows it to one jeweller's rows: the simulator passes it, WhatsApp will not.
    """
    row = _owned(conn, subject, subject_id, jeweller_id, karigar_id) if subject in _TO_JOB else None
    if not row:
        raise Refused("There is nothing to answer here. It may have been cancelled.")
    if row["ack"] == action:
        return  # a second tap, or WhatsApp delivering the same message twice
    if row["ack"]:
        raise Refused("This has already been answered. Ask the jeweller to cancel it and write it again.")
    conn.execute("INSERT INTO ack (subject, subject_id, action, note, at) VALUES (?, ?, ?, ?, ?)",
                 (subject, subject_id, action, (note or "").strip() or None, now()))


_FEED = {
    "entry": """SELECT x.*, j.title, j.wastage_bp, j.basis, j.labour_basis, j.labour_paise, j.due_date, jw.name AS jeweller
                FROM entry_all x """,
    "settlement": "SELECT x.*, j.title, jw.name AS jeweller FROM settlement_all x ",
    "payment": "SELECT x.*, s.net_paise, s.job_id, jw.name AS jeweller FROM payment_all x ",
}


def feed(conn, karigar_id: int, jeweller_id: int | None = None) -> list[dict]:
    """The karigar's conversation, oldest first: what each jeweller wrote and what he answered."""
    lang = conn.execute("SELECT lang FROM karigar WHERE id = ?", (karigar_id,)).fetchone()["lang"]
    items = []
    for subject, select in _FEED.items():
        for row in conn.execute(
                f"""{select} {_TO_JOB[subject]} JOIN relationship r ON r.id = j.relationship_id
                    JOIN jeweller jw ON jw.id = r.jeweller_id
                    WHERE r.karigar_id = ? AND (? IS NULL OR r.jeweller_id = ?) ORDER BY x.id""",
                (karigar_id, jeweller_id, jeweller_id)):
            items.append(dict(at=row["created_at"], who="jeweller", subject=subject, id=row["id"],
                              text=getattr(messages, subject)(lang, row),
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
    due = """SELECT COALESCE(SUM(s.net_paise), 0) FROM settlement_live s JOIN job j ON j.id = s.job_id
             WHERE j.relationship_id = ? AND s.ack = 'confirm' AND NOT EXISTS
               (SELECT 1 FROM payment_live p WHERE p.settlement_id = s.id AND p.ack = 'confirm')"""
    return [dict(jeweller=r["jeweller"], gold_mg=exposure(conn, r["id"]),
                 due_paise=conn.execute(due, (r["id"],)).fetchone()[0]) for r in rows]


# --- what the jeweller's pages show --------------------------------------------------------------

def dashboard(conn, jeweller_id: int, on: date) -> dict:
    jobs = []
    # shortcut: one status() query per job; fold into the SQL if a shop ever has hundreds of open jobs.
    for j in conn.execute(
            """SELECT j.*, k.name AS karigar,
                      SUM(CASE e.kind WHEN 'issue' THEN e.fine_mg ELSE -e.fine_mg END) AS out_mg,
                      SUM(e.ack IS NULL) AS unanswered, COALESCE(SUM(e.ack = 'dispute'), 0) AS disputed,
                      MIN(CASE WHEN e.kind = 'issue' THEN e.created_at END) AS first_issue
               FROM job j JOIN relationship r ON r.id = j.relationship_id JOIN karigar k ON k.id = r.karigar_id
               JOIN entry_live e ON e.job_id = j.id
               WHERE r.jeweller_id = ? GROUP BY j.id ORDER BY j.due_date, j.id""", (jeweller_id,)).fetchall():
        st = status(conn, j["id"])
        if st == "done":
            continue
        days_to_due = (date.fromisoformat(j["due_date"]) - on).days
        days_out = (on - datetime.fromisoformat(j["first_issue"]).astimezone(IST).date()).days if j["first_issue"] else 0
        facts = dict(
            j, status=st, days_to_due=days_to_due, days_out=days_out,
            overdue=st == "open" and days_to_due < 0,
            near_job_work_limit=st == "open" and j["out_mg"] > 0 and days_out >= JOB_WORK_DAYS - 30,
            due_after_occasion=bool(j["occasion_date"]) and j["due_date"] > j["occasion_date"])
        facts["attention"] = (facts["overdue"] or facts["near_job_work_limit"] or facts["due_after_occasion"]
                              or j["disputed"] > 0 or st.endswith("_disputed"))
        jobs.append(facts)
    return dict(karigars=relationships(conn, jeweller_id), jobs=jobs)


def karigar_view(conn, jeweller_id: int, rel_id: int) -> dict:
    rel = relationship(conn, jeweller_id, rel_id)
    jobs = [dict(j, status=status(conn, j["id"])) for j in
            conn.execute("SELECT * FROM job WHERE relationship_id = ? ORDER BY id DESC", (rel_id,)).fetchall()]
    return dict(rel=rel, held=exposure(conn, rel_id), jobs=jobs, last=jobs[0] if jobs else None)


def job_view(conn, jeweller_id: int, job_id: int) -> dict:
    job = _job(conn, jeweller_id, job_id)
    settlement = conn.execute("SELECT * FROM settlement_live WHERE job_id = ?", (job_id,)).fetchone()
    return dict(
        job=job, rel=relationship(conn, jeweller_id, job["relationship_id"]), status=status(conn, job_id),
        entries=conn.execute("SELECT * FROM entry_all WHERE job_id = ? ORDER BY id", (job_id,)).fetchall(),
        rec=summary(conn, job), settlement=settlement,
        payment=conn.execute("SELECT * FROM payment_live WHERE settlement_id = ?", (settlement["id"],)).fetchone()
        if settlement else None)
