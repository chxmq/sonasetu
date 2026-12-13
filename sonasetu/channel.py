"""Messages to and from karigars.

Incoming: the WhatsApp webhook and the simulator both log a message with receive() and then call process(),
so taps, questions and voice notes are answered by the same code on both. Slow work (downloading a voice
note, speech to text, asking a language model) happens before the write transaction, so it never holds the
database lock. A message that fails to process stays 'received' and is tried again by sweep(), so a crash,
restart or busy database never loses a karigar's tap.

Outgoing: replies and notifications are queued as message rows in the same transaction as the record they
are about. flush() sends them. WhatsApp only allows free-form messages within 24 hours of the person's last
message, so anything outside that window is held until he writes again; if an approved template is set up,
one template message a day asks him to open the chat. Temporary failures are retried; demo numbers and
people who sent STOP are never messaged. A line goes with its photo of the scale, if one was taken, and every
message to a karigar is followed by the same message as a voice note when Sarvam is set up.
"""
import json
import logging
import os
import sqlite3
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import assistant, db, messages, service, voice, whatsapp
from .ledger import Refused

log = logging.getLogger("sonasetu")
REASON_WINDOW = timedelta(minutes=30)  # after a "Wrong" tap, his next message is taken as the reason
WINDOW = timedelta(hours=24)           # WhatsApp's customer-service window
MAX_TRIES = 4
RESENDS_PER_DAY = 3                    # unanswered items re-sent to one karigar in one day, oldest first
VOICE_KEEP_DAYS, STRANGER_KEEP_DAYS, BACKUPS_KEPT = 90, 30, 14
MAX_AUDIO = 5 * 1024 * 1024
MAX_PHOTO = 4 * 1024 * 1024
PHOTO_EXT = {b"\xff\xd8\xff": ".jpg", b"\x89PNG\r\n\x1a\n": ".png"}  # by the file's first bytes, not its claimed type
PHOTO_MIME = {".jpg": "image/jpeg", ".png": "image/png"}
AUDIO_EXT = {"audio/ogg": ".ogg", "audio/opus": ".ogg", "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/aac": ".aac",
             "audio/amr": ".amr", "audio/webm": ".webm", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/x-m4a": ".m4a"}
STOP_WORDS, START_WORDS = {"stop", "बंद", "रोको", "ನಿಲ್ಲಿಸಿ"}, {"start", "शुरू", "ಶುರು", "ಪ್ರಾರಂಭಿಸಿ"}
DELIVERY_RANK = {"sent": 1, "delivered": 2, "read": 3}


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def media_dir() -> Path:
    path = Path(os.environ.get("MEDIA_DIR", "data/media"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_audio(data: bytes, mime: str) -> str:
    if len(data) > MAX_AUDIO:
        raise Refused("Voice notes can be up to 5 MB")
    ext = AUDIO_EXT.get((mime or "").split(";")[0].strip().lower())
    if not ext:
        raise Refused("That is not a voice note. Record or pick an audio file.")
    name = uuid.uuid4().hex + ext
    (media_dir() / name).write_bytes(data)
    return name


def save_photo(data: bytes) -> str:
    """A photo of the scale, kept as evidence with the lot it shows."""
    if len(data) > MAX_PHOTO:
        raise Refused("The photo can be up to 4 MB")
    ext = next((e for magic, e in PHOTO_EXT.items() if data.startswith(magic)), None)
    if not ext:
        raise Refused("That is not a photo. Take one, or pick a JPEG or PNG.")
    name = uuid.uuid4().hex + ext
    (media_dir() / name).write_bytes(data)
    return name


def _set(conn, message_id: int, **fields) -> None:
    conn.execute(f"UPDATE message SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
                 (*fields.values(), message_id))


def _message(conn, message_id: int):
    return conn.execute("SELECT * FROM message WHERE id = ?", (message_id,)).fetchone()


# --- incoming ------------------------------------------------------------------------------------

def receive(conn, phone: str, *, channel: str, kind: str, body: str | None = None, media: str | None = None,
            wamid: str | None = None, scope: int | None = None) -> int | None:
    """Log one incoming message. Returns its id, or None if WhatsApp delivered it twice."""
    if wamid and conn.execute("SELECT 1 FROM message WHERE wamid = ?", (wamid,)).fetchone():
        return None
    if channel == "whatsapp":  # he has written, so the 24-hour window is open: send what was waiting for it
        conn.execute("UPDATE message SET status = 'pending', error = NULL WHERE phone = ? AND status = 'held'", (phone,))
    karigar = conn.execute("SELECT id FROM karigar WHERE phone = ?", (phone,)).fetchone()
    return service.queue(conn, phone=phone, karigar_id=karigar["id"] if karigar else None, jeweller_id=scope,
                         channel=channel, direction="in", kind=kind, body=body, media=media, wamid=wamid)


def process(message_ids: list[int]) -> None:
    """Answer logged incoming messages, then send what was queued. Opens its own connection."""
    conn = db.connect()
    try:
        for message_id in message_ids:
            _process_one(conn, message_id)
    finally:
        conn.close()
    flush()


def _process_one(conn, message_id: int) -> None:
    m = _message(conn, message_id)
    if m["status"] != "received":
        return  # already handled, perhaps by a sweep that ran first
    try:
        understood = _understand(conn, message_id)
        with db.write(conn):
            if _message(conn, message_id)["status"] == "received":
                _answer(conn, message_id, understood)
    except Exception as e:  # kept as 'received', so sweep() tries again; one bad message must not stop the rest
        tries = m["attempts"] + 1
        log.exception("Could not handle message %s (try %s)", message_id, tries)
        _set(conn, message_id, attempts=tries, status="received" if tries < MAX_TRIES else "error",
             error=f"{type(e).__name__}: {e}"[:500])


def _awaiting_reason(conn, m):
    """The "What is wrong?" question this message answers, if it came within 30 minutes and nothing came between."""
    ask = conn.execute("""SELECT * FROM message WHERE karigar_id = ? AND channel = ? AND kind = 'ask_reason' AND id < ?
                          ORDER BY id DESC LIMIT 1""", (m["karigar_id"], m["channel"], m["id"])).fetchone()
    if not ask or datetime.fromisoformat(m["created_at"]) - datetime.fromisoformat(ask["created_at"]) > REASON_WINDOW:
        return None
    if conn.execute("SELECT 1 FROM message WHERE karigar_id = ? AND direction = 'in' AND id > ? AND id < ?",
                    (m["karigar_id"], ask["id"], m["id"])).fetchone():
        return None
    return ask


def _understand(conn, message_id: int) -> dict:
    """The slow part, outside any transaction: fetch and transcribe a voice note, classify a question."""
    m = _message(conn, message_id)
    if not m["karigar_id"] or m["kind"] in ("button", "other"):
        return {}
    if m["kind"] == "text" and (m["body"] or "").strip().lower() in STOP_WORDS | START_WORDS:
        return {"stop": m["body"].strip().lower() in STOP_WORDS}
    awaiting = _awaiting_reason(conn, m) is not None
    text = m["body"]
    if m["kind"] == "audio":
        try:
            name = m["media"]
            if name.startswith("wa:"):
                data, mime = whatsapp.download(name[3:])
                name = save_audio(data, mime)
                _set(conn, message_id, media=name)
            text = voice.transcribe(media_dir() / name)
            _set(conn, message_id, body=text)
        except (voice.Unavailable, whatsapp.Failed, Refused) as e:
            log.warning("Voice note %s not transcribed: %s", message_id, e)
            # A voice note answering "What is wrong?" is kept as his reason even without a transcript.
            saved = not (_message(conn, message_id)["media"] or "").startswith("wa:")
            return {"reason": True} if awaiting and saved else {"problem": "no_voice"}
        if not text and not awaiting:
            return {"problem": "not_heard"}
    if awaiting:
        return {"reason": True}
    intent, order, source = assistant.classify(text)
    _set(conn, message_id, intent=f"{intent}:{order or ''}:{source}")
    return {"intent": intent, "order": order}


def _answer(conn, message_id: int, understood: dict) -> None:
    """The fast part, inside one transaction: record a tap, a reason or STOP, or reply to a question."""
    m = _message(conn, message_id)
    if not m["karigar_id"]:
        _set(conn, message_id, status="ignored")  # an unknown number gets no reply, so strangers cannot use the bot
        return
    _set(conn, message_id, status="handled", error=None)
    karigar_id, scope = m["karigar_id"], m["jeweller_id"]
    lang = service.lang_for(conn, karigar_id, scope)

    def reply(body: str, **fields) -> None:
        fields.setdefault("jeweller_id", scope)
        fields.setdefault("lang", lang)  # pass lang= when the body is written in another jeweller's language
        service.queue(conn, phone=m["phone"], karigar_id=karigar_id, channel=m["channel"],
                      kind=fields.pop("kind", "reply"), body=body, **fields)

    if m["kind"] == "button":
        if m["body"] == whatsapp.SHOW:  # the button on the "please open the chat" template
            if not conn.execute("SELECT 1 FROM message WHERE phone = ? AND status = 'pending' AND direction = 'out'",
                                (m["phone"],)).fetchone():
                for fields in assistant.answer(conn, karigar_id, lang, "pending", None, scope):
                    reply(fields.pop("body"), **fields)
            return
        try:
            subject, subject_id, action = _button(m["body"])
            service.ack(conn, karigar_id, subject, subject_id, action, jeweller_id=scope, via=m["channel"])
        except Refused as e:
            reply(str(e) if m["channel"] == "sim" else messages.text(lang, "not_open"))
            return
        row = service.feed_row(conn, subject, subject_id)
        if action == "dispute":
            reply(messages.ask_reason(row["lang"], row["jeweller"]), kind="ask_reason", subject=subject,
                  subject_id=subject_id, jeweller_id=row["jeweller_id"], lang=row["lang"])
        else:
            reply(messages.recorded(row["lang"], action, row["jeweller"]), lang=row["lang"])
        return
    if "stop" in understood:
        conn.execute("UPDATE karigar SET opted_out_at = ? WHERE id = ?",
                     (service.now() if understood["stop"] else None, karigar_id))
        reply(messages.text(lang, "stopped" if understood["stop"] else "started"))
        return
    if understood.get("problem"):
        reply(messages.text(lang, understood["problem"]))
        return
    if understood.get("reason") and (ask := _awaiting_reason(conn, m)):
        _set(conn, message_id, kind="reason", subject=ask["subject"], subject_id=ask["subject_id"],
             jeweller_id=ask["jeweller_id"])
        jeweller = conn.execute("SELECT name FROM jeweller WHERE id = ?", (ask["jeweller_id"],)).fetchone()["name"]
        reply(messages.reason_saved(lang, jeweller), jeweller_id=ask["jeweller_id"])
        return
    for fields in assistant.answer(conn, karigar_id, lang, understood.get("intent", "help"), understood.get("order"), scope):
        reply(fields.pop("body"), **fields)


def _button(button_id: str | None) -> tuple[str, int, str]:
    """'ack:entry:12:confirm' -> ('entry', 12, 'confirm'). Anything else is refused."""
    parts = (button_id or "").split(":")
    if (len(parts) != 4 or parts[0] != "ack" or parts[1] not in db.CONFIRMABLE or not parts[2].isdecimal()
            or parts[3] not in ("confirm", "dispute")):
        raise Refused("Unknown button")
    return parts[1], int(parts[2]), parts[3]


def record_statuses(conn, statuses: list[dict]) -> None:
    """Delivery updates from WhatsApp. They can arrive out of order, so 'read' is never moved back to 'delivered'."""
    for s in statuses:
        row = conn.execute("SELECT id, status FROM message WHERE wamid = ? AND direction = 'out'", (s["wamid"],)).fetchone()
        if not row:
            continue
        if s["status"] == "failed":
            _set(conn, row["id"], status="failed", error=(
                "Not delivered: the karigar has not messaged in 24 hours" if s["window_closed"] else s["error"]))
        elif DELIVERY_RANK.get(s["status"], 0) > DELIVERY_RANK.get(row["status"], 0):
            _set(conn, row["id"], status=s["status"])


# --- outgoing ------------------------------------------------------------------------------------

def _window_open(conn, phone: str) -> bool:
    last = conn.execute("""SELECT created_at FROM message WHERE phone = ? AND direction = 'in' AND channel = 'whatsapp'
                           ORDER BY id DESC LIMIT 1""", (phone,)).fetchone()
    return bool(last) and utcnow() - datetime.fromisoformat(last["created_at"]) < WINDOW - timedelta(minutes=5)


def _cannot_send(conn, m) -> str | None:
    if not whatsapp.configured():
        return "WhatsApp is not connected"
    if service.is_demo(m["phone"]):
        return "Demo number: never sent"
    if m["karigar_id"] and m["kind"] not in ("reply", "ask_reason", "escalation") and conn.execute(
            "SELECT opted_out_at FROM karigar WHERE id = ?", (m["karigar_id"],)).fetchone()[0]:
        return "He sent STOP"
    return None


def _nudge(conn, m) -> None:
    """Outside the 24-hour window: one approved template a day asks the person to open the chat."""
    template = os.environ.get("WHATSAPP_TEMPLATE")
    key = f"template:{m['phone']}:{utcnow().date()}"
    if not template or conn.execute("SELECT 1 FROM message WHERE dedupe_key = ?", (key,)).fetchone():
        return
    to_karigar = m["kind"] != "escalation"
    lang = service.lang_for(conn, m["karigar_id"], m["jeweller_id"]) if to_karigar else "en"
    who = (conn.execute("SELECT name FROM jeweller WHERE id = ?", (m["jeweller_id"],)) if to_karigar else
           conn.execute("SELECT name FROM relationship WHERE karigar_id = ? AND jeweller_id = ?",
                        (m["karigar_id"], m["jeweller_id"]))).fetchone()
    name = who["name"] if who else "SonaSetu"
    message_id = service.queue(conn, phone=m["phone"], karigar_id=m["karigar_id"], jeweller_id=m["jeweller_id"],
                               kind="template", body=f"[{template}] {name}", dedupe_key=key)
    _set(conn, message_id, status="sending")
    try:
        _set(conn, message_id, status="sent", wamid=whatsapp.send_template(m["phone"], template, lang, name))
    except whatsapp.Failed as e:
        _set(conn, message_id, status="failed", error=str(e)[:500])


def flush() -> None:
    """Send queued WhatsApp messages. Runs after the transaction that queued them has committed."""
    conn = db.connect()
    try:
        for m in conn.execute("SELECT * FROM message WHERE status = 'pending' AND channel = 'whatsapp' ORDER BY id").fetchall():
            if not conn.execute("UPDATE message SET status = 'sending' WHERE id = ? AND status = 'pending'",
                                (m["id"],)).rowcount:
                continue  # another flush is sending it
            try:  # from here on, any failure leaves the message to be tried again, never stuck in 'sending'
                if reason := _cannot_send(conn, m):
                    _set(conn, m["id"], status="not_sent", error=reason)
                    continue
                if not _window_open(conn, m["phone"]):
                    _set(conn, m["id"], status="held", error="Waiting for him to message: WhatsApp's 24-hour window is closed")
                    _nudge(conn, m)
                    continue
                body = m["body"]
                if m["karigar_id"] and m["kind"] != "escalation" and not conn.execute(
                        "SELECT 1 FROM message WHERE phone = ? AND direction = 'out' AND wamid IS NOT NULL",
                        (m["phone"],)).fetchone():
                    body += "\n\n" + messages.text(_lang(conn, m), "notice")  # the first message only
                wamid = whatsapp.send(m["phone"], body, json.loads(m["buttons"]) if m["buttons"] else None, _image(conn, m))
            except Exception as e:  # anything unexpected is treated as temporary, and one message never stops the rest
                tries = m["attempts"] + 1
                retry = getattr(e, "transient", True) and tries < MAX_TRIES
                _set(conn, m["id"], status="retry" if retry else "failed", attempts=tries,
                     error=f"{type(e).__name__}: {e}"[:500] if not isinstance(e, whatsapp.Failed) else str(e)[:500])
                continue
            _set(conn, m["id"], status="sent", wamid=wamid, error=None)
            if m["karigar_id"] and m["kind"] != "escalation" and voice.configured():
                _send_voice(m, _lang(conn, m))
    finally:
        conn.close()


def _lang(conn, m) -> str:
    """The language a message is written in. Rows from before schema 6 have none: then his jeweller's choice."""
    return m["lang"] or service.lang_for(conn, m["karigar_id"], m["jeweller_id"])


def _image(conn, m) -> str | None:
    """The uploaded photo of the scale for a line, or None. The photo is extra evidence: if it cannot go, the line and
    its buttons still do."""
    photo = m["buttons"] and m["subject"] == "entry" and conn.execute(
        "SELECT file FROM photo WHERE entry_id = ?", (m["subject_id"],)).fetchone()
    if not photo:
        return None
    try:
        return whatsapp.upload((media_dir() / photo["file"]).read_bytes(), PHOTO_MIME[Path(photo["file"]).suffix],
                               photo["file"])
    except Exception as e:
        log.warning("Photo for message %s not sent, so the line goes without it: %s: %s", m["id"], type(e).__name__, e)
        return None


def _send_voice(m, lang: str) -> None:
    """The same message as a voice note, for a karigar who finds reading hard. Its failure never fails the message."""
    try:
        path = voice.speak(m["body"], media_dir() / "speech", lang)
        media_id = whatsapp.upload(path.read_bytes(), voice.MIME[path.suffix], path.name)
        whatsapp.send_audio(m["phone"], media_id, voice=path.suffix == ".ogg")
    except Exception as e:  # the text has gone; nothing here may stop the rest of the outbox
        log.warning("Voice note for message %s not sent: %s: %s", m["id"], type(e).__name__, e)


# --- the sweep: retries, recovery and daily housekeeping -----------------------------------------

def recover() -> None:
    """On start: a send cut off by a crash or restart may have reached WhatsApp; sending again risks a duplicate,
    never a loss. Only on start, because while the server runs a message in 'sending' is in flight right now.
    shortcut: assumes one server process (see db.connect)."""
    conn = db.connect()
    try:
        conn.execute("UPDATE message SET status = 'pending' WHERE status = 'sending'")
    finally:
        conn.close()


def sweep(now: datetime | None = None) -> dict:
    """Run every minute in the background and on start. Safe to run any number of times."""
    now = now or utcnow()
    conn = db.connect()
    try:
        stale = (now - timedelta(seconds=30)).isoformat(timespec="seconds")
        waiting = [r["id"] for r in conn.execute(
            "SELECT id FROM message WHERE direction = 'in' AND status = 'received' AND created_at < ? ORDER BY id", (stale,))]
        conn.execute("UPDATE message SET status = 'pending' WHERE status = 'retry'")
        housekeeping = _daily(conn, now)
    finally:
        conn.close()
    process(waiting)  # also flushes
    return dict(reprocessed=len(waiting), **housekeeping)


def _daily(conn, now: datetime) -> dict:
    """Once a day: a database backup, and deleting voice notes and strangers' messages past their keeping time."""
    done = {}
    backups = db.path().parent / "backups"
    target = backups / f"sonasetu-{now.date()}.db"
    if not target.exists():
        backups.mkdir(parents=True, exist_ok=True)
        dest = sqlite3.connect(target)
        try:
            conn.backup(dest)
        finally:
            dest.close()
        for old in sorted(backups.glob("sonasetu-*.db"))[:-BACKUPS_KEPT]:
            old.unlink()
        done["backup"] = target.name
        # Messages read aloud are kept only to save making them again; past 90 days they are made again if asked for.
        spoken_cut = now.timestamp() - VOICE_KEEP_DAYS * 86400
        for old in (media_dir() / "speech").glob("*"):
            if old.stat().st_mtime < spoken_cut:
                old.unlink(missing_ok=True)
    voice_cut = (now - timedelta(days=VOICE_KEEP_DAYS)).isoformat(timespec="seconds")
    old_notes = conn.execute("SELECT id, media FROM message WHERE media IS NOT NULL AND media NOT LIKE 'wa:%' "
                             "AND created_at < ?", (voice_cut,)).fetchall()
    for note in old_notes:
        (media_dir() / Path(note["media"]).name).unlink(missing_ok=True)
        _set(conn, note["id"], media=None, body="(voice note deleted after 90 days)")
    stranger_cut = (now - timedelta(days=STRANGER_KEEP_DAYS)).isoformat(timespec="seconds")
    strangers = conn.execute("DELETE FROM message WHERE karigar_id IS NULL AND direction = 'in' AND created_at < ?",
                             (stranger_cut,)).rowcount
    return dict(done, voice_notes_deleted=len(old_notes), strangers_deleted=strangers)


# --- the deadline check --------------------------------------------------------------------------

def scan(conn, today: date, jeweller_id: int | None = None, now: datetime | None = None) -> dict:
    """The deadline check, run twice a day and from the dashboard. Repeating it on the same day sends nothing new.

    Due today or tomorrow, or overdue, with gold still out: remind the karigar (once a day).
    Overdue and nothing heard from him since the due date: tell the jeweller (once a day).
    Anything he has not answered for a day: send it again with its buttons (once a day, at most 3 a karigar).
    """
    counts = dict(reminders=0, escalations=0, resent=0)
    for j in conn.execute(
            """SELECT j.*, r.karigar_id, r.jeweller_id, k.phone, r.lang, r.name AS karigar, jw.name AS jeweller,
                      jw.phone AS jeweller_phone
               FROM job_now j JOIN relationship r ON r.id = j.relationship_id JOIN karigar k ON k.id = r.karigar_id
               JOIN jeweller jw ON jw.id = r.jeweller_id WHERE ? IS NULL OR r.jeweller_id = ?""",
            (jeweller_id, jeweller_id)).fetchall():
        days = (date.fromisoformat(j["due_date"]) - today).days
        if days > 1 or service.status(conn, j["id"]) != "open":
            continue
        out = service.summary(conn, j).out
        if out <= 0:
            continue
        if service.queue(conn, phone=j["phone"], karigar_id=j["karigar_id"], jeweller_id=j["jeweller_id"],
                         kind="reminder", body=messages.reminder(j["lang"], j, days, out),
                         dedupe_key=f"remind:{j['id']}:{today}", lang=j["lang"]):
            counts["reminders"] += 1
        if days < 0 and service.silent_since(conn, j["karigar_id"], j["due_date"]) and service.queue(
                conn, phone=j["jeweller_phone"], karigar_id=j["karigar_id"], jeweller_id=j["jeweller_id"],
                kind="escalation", body=messages.escalation(j["karigar"], j, out),
                dedupe_key=f"escalate:{j['id']}:{today}", lang="en"):
            counts["escalations"] += 1
    day_ago = ((now or utcnow()) - timedelta(days=1)).isoformat(timespec="seconds")
    resent: dict[int, int] = {}
    for r in conn.execute("""SELECT karigar_id, jeweller_id, lang FROM relationship WHERE ? IS NULL OR jeweller_id = ?
                             ORDER BY id""", (jeweller_id, jeweller_id)).fetchall():
        if r["karigar_id"] not in resent:  # earlier runs today count too: the cap is per day, not per run
            resent[r["karigar_id"]] = conn.execute("SELECT COUNT(*) FROM message WHERE karigar_id = ? AND dedupe_key LIKE ?",
                                                   (r["karigar_id"], f"resend:%:{today}")).fetchone()[0]
        for item in service.feed(conn, r["karigar_id"], r["jeweller_id"]):
            if resent.get(r["karigar_id"], 0) >= RESENDS_PER_DAY:
                break
            if item.get("open") and item["at"] < day_ago and service.notify(
                    conn, item["subject"], item["id"], prefix=messages.text(r["lang"], "waiting") + "\n",
                    dedupe_key=f"resend:{item['subject']}:{item['id']}:{today}"):
                resent[r["karigar_id"]] = resent.get(r["karigar_id"], 0) + 1
                counts["resent"] += 1
    return counts
