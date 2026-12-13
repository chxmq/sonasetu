"""Voice with Sarvam: the karigar's voice notes to text (saaras:v4), and messages to him read aloud (bulbul:v3).
Set SARVAM_API_KEY.

A transcript is only used to work out what the karigar is asking. No number in the ledger ever comes from it.
Speech is made from the same message text he reads, so he hears exactly the figures he can see.
"""
import base64
import hashlib
import json
import os
import re
from pathlib import Path

from . import net

MIME = {".ogg": "audio/ogg", ".opus": "audio/ogg", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac",
        ".amr": "audio/amr", ".webm": "audio/webm", ".wav": "audio/wav"}
LOCALE = {"hi": "hi-IN", "en": "en-IN", "kn": "kn-IN"}
TTS_MODEL = "bulbul:v3"


class Unavailable(Exception):
    """Voice is not set up, or Sarvam could not be reached."""


def configured() -> bool:
    return bool(os.environ.get("SARVAM_API_KEY"))


def _key() -> dict:
    if not configured():
        raise Unavailable("SARVAM_API_KEY is not set")
    return {"api-subscription-key": os.environ["SARVAM_API_KEY"]}


def transcribe(path: Path) -> str:
    headers = _key()
    body, content_type = net.multipart({"model": "saaras:v4", "mode": "transcribe", "language_code": "unknown"},
                                       "file", path.name, path.read_bytes(), MIME.get(path.suffix, "application/octet-stream"))
    try:
        data = net.request("POST", "https://api.sarvam.ai/speech-to-text", data=body, timeout=20,
                           headers={**headers, "Content-Type": content_type})
        return (json.loads(data).get("transcript") or "").strip()
    except (net.Failed, ValueError) as e:
        raise Unavailable(str(e)) from None


def spoken(text: str) -> str:
    """The message as it should be read out: no symbols a voice would read literally."""
    return re.sub(r"(\d) g\b", r"\1 grams", text.replace(" · ", ". ").replace("#", ""))


def speak(text: str, folder: Path, lang: str) -> Path:
    """The message read aloud in lang (hi, en or kn), as an OGG/Opus voice note (what WhatsApp plays as a voice message),
    or MP3 if Sarvam sends Opus without its OGG wrapper. Kept in folder, named by its content, so the same message is
    made once."""
    headers = _key()
    folder.mkdir(parents=True, exist_ok=True)
    words = spoken(text)
    name = hashlib.sha256(f"{TTS_MODEL}|{lang}|{words}".encode()).hexdigest()[:32]
    for done in (folder / f"{name}.ogg", folder / f"{name}.mp3"):
        if done.exists():
            return done
    for codec, ext in (("opus", ".ogg"), ("mp3", ".mp3")):
        try:
            data = net.request("POST", "https://api.sarvam.ai/text-to-speech", headers=headers, timeout=20, json_body={
                "text": words, "language_code": LOCALE[lang], "model": TTS_MODEL, "enable_preprocessing": True,
                "output_audio_codec": codec, "speech_sample_rate": 24000})
            audio = base64.b64decode(json.loads(data)["audios"][0])
        except (net.Failed, ValueError, KeyError, IndexError) as e:
            raise Unavailable(str(e)) from None
        if ext == ".mp3" or audio.startswith(b"OggS"):
            path = folder / f"{name}{ext}"
            path.write_bytes(audio)
            return path
    raise AssertionError("unreachable")
