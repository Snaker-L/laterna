"""A sign-in in use stays: its lifetime counts from the last use (renewed at most once a day, the browser's cookie
too); an unused one still ends after the set time."""
import os
import sys
import tempfile

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth, db, serverconf  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()


def _user():
    r = db.q1("SELECT id FROM users WHERE username = 'sitzungstest'")
    return r["id"] if r else db.ex("INSERT INTO users(username, password_hash, is_admin, created_at) VALUES('sitzungstest', 'x', 1, 0)")


def test_benutzte_anmeldung_wird_verlaengert():
    token = auth.create_session(_user())
    db.ex("UPDATE sessions SET expires_at = ? WHERE token = ?", (db.now() + 3600, token))  # nearly over
    c = TestClient(app)
    r = c.get("/api/library-rev", cookies={auth.COOKIE_NAME: token})
    assert r.status_code == 200
    exp = db.q1("SELECT expires_at FROM sessions WHERE token = ?", (token,))["expires_at"]
    assert exp >= db.now() + serverconf.session_seconds() - 5
    assert auth.COOKIE_NAME in r.headers.get("set-cookie", "")
    r = c.get("/api/library-rev", cookies={auth.COOKIE_NAME: token})  # renewed just now: not again
    assert auth.COOKIE_NAME not in r.headers.get("set-cookie", "")


def test_abgelaufene_bleibt_abgelaufen():
    token = auth.create_session(_user())
    db.ex("UPDATE sessions SET expires_at = ? WHERE token = ?", (db.now() - 10, token))
    r = TestClient(app).get("/api/library-rev", cookies={auth.COOKIE_NAME: token})
    assert r.status_code == 401
