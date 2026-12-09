"""Messages to and from karigars.

The WhatsApp webhook and the simulator both log an incoming message with receive() and then call process(),
so taps, questions and voice notes are answered by the same code on both. Slow work (downloading a voice
note, speech to text, asking a language model) happens before the write transaction, so it never holds the
database lock. Replies are queued as message rows; flush() sends the WhatsApp ones.
"""
import json
import logging
import os
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import assistant, db, messages, service, voice, whatsapp
from .ledger import Refused

log = logging.getLogger("sonasetu")
REASON_WINDOW = timedelta(minutes=30)  # after a "Wrong" tap, his next message is taken as the reason
MAX_AUDIO = 5 * 1024 * 1024
AUDIO_EXT = {"audio/ogg": ".ogg", "audio/opus": ".ogg", "audio/mpeg": ".mp3", "audio/mp4": ".m4a", "audio/aac": ".aac",
             "audio/amr": ".amr", "audio/webm": ".webm", "audio/wav": ".wav", "audio/x-wav": ".wav", "audio/x-m4a": ".m4a"}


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


def receive(conn, phone: str, *, channel: str, kind: str, body: str | None = None, media: str | None = None,
            wamid: str | None = None, scope: int | None = None) -> int | None:
    """Log one incoming message. Returns its id, or None if WhatsApp delivered it twice."""
    if wamid and conn.execute("SELECT 1 FROM message WHERE wamid = ?", (wamid,)).fetchone():
        return None
    karigar = conn.execute("SELECT id FROM karigar WHERE phone = ?", (phone,)).fetchone()
    return service.queue(conn, phone=phone, karigar_id=karigar["id"] if karigar else None, jeweller_id=scope,
                         channel=channel, direction="in", kind=kind, body=body, media=media, wamid=wamid)


def process(message_ids: list[int]) -> None:
    """Answer logged incoming messages, then send what was queued. Opens its own connection."""
    conn = db.connect()
    try:
        for message_id in message_ids:
            try:
                understood = _understand(conn, message_id)
                conn.execute("BEGIN IMMEDIATE")
                try:
                    _answer(conn, message_id, understood)
                    conn.execute("COMMIT")
                except BaseException:
                    conn.execute("ROLLBACK")
                    raise
            except Exception as e:  # one bad message must not stop the rest
                log.exception("Could not handle message %s", message_id)
                _set(conn, message_id, status="error", error=f"{type(e).__name__}: {e}"[:500])
    finally:
        conn.close()
    flush()


def _set(conn, message_id: int, **fields) -> None:
    conn.execute(f"UPDATE message SET {', '.join(f'{k} = ?' for k in fields)} WHERE id = ?",
                 (*fields.values(), message_id))


def _message(conn, message_id: int):
    return conn.execute("SELECT * FROM message WHERE id = ?", (message_id,)).fetchone()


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
            return {"problem": "no_voice"}
        if not text:
            return {"problem": "not_heard"}
    if _awaiting_reason(conn, m):
        return {"reason": True}
    intent, order, source = assistant.classify(text)
    _set(conn, message_id, intent=f"{intent}:{order or ''}:{source}")
    return {"intent": intent, "order": order}


def _answer(conn, message_id: int, understood: dict) -> None:
    """The fast part, inside one transaction: record a tap or a reason, or reply to a question."""
    m = _message(conn, message_id)
    karigar = conn.execute("SELECT * FROM karigar WHERE id = ?", (m["karigar_id"],)).fetchone() if m["karigar_id"] else None
    if not karigar:
        _set(conn, message_id, status="ignored")  # an unknown number gets no reply, so strangers cannot use the bot
        return
    _set(conn, message_id, status="handled")
    lang, scope = karigar["lang"], m["jeweller_id"]

    def reply(body: str, **fields) -> None:
        fields.setdefault("jeweller_id", scope)
        service.queue(conn, phone=m["phone"], karigar_id=karigar["id"], channel=m["channel"],
                      kind=fields.pop("kind", "reply"), body=body, **fields)

    if m["kind"] == "button":
        try:
            subject, subject_id, action = _button(m["body"])
            service.ack(conn, karigar["id"], subject, subject_id, action, jeweller_id=scope)
        except Refused:
            reply(messages.text(lang, "not_open"))
            return
        row = service.feed_row(conn, subject, subject_id)
        if action == "dispute":
            reply(messages.ask_reason(lang, row["jeweller"]), kind="ask_reason", subject=subject,
                  subject_id=subject_id, jeweller_id=row["jeweller_id"])
        else:
            reply(messages.recorded(lang, action, row["jeweller"]))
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
    for fields in assistant.answer(conn, karigar, understood.get("intent", "help"), understood.get("order"), scope):
        reply(fields.pop("body"), **fields)


def _button(button_id: str | None) -> tuple[str, int, str]:
    """'ack:entry:12:confirm' -> ('entry', 12, 'confirm'). Anything else is refused."""
    parts = (button_id or "").split(":")
    if (len(parts) != 4 or parts[0] != "ack" or parts[1] not in db.CONFIRMABLE or not parts[2].isdecimal()
            or parts[3] not in ("confirm", "dispute")):
        raise Refused("Unknown button")
    return parts[1], int(parts[2]), parts[3]


def record_statuses(conn, statuses: list[dict]) -> None:
    """Delivery updates from WhatsApp for messages we sent."""
    for s in statuses:
        error = ("Not delivered: the karigar has not messaged in 24 hours, so WhatsApp only allows a template"
                 if s["window_closed"] else s["error"])
        conn.execute("UPDATE message SET status = ?, error = COALESCE(?, error) WHERE wamid = ? AND direction = 'out'",
                     (s["status"], error, s["wamid"]))


def flush() -> None:
    """Send queued WhatsApp messages. Runs after the transaction that queued them has committed."""
    conn = db.connect()
    try:
        for m in conn.execute("SELECT * FROM message WHERE status = 'pending' AND channel = 'whatsapp' ORDER BY id").fetchall():
            if not conn.execute("UPDATE message SET status = 'sending' WHERE id = ? AND status = 'pending'",
                                (m["id"],)).rowcount:
                continue  # another flush is sending it
            if not whatsapp.configured():
                _set(conn, m["id"], status="not_sent", error="WhatsApp is not connected")
                continue
            try:
                wamid = whatsapp.send(m["phone"], m["body"], json.loads(m["buttons"]) if m["buttons"] else None)
                _set(conn, m["id"], status="sent", wamid=wamid)
            except whatsapp.Failed as e:
                _set(conn, m["id"], status="failed", error=str(e)[:500])
    finally:
        conn.close()


def scan(conn, today: date, jeweller_id: int | None = None, now: datetime | None = None) -> dict:
    """The deadline check, run twice a day and from the dashboard. Repeating it on the same day sends nothing new.

    Due today or tomorrow, or overdue, with gold still out: remind the karigar (once a day).
    Overdue and nothing heard from him since the due date: tell the jeweller (once a day).
    Anything he has not answered for a day: send it again with its buttons (once a day).
    """
    counts = dict(reminders=0, escalations=0, resent=0)
    for j in conn.execute(
            """SELECT j.*, r.karigar_id, r.jeweller_id, k.phone, k.lang, k.name AS karigar, jw.name AS jeweller,
                      jw.phone AS jeweller_phone
               FROM job j JOIN relationship r ON r.id = j.relationship_id JOIN karigar k ON k.id = r.karigar_id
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
                         dedupe_key=f"remind:{j['id']}:{today}"):
            counts["reminders"] += 1
        if days < 0 and service.silent_since(conn, j["karigar_id"], j["due_date"]) and service.queue(
                conn, phone=j["jeweller_phone"], karigar_id=j["karigar_id"], jeweller_id=j["jeweller_id"],
                kind="escalation", body=messages.escalation(j["karigar"], j, out),
                dedupe_key=f"escalate:{j['id']}:{today}"):
            counts["escalations"] += 1
    day_ago = ((now or datetime.now(timezone.utc)) - timedelta(days=1)).isoformat(timespec="seconds")
    for r in conn.execute("""SELECT r.karigar_id, r.jeweller_id, k.lang FROM relationship r JOIN karigar k ON k.id = r.karigar_id
                             WHERE ? IS NULL OR r.jeweller_id = ?""", (jeweller_id, jeweller_id)).fetchall():
        for item in service.feed(conn, r["karigar_id"], r["jeweller_id"]):
            if item.get("open") and item["at"] < day_ago and service.notify(
                    conn, item["subject"], item["id"], prefix=messages.text(r["lang"], "waiting") + "\n",
                    dedupe_key=f"resend:{item['subject']}:{item['id']}:{today}"):
                counts["resent"] += 1
    return counts
