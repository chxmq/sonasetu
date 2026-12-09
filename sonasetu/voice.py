"""Voice notes to text with Sarvam (saaras:v4). Set SARVAM_API_KEY.

The transcript is only used to work out what the karigar is asking. No number in the ledger ever comes from it.
"""
import json
import os
from pathlib import Path

from . import net

MIME = {".ogg": "audio/ogg", ".opus": "audio/ogg", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac",
        ".amr": "audio/amr", ".webm": "audio/webm", ".wav": "audio/wav"}


class Unavailable(Exception):
    """Voice is not set up, or Sarvam could not be reached."""


def configured() -> bool:
    return bool(os.environ.get("SARVAM_API_KEY"))


def transcribe(path: Path) -> str:
    if not configured():
        raise Unavailable("SARVAM_API_KEY is not set")
    body, content_type = net.multipart({"model": "saaras:v4", "mode": "transcribe", "language_code": "unknown"},
                                       "file", path.name, path.read_bytes(), MIME.get(path.suffix, "application/octet-stream"))
    try:
        data = net.request("POST", "https://api.sarvam.ai/speech-to-text", data=body, timeout=20,
                           headers={"api-subscription-key": os.environ["SARVAM_API_KEY"], "Content-Type": content_type})
        return (json.loads(data).get("transcript") or "").strip()
    except (net.Failed, ValueError) as e:
        raise Unavailable(str(e)) from None
