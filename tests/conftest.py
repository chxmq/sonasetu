"""Every test gets an empty database and voice-note folder, and no keys for outside services,
so nothing in the suite can reach WhatsApp, Sarvam, Lyzr or Claude."""
import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from sonasetu import db, net

OUTSIDE = ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_NUMBER_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN",
           "SARVAM_API_KEY", "LYZR_API_KEY", "LYZR_AGENT_ID", "ANTHROPIC_API_KEY", "CRON_TOKEN", "SEED_DEMO")


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    for name in OUTSIDE:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("SONASETU_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("MEDIA_DIR", str(tmp_path / "media"))

    def no_network(*args, **kwargs):
        raise AssertionError(f"Unexpected network call: {args[:2]}")
    monkeypatch.setattr(net, "request", no_network)
    from sonasetu import app
    app.FAILED_LOGINS.clear()


@pytest.fixture
def conn():
    db.init()
    c = db.connect()
    yield c
    c.close()


@pytest.fixture
def client(conn):
    from sonasetu.app import app
    return TestClient(app, follow_redirects=False)


class FakeNet:
    """Answers net.request() by URL fragment, and remembers every call."""

    def __init__(self, routes: dict):
        self.routes, self.calls = routes, []

    def __call__(self, method, url, *, headers=None, json_body=None, data=None, timeout=10):
        self.calls.append(SimpleNamespace(method=method, url=url, headers=headers or {}, json=json_body, data=data))
        for fragment, reply in self.routes.items():
            if fragment in url:
                if isinstance(reply, Exception):
                    raise reply
                return reply if isinstance(reply, bytes) else json.dumps(reply(json_body) if callable(reply) else reply).encode()
        raise AssertionError(f"No fake for {method} {url}")


@pytest.fixture
def fake_net(monkeypatch):
    def install(routes):
        fake = FakeNet(routes)
        monkeypatch.setattr(net, "request", fake)
        return fake
    return install
