"""The photo of the scale that goes with a lot, and messages read aloud for the karigar."""
import base64
import os
import time

import pytest

from sonasetu import channel, net, service, voice
from test_channel import REAL, heard_from, sent_to, wa  # noqa: F401  (wa is a fixture)
from test_flow import shop
from test_web import login

JPEG = b"\xff\xd8\xff\xe0" + b"scale reads 24.360 g" * 10
PNG = b"\x89PNG\r\n\x1a\n" + b"x" * 50


def data_url(raw: bytes, kind="image/jpeg") -> str:
    return f"data:{kind};base64," + base64.b64encode(raw).decode()


def lot(**over):
    return dict(dict(kind="issue", gross="24.360", touch="91.6", touch_method="declared"), **over)


def test_a_lot_keeps_its_photo_and_only_the_shop_that_wrote_it_can_see_it(conn, client):
    _, rel, job, _ = shop(conn)
    login(client)
    entry = client.post(f"/api/jobs/{job}/entries", json=lot(photo=data_url(JPEG))).json()["id"]
    r = client.get(f"/api/entries/{entry}/photo")
    assert r.status_code == 200 and r.content == JPEG and r.headers["content-type"] == "image/jpeg"
    assert [e["photo"] for e in client.get(f"/api/orders/{job}").json()["entries"]] == [1]
    (item,) = [m for m in client.get(f"/api/sim/{rel}").json()["feed"] if m.get("subject") == "entry"]
    assert item["photo"] is True
    plain = client.post(f"/api/jobs/{job}/entries", json=lot(gross="1")).json()["id"]
    assert client.get(f"/api/entries/{plain}/photo").status_code == 400
    other = service.add_jeweller(conn, "Other", "5550000009", "pw")
    assert other and login(client, "5550000009").status_code == 200
    assert client.get(f"/api/entries/{entry}/photo").json() == {"error": "Photo not found"}


def test_a_new_order_carries_the_photo_of_its_first_lot(conn, client):
    _, rel, _, _ = shop(conn)
    login(client)
    job = client.post(f"/api/karigars/{rel}/jobs", json=dict(
        title="Ring", work_type="plain", target_touch="91.6", wastage="3", basis="issued", labour_basis="fixed",
        labour="100", due_date=str(service.today()), gross="5", touch="99.5", touch_method="declared",
        photo=data_url(PNG, "image/png"))).json()["id"]
    (entry,) = client.get(f"/api/orders/{job}").json()["entries"]
    assert entry["photo"] == 1 and client.get(f"/api/entries/{entry['id']}/photo").content == PNG


@pytest.mark.parametrize("photo", ["data:image/jpeg;base64,!!!", data_url(b"GIF89a not allowed"), data_url(JPEG, "text/html"),
                                   "https://example.com/scale.jpg", data_url(b"\xff\xd8\xff" + b"x" * channel.MAX_PHOTO)])
def test_anything_but_a_jpeg_or_png_photo_is_refused_and_nothing_is_written(conn, client, photo):
    _, _, job, _ = shop(conn)
    login(client)
    r = client.post(f"/api/jobs/{job}/entries", json=lot(photo=photo))
    assert r.status_code in (400, 413) and conn.execute("SELECT COUNT(*) FROM entry").fetchone()[0] == 0


def test_on_whatsapp_the_photo_sits_above_the_lot_and_its_buttons(conn, wa):  # noqa: F811
    wa.routes["/123/media"] = {"id": "photo-1"}
    jeweller, _, job, _ = shop(conn, **REAL)
    heard_from(conn)
    service.add_entry(conn, jeweller, job, "issue", 24_360, 0, 9160, "declared", photo=channel.save_photo(JPEG))
    service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared")  # no photo: a plain message
    channel.flush()
    with_photo, without = sent_to(wa)
    assert with_photo["interactive"]["header"] == {"type": "image", "image": {"id": "photo-1"}}
    assert "header" not in without["interactive"]
    upload = next(c for c in wa.calls if c.url.endswith("/123/media"))
    assert b'name="type"\r\n\r\nimage/jpeg' in upload.data and JPEG in upload.data


@pytest.mark.parametrize("problem", ["refused", "file gone"])
def test_a_photo_that_cannot_go_never_holds_back_the_line(conn, wa, problem):  # noqa: F811
    wa.routes["/123/media"] = net.Failed(400, '{"error": {"code": 100, "message": "Invalid parameter"}}')
    jeweller, _, job, _ = shop(conn, **REAL)
    heard_from(conn)
    photo = channel.save_photo(JPEG)
    if problem == "file gone":
        (channel.media_dir() / photo).unlink()
    service.add_entry(conn, jeweller, job, "issue", 24_360, 0, 9160, "declared", photo=photo)
    channel.flush()
    (sent,) = sent_to(wa)
    assert "header" not in sent["interactive"] and sent["interactive"]["action"]["buttons"]
    assert conn.execute("SELECT status FROM message WHERE kind = 'ledger'").fetchone()[0] == "sent"


def test_a_photo_is_evidence_and_cannot_be_swapped(conn):
    jeweller, _, job, _ = shop(conn)
    entry = service.add_entry(conn, jeweller, job, "issue", 1_000, 0, 9160, "declared", photo=channel.save_photo(JPEG))
    with pytest.raises(Exception, match="never changed"):
        conn.execute("UPDATE photo SET file = 'other.jpg' WHERE entry_id = ?", (entry,))


# --- read aloud ----------------------------------------------------------------------------------

def test_the_voice_reads_what_he_sees_in_his_language(fake_net, monkeypatch, tmp_path):
    monkeypatch.setenv("SARVAM_API_KEY", "s")
    fake = fake_net({"text-to-speech": {"audios": [base64.b64encode(b"OggS hello").decode()]}})
    path = voice.speak("ಆರ್ಡರ್ #3, Ring: ತೂಕ 24.360 ಗ್ರಾಂ · ಟಚ್ 91.60%", tmp_path, "kn")
    assert path.suffix == ".ogg" and path.read_bytes() == b"OggS hello"
    sent = fake.calls[0].json
    assert sent["language_code"] == "kn-IN" and sent["text"] == "ಆರ್ಡರ್ 3, Ring: ತೂಕ 24.360 ಗ್ರಾಂ. ಟಚ್ 91.60%"
    assert sent["output_audio_codec"] == "opus" and sent["enable_preprocessing"] is True
    assert voice.speak("ಆರ್ಡರ್ #3, Ring: ತೂಕ 24.360 ಗ್ರಾಂ · ಟಚ್ 91.60%", tmp_path, "kn") == path and len(fake.calls) == 1
    assert voice.spoken("Weight 1.000 g · x") == "Weight 1.000 grams. x"


def test_the_voice_note_uses_the_language_the_message_was_written_in(conn, wa, monkeypatch):  # noqa: F811
    """An English message naming a shop in Hindi letters is still read in English."""
    monkeypatch.setenv("SARVAM_API_KEY", "s")
    wa.routes.update({"text-to-speech": {"audios": [base64.b64encode(b"OggS lot").decode()]}, "/123/media": {"id": "a"}})
    jeweller, rel, job, _ = shop(conn, **REAL)
    conn.execute("UPDATE jeweller SET name = 'श्री ज्वेलर्स' WHERE id = ?", (jeweller,))
    service.update_karigar(conn, jeweller, rel, None, lang="en")
    heard_from(conn)
    service.add_entry(conn, jeweller, job, "issue", 24_360, 0, 9160, "declared")
    channel.flush()
    (tts,) = [c.json for c in wa.calls if "text-to-speech" in c.url]
    assert "श्री ज्वेलर्स gave you gold" in tts["text"] and tts["language_code"] == "en-IN"


def test_opus_without_its_ogg_wrapper_falls_back_to_mp3(fake_net, monkeypatch, tmp_path):
    monkeypatch.setenv("SARVAM_API_KEY", "s")
    fake_net({"text-to-speech": lambda body: {"audios": [base64.b64encode(
        b"raw opus" if body["output_audio_codec"] == "opus" else b"ID3 mp3").decode()]}})
    path = voice.speak("hello", tmp_path, "en")
    assert path.suffix == ".mp3" and path.read_bytes() == b"ID3 mp3"


def test_messages_read_aloud_are_deleted_after_90_days(conn):
    folder = channel.media_dir() / "speech"
    folder.mkdir()
    old, recent = folder / "old.ogg", folder / "recent.ogg"
    for f in (old, recent):
        f.write_bytes(b"OggS")
    long_ago = time.time() - 91 * 86400
    os.utime(old, (long_ago, long_ago))
    channel.sweep()
    assert not old.exists() and recent.exists()


def test_the_demo_phone_reads_its_messages_aloud_only_for_its_own_shop(conn, client, fake_net, monkeypatch):
    jeweller, rel, job, _ = shop(conn)
    entry = service.add_entry(conn, jeweller, job, "issue", 24_360, 0, 9160, "declared")
    login(client)
    url = f"/api/sim/{rel}/speech?subject=entry&id={entry}"
    assert client.get(f"/api/sim/{rel}").json()["voice_on"] is False
    assert "Could not make the voice note" in client.get(url).json()["error"]
    monkeypatch.setenv("SARVAM_API_KEY", "s")
    fake = fake_net({"text-to-speech": {"audios": [base64.b64encode(b"OggS lot").decode()]}})
    r = client.get(url)
    assert r.status_code == 200 and r.content == b"OggS lot" and "24.360" in fake.calls[0].json["text"]
    assert r.headers["content-type"] == "audio/ogg"
    client.post(f"/api/sim/{rel}/send", data=dict(text="mera hisaab"))
    reply = [m for m in client.get(f"/api/sim/{rel}").json()["feed"] if m["who"] == "bot"][-1]
    assert client.get(f"/api/sim/{rel}/speech?subject=message&id={reply['id']}").status_code == 200
    question = [m for m in client.get(f"/api/sim/{rel}").json()["feed"] if m["who"] == "karigar"][-1]
    assert client.get(f"/api/sim/{rel}/speech?subject=message&id={question['id']}").status_code == 400  # his own words
    service.add_jeweller(conn, "Other", "5550000009", "pw")
    login(client, "5550000009")
    assert client.get(url).status_code == 400
