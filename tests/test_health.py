"""Outside services: a wrong key is reported at once, "not reachable" only after two checks in a row, and the notice
goes away by itself when the service works again."""
import os
import sys
import tempfile
import urllib.error

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import db, health, metadata, services  # noqa: E402


@pytest.fixture(autouse=True)
def _setup(monkeypatch):
    db.init()
    health._state.clear(); health._misses.clear()
    monkeypatch.setattr(metadata, "api_key", lambda: "")
    monkeypatch.setattr(services, "all_", lambda: [{"id": "a1", "type": "sonarr", "name": "Sonarr", "url": "http://sonarr.example", "api_key": "x"}])
    from app import events
    monkeypatch.setattr(events, "record", lambda *a, **k: None)


def _fail(exc):
    def f(*a, **k):
        raise exc
    return f


def test_falscher_schluessel_sofort(monkeypatch):
    monkeypatch.setattr(services, "get_json", _fail(urllib.error.HTTPError("u", 401, "Unauthorized", {}, None)))
    p = health.check_all()
    assert len(p) == 1 and p[0]["auth"] and p[0]["kind"] == "sonarr" and "API-Schlüssel" in p[0]["error"]


def test_nicht_erreichbar_erst_beim_zweiten_mal(monkeypatch):
    monkeypatch.setattr(services, "get_json", _fail(urllib.error.URLError("Connection refused")))
    assert health.check_all() == []
    p = health.check_all()
    assert len(p) == 1 and not p[0]["auth"]
    monkeypatch.setattr(services, "get_json", lambda *a, **k: {"version": "4"})
    assert health.check_all() == []  # works again: notice gone


def test_seerr_mit_pfad_der_den_schluessel_braucht(monkeypatch):
    monkeypatch.setattr(services, "all_", lambda: [{"id": "s1", "type": "seerr", "name": "Seerr", "url": "http://seerr.example", "api_key": "x"}])
    paths = []
    monkeypatch.setattr(services, "get_json", lambda svc, path, timeout=20: paths.append(path) or {})
    health.check_all()
    assert paths == ["/api/v1/request?take=1"]  # /api/v1/status answers without a key


def test_browser_adresse_bleibt_beim_speichern(monkeypatch):
    store = [{"id": "x1", "type": "sonarr", "name": "Sonarr", "url": "http://sonarr.example", "api_key": "alt", "web_url": "https://sonarr.example.org"}]
    monkeypatch.setattr(services, "_load", lambda: [dict(s) for s in store])
    monkeypatch.setattr(services, "_save", lambda items: store.__setitem__(slice(None), items))
    services.upsert({"id": "x1", "type": "sonarr", "url": "http://sonarr.example", "api_key": "neu"})  # only the key changed
    assert store[0]["api_key"] == "neu" and store[0]["web_url"] == "https://sonarr.example.org"
    services.upsert({"id": "x1", "type": "sonarr", "url": "http://sonarr.example", "web_url": ""})  # emptied on purpose
    assert "web_url" not in store[0] and store[0]["api_key"] == "neu"
