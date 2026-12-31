"""Suche & Anfragen: Treffer zeigen, was schon in Laterna / Radarr / Seerr ist; nur der Hauptadmin legt direkt an, alle
anderen (auch weitere Admins) fragen an, auch über Seerr - Seerr bekommt die Anfrage erst nach der Freigabe, im Namen
des passenden Benutzers. Einzelnen Benutzern lässt sich Suchen und Anfragen abschalten. Dienste sind nachgebaut."""
import os
import sys
import tempfile
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import auth, db, discover, services  # noqa: E402

ORIG_TMDB = discover._search_tmdb
RADARR = {"id": "r1", "type": "radarr", "name": "Radarr", "url": "http://radarr.local:7878", "api_key": "k"}
SONARR = {"id": "s1", "type": "sonarr", "name": "Sonarr", "url": "http://sonarr.local:8989", "api_key": "k", "web_url": "https://sonarr.example.org"}
SEERR = {"id": "j1", "type": "seerr", "name": "Seerr", "url": "http://seerr.local:5055", "api_key": "k"}


@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()


@pytest.fixture()
def fake(monkeypatch):
    sent = []
    svcs = {"radarr": [RADARR], "sonarr": [SONARR], "seerr": [SEERR], "lidarr": []}

    def get_json(svc, path, timeout=30):
        if path.startswith("/api/v3/movie/lookup/tmdb"):
            return {"tmdbId": 11, "title": "Beispielfilm", "year": 2020}
        if path == "/api/v3/movie":
            return [{"tmdbId": 22, "monitored": True, "hasFile": False, "titleSlug": "anderer-film-2019"},
                    {"tmdbId": 33, "monitored": True, "hasFile": True, "titleSlug": "x", "movieFile": {"languages": [{"name": "German"}, {"name": "English"}]}}]
        if path == "/api/v3/series":
            return []
        if path.startswith("/api/v3/qualityprofile"):
            return [{"id": 4, "name": "HD"}]
        if path.startswith("/api/v3/rootfolder"):
            return [{"path": "/data/filme"}]
        if path.startswith("/api/v1/search"):  # Seerr sucht selbst (eigener TMDB-Zugang) und liefert den Status mit
            return {"results": [{"mediaType": "movie", "id": 11, "title": "Beispielfilm", "releaseDate": "2020-05-01", "posterPath": "/p.jpg"},
                                {"mediaType": "movie", "id": 22, "title": "Anderer Film", "releaseDate": "2019-01-01"},
                                {"mediaType": "movie", "id": 33, "title": "Dritter Film", "releaseDate": "2021-01-01", "mediaInfo": {"status": 2}},
                                {"mediaType": "movie", "id": 44, "title": "Vorhanden", "releaseDate": "2018-01-01"},
                                {"mediaType": "person", "id": 99, "name": "Jemand"}]}
        if path.startswith("/api/v1/user"):
            return {"results": [{"id": 9, "jellyfinUsername": "kind@example.org"}]}
        raise AssertionError(path)

    monkeypatch.setattr(services, "of_type", lambda t: svcs.get(t, []))
    monkeypatch.setattr(services, "get_json", get_json)
    monkeypatch.setattr(services, "send_json", lambda svc, m, path, body=None, timeout=60: sent.append((svc["name"], m, path, body)))
    monkeypatch.setattr(discover, "_search_tmdb", lambda q, kind: [
        {"kind": "movie", "tmdb_id": 11, "title": "Beispielfilm", "year": 2020, "overview": "", "poster": None},
        {"kind": "movie", "tmdb_id": 22, "title": "Anderer Film", "year": 2019, "overview": "", "poster": None},
        {"kind": "movie", "tmdb_id": 33, "title": "Dritter Film", "year": 2021, "overview": "", "poster": None},
        {"kind": "movie", "tmdb_id": 44, "title": "Vorhanden", "year": 2018, "overview": "", "poster": None}])
    discover.invalidate()
    return sent


def _user(admin=False, name=None):
    uid = db.ex("INSERT INTO users(username, password_hash, is_admin, created_at) VALUES(?, 'x', ?, ?)",
                (name or f"u{time.time_ns()}", 1 if admin else 0, db.now()))
    return dict(db.q1("SELECT * FROM users WHERE id = ?", (uid,)))


def test_search_marks_what_already_exists(fake):
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'movie', ?, ?)", (f"L{time.time_ns()}", f"/x/{time.time_ns()}", db.now()))
    item = db.ex("INSERT INTO items(library_id, type, title, sort_title, tmdb_id, path, added_at, updated_at) VALUES(?, 'movie', 'Vorhanden', 'v', 44, '/m/v.mkv', ?, ?)",
                 (lib, db.now(), db.now()))
    r = {x["tmdb_id"]: x for x in discover.search("film")["items"]}
    assert r[44]["laterna_id"] == item
    db.ex("UPDATE items SET audio_langs = ? WHERE id = ?", ("de,ja", item))
    r = {x["tmdb_id"]: x for x in discover.search("film")["items"]}
    assert r[44]["langs"] == "de,ja" and r[33]["langs"] == "de,en" and r[11]["langs"] == ""
    assert r[22]["arr"]["monitored"] and not r[22]["arr"]["have"] and r[22]["arr"]["link"].endswith("/movie/anderer-film-2019")
    assert r[33]["seerr"] == "angefragt"
    assert r[11]["laterna_id"] is None and r[11]["arr"] is None and {l["label"] for l in r[11]["links"]} == {"Seerr"}
    assert r[11]["year"] == 2020 and r[11]["poster"].endswith("/p.jpg") and 99 not in r


def test_without_seerr_a_rejected_tmdb_key_is_reported(fake, monkeypatch):
    import httpx
    monkeypatch.setattr(discover, "_seerr", lambda: None)
    monkeypatch.setattr(discover, "_search_tmdb", ORIG_TMDB)
    monkeypatch.setattr(discover.metadata, "api_key", lambda: "x" * 40)
    monkeypatch.setattr(httpx.Client, "get", lambda self, url, params=None: httpx.Response(401, json={"status_code": 7}))
    r = discover.search("film", "movie")
    assert r["items"] == [] and "Schlüssel" in r["error"]


def _owner():
    u = _user(admin=True)
    auth.set_owner_ids([u["id"]])
    return u


def test_owner_adds_directly_to_radarr(fake):
    r = discover.request(_owner(), "movie", "11", "Beispielfilm", 2020)
    assert r["status"] == "approved"
    name, method, path, body = fake[-1]
    assert (name, method, path) == ("Radarr", "POST", "/api/v3/movie")
    assert body["qualityProfileId"] == 4 and body["rootFolderPath"] == "/data/filme" and body["addOptions"]["searchForMovie"]


def test_other_profiles_ask_and_the_owner_approves(fake):
    db.set_setting("requests_mode", "approve")
    u, admin = _user(), _owner()
    r = discover.request(u, "movie", "11", "Beispielfilm", 2020)
    assert r["status"] == "pending" and not fake
    assert discover.request(_user(), "movie", "11", "Beispielfilm")["message"] == "Ist schon angefragt"
    req = next(x for x in discover.list_requests(u) if x["status"] == "pending")
    discover.decide(req["id"], True, admin)
    assert fake[-1][2] == "/api/v3/movie" and db.q1("SELECT status FROM media_requests WHERE id = ?", (req["id"],))["status"] == "approved"
    with pytest.raises(ValueError):
        discover.decide(req["id"], True, admin)  # schon erledigt


def test_requests_off_and_the_old_auto_mode_asks(fake):
    _owner()
    db.set_setting("requests_mode", "off")
    with pytest.raises(ValueError):
        discover.request(_user(), "movie", "12", "Beispielfilm")
    db.set_setting("requests_mode", "auto")  # früher: jeder lädt direkt - jetzt nur noch eine Anfrage
    assert discover.request(_user(), "movie", "12", "Beispielfilm")["status"] == "pending" and not fake
    db.set_setting("requests_mode", "approve")


def test_other_admins_only_ask(fake):
    _owner()
    other_admin = _user(admin=True)  # zweiter Server-Admin, kein Hauptadmin
    assert discover.request(other_admin, "movie", "13", "Beispielfilm")["status"] == "pending" and not fake
    assert not discover.can_add(other_admin)


def test_switched_off_user_can_neither_search_nor_ask(fake):
    _owner()
    u = _user()
    db.ex("UPDATE users SET no_discover = 1 WHERE id = ?", (u["id"],))
    u = dict(db.q1("SELECT * FROM users WHERE id = ?", (u["id"],)))
    assert not discover.can_discover(u)
    with pytest.raises(PermissionError):
        discover.request(u, "movie", "14", "Beispielfilm")
    assert not fake


def test_seerr_request_waits_for_the_owner_then_goes_in_the_name_of_the_matching_user(fake):
    owner = _owner()
    u = _user(name="kind@example.org")
    r = discover.request(u, "tv", "55", "Beispielserie", via="seerr")
    assert r["status"] == "pending" and not fake  # vorher ging das sofort an Seerr (ohne Seerr-Benutzer sogar als Admin)
    req = next(x for x in discover.list_requests(owner) if x["ext_id"] == "55")
    assert req["via"] == "seerr"
    discover.decide(req["id"], True, owner)
    name, method, path, body = fake[-1]
    assert (name, path) == ("Seerr", "/api/v1/request") and body == {"mediaType": "tv", "mediaId": 55, "seasons": "all", "userId": 9}


def test_owner_sends_to_seerr_right_away(fake):
    r = discover.request(_owner(), "movie", "56", "Beispielfilm", via="seerr")
    assert r["status"] == "sent" and fake[-1][2] == "/api/v1/request"


def test_seerr_auto_approve_is_taken_from_everyone_but_the_owner_and_seerr_admins(monkeypatch):
    owner = _owner()
    db.ex("UPDATE users SET username = ? WHERE id = ?", (f"chef{owner['id']}@example.org", owner["id"]))
    sent = []
    users = [{"id": 1, "permissions": 2, "displayName": "Seerr-Besitzer"},
             {"id": 2, "permissions": 32 | 128, "displayName": "Kind", "jellyfinUsername": "kind@example.org"},
             {"id": 3, "permissions": 32 | 16 | 256, "displayName": "Gast"},
             {"id": 4, "permissions": 32 | 128, "displayName": "Chef", "email": f"chef{owner['id']}@example.org"},
             {"id": 5, "permissions": 2 | 128, "displayName": "Zweiter Admin"},
             {"id": 6, "permissions": 32, "displayName": "Ohne"}]

    def get_json(svc, path, timeout=30):
        if path == "/api/v1/settings/main":
            return {"defaultPermissions": 32 | 128}
        if path.startswith("/api/v1/user"):
            return {"results": users}
        raise AssertionError(path)
    monkeypatch.setattr(services, "of_type", lambda t: [SEERR] if t == "seerr" else [])
    monkeypatch.setattr(services, "get_json", get_json)
    monkeypatch.setattr(services, "send_json", lambda svc, m, path, body=None, timeout=60: sent.append((path, body)))
    r = discover.enforce_seerr_permissions()
    assert r["defaults"] and r["users"] == ["Kind", "Gast"] and r["error"] is None
    assert ("/api/v1/settings/main", {"defaultPermissions": 32}) in sent
    assert ("/api/v1/user/2/settings/permissions", {"permissions": 32}) in sent
    assert ("/api/v1/user/3/settings/permissions", {"permissions": 32}) in sent
    assert not any("/user/4/" in p or "/user/5/" in p or "/user/1/" in p or "/user/6/" in p for p, _ in sent)
    db.set_setting("seerr_no_autoapprove", "0")  # ausgeschaltet: Laterna lässt Seerr in Ruhe
    sent.clear()
    assert discover.enforce_seerr_permissions()["users"] == [] and not sent
    db.set_setting("seerr_no_autoapprove", "1")
