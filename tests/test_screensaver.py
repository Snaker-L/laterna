"""Screensaver: what it shows is stored per household; the pictures of the library never include adult content and
keep to the profile's libraries; the TV app carries the same screensaver code as the web."""
import os
import re
import sys
import tempfile
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth, db  # noqa: E402
from app.main import app  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()


def _client():
    r = db.q1("SELECT id FROM users WHERE username = 'schonertest'")
    uid = r["id"] if r else db.ex("INSERT INTO users(username, password_hash, is_admin, created_at) VALUES('schonertest', 'x', 1, 0)")
    c = TestClient(app)
    c.cookies.set(auth.COOKIE_NAME, auth.create_session(uid))
    return c


def test_motiv_wird_gespeichert():
    c = _client()
    assert c.put("/api/screensaver", json={"style": "stars"}).json()["style"] == "stars"
    r = c.get("/api/screensaver").json()
    assert r["style"] == "stars" and "random" in r["styles"]
    assert c.put("/api/screensaver", json={"minutes": 10}).json() == {"ok": True, "minutes": 10, "style": "stars", "max_age": 16}  # style stays
    assert c.put("/api/screensaver", json={"style": "kaputt"}).status_code == 400


def test_bilder_nie_ab_18():
    now = int(time.time())
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'movie', '/nirgends', ?)", (f"Filme {time.time_ns()}", now))
    ok = db.ex("INSERT INTO items(library_id, type, title, sort_title, has_backdrop, added_at, updated_at) VALUES(?, 'movie', 'Familienfilm', 'f', 5, ?, ?)", (lib, now, now))
    db.ex("INSERT INTO items(library_id, type, title, sort_title, has_backdrop, age_rating, added_at, updated_at) VALUES(?, 'movie', 'Ab achtzehn', 'a', 5, 18, ?, ?)", (lib, now, now))
    db.ex("INSERT INTO items(library_id, type, title, sort_title, has_backdrop, extra, added_at, updated_at) VALUES(?, 'movie', 'Whisparr', 'w', 5, ?, ?, ?)",
          (lib, '{"source": "whisparr"}', now, now))
    db.ex("INSERT INTO items(library_id, type, title, sort_title, has_backdrop, age_rating, added_at, updated_at) VALUES(?, 'movie', 'Ab zwoelf', 'z', 5, 12, ?, ?)", (lib, now, now))
    c = _client()
    titles = {x["title"] for x in c.get("/api/screensaver/art?n=80").json()["items"]}  # standard: up to FSK 16
    assert {"Familienfilm", "Ab zwoelf"} <= titles and "Ab achtzehn" not in titles and "Whisparr" not in titles
    c.put("/api/screensaver", json={"max_age": 6})
    titles = {x["title"] for x in c.get("/api/screensaver/art?n=80").json()["items"]}
    assert "Familienfilm" in titles and "Ab zwoelf" not in titles
    c.put("/api/screensaver", json={"max_age": 18})  # the admin allows everything
    titles = {x["title"] for x in c.get("/api/screensaver/art?n=80").json()["items"]}
    assert {"Ab achtzehn", "Whisparr"} <= titles
    assert c.put("/api/screensaver", json={"max_age": 14}).status_code == 400
    c.put("/api/screensaver", json={"max_age": 16})
    assert ok


def test_tv_app_hat_denselben_code():
    web = open(os.path.join(ROOT, "app/web/static/screensaver.js"), encoding="utf-8").read()
    tv = open(os.path.join(ROOT, "app/tvapp/laterna/app.js"), encoding="utf-8").read()
    m = re.search(r"BEGIN screensaver\.js[^\n]*\n(.*?)/\* ==== END screensaver\.js", tv, re.S)
    assert m and m.group(1).strip() == web.strip()


def test_startbildschirm_je_haushalt():
    c = _client()
    r = c.get("/api/startscreen").json()
    assert r["style"] == "lantern" and r["sound"] is True and "off" in r["styles"]
    assert c.put("/api/startscreen", json={"sound": False}).json()["sound"] is False
    assert c.put("/api/startscreen", json={"style": "off"}).json() == {"ok": True, "style": "off", "sound": False}
    assert c.put("/api/startscreen", json={"style": "kaputt"}).status_code == 400
    c.put("/api/startscreen", json={"style": "lantern", "sound": True})


def test_alle_motive_waehlbar():
    """Every motif of the screensaver script can be chosen in the settings (and the other way round)."""
    from app.api import me
    web = open(os.path.join(ROOT, "app/web/static/screensaver.js"), encoding="utf-8").read()
    styles = re.search(r"var STYLES = \[([^\]]*)\]", web).group(1)
    assert set(re.findall(r'"(\w+)"', styles)) | {"random"} == set(me.SCREENSAVER_STYLES)
    c = _client()
    for st in ("day", "campfire", "fireplace"):
        assert c.put("/api/screensaver", json={"style": st}).json()["style"] == st


def test_startbildschirm_heinzelmaennchen():
    """„Heinzelmännchen klopft an“: can be chosen, its sound exists, and the TV app carries the same markup."""
    c = _client()
    assert c.put("/api/startscreen", json={"style": "gnome"}).json()["style"] == "gnome"
    c.put("/api/startscreen", json={"style": "lantern"})
    assert os.path.getsize(os.path.join(ROOT, "app/web/static/intro-gnome.mp3")) > 10000
    import json
    part = open(os.path.join(ROOT, "app/web/templates/partials/splash_gnome.html"), encoding="utf-8").read()
    tv = open(os.path.join(ROOT, "app/tvapp/laterna/app.js"), encoding="utf-8").read()
    m = re.search(r"  var SPLASH_GNOME = (.*);\n", tv)
    assert m and json.loads(m.group(1)) == part
    assert 'include "partials/splash_gnome.html"' in open(os.path.join(ROOT, "app/web/templates/partials/splash_markup.html"), encoding="utf-8").read()


def test_startbildschirm_zufaellig_und_hereinschauen():
    c = _client()
    for st in ("peek", "random"):
        assert c.put("/api/startscreen", json={"style": st}).json()["style"] == st
    c.put("/api/startscreen", json={"style": "lantern"})
    assert os.path.getsize(os.path.join(ROOT, "app/web/static/intro-peek.mp3")) > 10000
