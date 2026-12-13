"""WhatsApp Cloud API: check and read the webhook, send messages, photos and voice notes, download voice notes.

Set WHATSAPP_TOKEN, WHATSAPP_PHONE_NUMBER_ID, WHATSAPP_APP_SECRET and WHATSAPP_VERIFY_TOKEN.
Without them nothing is sent and the simulator is the only way to answer.
"""
import hashlib
import hmac
import json
import os

from . import net

WINDOW_CLOSED = 131047  # Meta: more than 24 hours since the person last messaged the business
SHOW = "show"           # the quick-reply payload on the template that asks someone to open the chat


class Failed(Exception):
    def __init__(self, message: str, transient: bool = False):
        super().__init__(message)
        self.transient = transient  # a network problem, rate limit or server error: try again later


def configured() -> bool:
    return bool(os.environ.get("WHATSAPP_TOKEN") and os.environ.get("WHATSAPP_PHONE_NUMBER_ID"))


def _graph() -> str:
    return f"https://graph.facebook.com/{os.environ.get('WHATSAPP_API_VERSION', 'v23.0')}"


def _auth() -> dict:
    return {"Authorization": f"Bearer {os.environ['WHATSAPP_TOKEN']}"}


def verify_signature(body: bytes, header: str | None) -> bool:
    """Meta signs each webhook body with the app secret; anything unsigned or wrongly signed is not from Meta."""
    secret = os.environ.get("WHATSAPP_APP_SECRET")
    if not secret or not header or not header.startswith("sha256="):
        return False
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header[len("sha256="):])


def parse(payload) -> tuple[list[dict], list[dict]]:
    """Incoming messages and delivery updates from one webhook call. Unknown or malformed parts are skipped."""
    inbound, statuses = [], []
    try:
        values = [change.get("value") or {} for entry in payload.get("entry") or [] for change in entry.get("changes") or []]
    except AttributeError:
        return [], []
    for value in values:
        for m in value.get("messages") or []:
            try:
                item = {"phone": m["from"], "wamid": m["id"]}
                kind = m.get("type")
                if kind == "text":
                    item.update(kind="text", body=m["text"]["body"])
                elif kind == "interactive" and m["interactive"].get("type") == "button_reply":
                    item.update(kind="button", body=m["interactive"]["button_reply"]["id"])
                elif kind == "button":  # a quick-reply button on a template message
                    item.update(kind="button", body=m["button"]["payload"])
                elif kind == "audio":
                    item.update(kind="audio", media="wa:" + m["audio"]["id"])
                else:
                    item.update(kind="other", body=str(kind))
                inbound.append(item)
            except (KeyError, TypeError, AttributeError):
                continue
        for s in value.get("statuses") or []:
            try:
                errors = "; ".join(f"{e.get('code')}: {e.get('title')}" for e in s.get("errors") or [])
                statuses.append({"wamid": s["id"], "status": s["status"], "error": errors or None,
                                 "window_closed": any(e.get("code") == WINDOW_CLOSED for e in s.get("errors") or [])})
            except (KeyError, TypeError, AttributeError):
                continue
    return inbound, statuses


def send(to: str, body: str, buttons: list | None = None, image: str | None = None) -> str:
    """Send a text, or a text with up to 3 reply buttons and an uploaded photo above it. Returns WhatsApp's message id."""
    if buttons:
        if len(body) > 1024:
            raise Failed("Message too long for reply buttons (1024 characters)")
        message = {"type": "interactive", "interactive": {
            "type": "button", "body": {"text": body},
            "action": {"buttons": [{"type": "reply", "reply": {"id": i, "title": t}} for i, t in buttons]}}}
        if image:
            message["interactive"]["header"] = {"type": "image", "image": {"id": image}}
    else:
        message = {"type": "text", "text": {"body": body}}
    return _post(to, message)


def send_audio(to: str, media_id: str, voice: bool) -> str:
    """An uploaded audio file. voice=True shows it as a voice message, which needs OGG/Opus."""
    return _post(to, {"type": "audio", "audio": {"id": media_id, "voice": voice}})


def upload(data: bytes, mime: str, filename: str) -> str:
    """Upload a photo or voice note for sending. Returns the media id, which WhatsApp keeps for 30 days."""
    body, content_type = net.multipart({"messaging_product": "whatsapp", "type": mime}, "file", filename, data, mime)
    try:
        reply = net.request("POST", f"{_graph()}/{os.environ['WHATSAPP_PHONE_NUMBER_ID']}/media", data=body, timeout=30,
                            headers={**_auth(), "Content-Type": content_type})
        return json.loads(reply)["id"]
    except net.Failed as e:
        raise Failed(_explain(e.detail) or str(e), transient=e.transient) from None
    except (KeyError, ValueError) as e:
        raise Failed(f"Unexpected reply from WhatsApp: {e}", transient=True) from None


def send_template(to: str, name: str, lang: str, param: str) -> str:
    """An approved template (needed outside the 24-hour window) with one text parameter and a quick-reply button.

    Create it in WhatsApp Manager under the same name in Hindi (hi) and English (en); see docs/setup.md.
    """
    return _post(to, {"type": "template", "template": {"name": name, "language": {"code": lang}, "components": [
        {"type": "body", "parameters": [{"type": "text", "text": param}]},
        {"type": "button", "sub_type": "quick_reply", "index": "0", "parameters": [{"type": "payload", "payload": SHOW}]},
    ]}})


def _post(to: str, message: dict) -> str:
    try:
        data = net.request("POST", f"{_graph()}/{os.environ['WHATSAPP_PHONE_NUMBER_ID']}/messages", headers=_auth(),
                           json_body={"messaging_product": "whatsapp", "recipient_type": "individual", "to": to, **message})
        return json.loads(data)["messages"][0]["id"]
    except net.Failed as e:
        raise Failed(_explain(e.detail) or str(e), transient=e.transient) from None
    except (KeyError, IndexError, ValueError) as e:
        raise Failed(f"Unexpected reply from WhatsApp: {e}", transient=True) from None


def _explain(detail: str) -> str | None:
    try:
        error = json.loads(detail)["error"]
    except (ValueError, KeyError, TypeError):
        return None
    if error.get("code") == WINDOW_CLOSED:
        return "Not delivered: he has not messaged in 24 hours, so WhatsApp only allows a template"
    return f"{error.get('code')}: {error.get('message')}"


def download(media_id: str) -> tuple[bytes, str]:
    """A voice note's bytes and type. Meta's download link expires 5 minutes after the webhook arrives."""
    try:
        meta = json.loads(net.request("GET", f"{_graph()}/{media_id}", headers=_auth()))
        return net.request("GET", meta["url"], headers=_auth(), timeout=20), meta.get("mime_type", "audio/ogg")
    except (net.Failed, KeyError, ValueError) as e:
        raise Failed(f"Could not download the voice note: {e}") from None
