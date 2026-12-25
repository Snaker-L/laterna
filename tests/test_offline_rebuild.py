"""Offline downloads survive a rebuilt database: the app sends the database id and fixed features with every download,
the server only uses a number that fits them, finds the title by its features otherwise (unique hit only), never shows
another title, and never hands old owner numbers to whoever has that number now. Plus: existing versions are reused
for offline copies instead of encoding the picture again."""
import json
import os
import sys
import tempfile
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from app import db, optimize  # noqa: E402
from app.api import offline  # noqa: E402

N = [0]


def _uniq(s):
    N[0] += 1
    return f"{s} {N[0]}-{time.time_ns()}"


@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()


def _lib():
    return db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'mixed', ?, ?)", (_uniq("Lib"), "/x/" + _uniq("p"), int(time.time())))


def _user(name="u"):
    uid = db.ex("INSERT INTO users(username, password_hash, is_admin, created_at) VALUES(?, 'x', 1, ?)", (_uniq(name), int(time.time())))
    return db.q1("SELECT * FROM users WHERE id = ?", (uid,))


def _movie(lib, title, year=2020, tmdb=None, media=None):
    return db.ex("""INSERT INTO items(library_id, type, title, sort_title, year, tmdb_id, path, media_info, added_at, updated_at)
                    VALUES(?, 'movie', ?, ?, ?, ?, ?, ?, ?, ?)""",
                 (lib, title, title, year, tmdb, "/m/" + _uniq("f") + ".mkv", json.dumps(media or {}), int(time.time()), int(time.time())))


def _episode(lib, show_title, s, e, title="Folge", show_tmdb=None):
    show = db.q1("SELECT id FROM items WHERE type = 'show' AND title = ? AND library_id = ?", (show_title, lib))
    sid = show["id"] if show else db.ex("INSERT INTO items(library_id, type, title, sort_title, tmdb_id, added_at, updated_at) VALUES(?, 'show', ?, ?, ?, ?, ?)",
                                         (lib, show_title, show_title, show_tmdb, int(time.time()), int(time.time())))
    se = db.q1("SELECT id FROM items WHERE parent_id = ? AND season_number = ?", (sid, s))
    seid = se["id"] if se else db.ex("INSERT INTO items(library_id, type, parent_id, title, sort_title, season_number, added_at, updated_at) VALUES(?, 'season', ?, ?, ?, ?, ?, ?)",
                                      (lib, sid, f"Staffel {s}", f"Staffel {s}", s, int(time.time()), int(time.time())))
    return db.ex("""INSERT INTO items(library_id, type, parent_id, title, sort_title, season_number, episode_number, path, added_at, updated_at)
                    VALUES(?, 'episode', ?, ?, ?, ?, ?, ?, ?, ?)""", (lib, seid, title, title, s, e, "/e/" + _uniq("f") + ".mkv", int(time.time()), int(time.time())))


def _item(i):
    return db.q1("SELECT * FROM items WHERE id = ?", (i,))


def _report(user, items, dev=None):
    dev = dev or _uniq("dev")
    res = offline.api_offline_inventory(offline.Inventory(device_id=dev, device_name="Tablet", app_version="1.0.80",
                                                          items=[offline.InvItem(**x) for x in items]), user)
    return dev, {r["id"]: r for r in res["items"]}, res


def test_database_id_exists_and_is_sent():
    assert len(offline.db_uid()) == 32
    db.init()  # a second start keeps it
    assert len(offline.db_uid()) == 32


def test_normal_operation_same_database_keeps_number_and_owners():
    lib, u = _lib(), _user()
    m = _movie(lib, _uniq("Film"))
    fp = offline.fingerprint(_item(m))
    _, r, res = _report(u, [{"id": m, "state": "done", "db": offline.db_uid(), "fp": fp, "owners": [u["id"]]}])
    assert res["db"] == offline.db_uid()
    assert r[m] == {"id": m, "new_id": m, "ok": True, "owners": [u["id"]]}


def test_rebuilt_database_finds_the_title_by_its_features_and_drops_old_owners():
    lib, u, other = _lib(), _user(), _user("andere")
    title = _uniq("Krimi")
    old_id = _movie(lib, _uniq("Tierfilm"))           # the old number now belongs to another title
    new_id = _movie(lib, title, 2015, tmdb=987654 + N[0])
    fp = {"type": "movie", "title": title, "year": 2015, "tmdb": _item(new_id)["tmdb_id"]}
    # downloaded in the old database (other id); the old owner number now belongs to another person
    dev, r, _ = _report(u, [{"id": old_id, "state": "done", "db": "alte-datenbank", "fp": fp, "owners": [other["id"]]}])
    assert r[old_id]["new_id"] == new_id and r[old_id]["ok"]
    assert r[old_id]["owners"] == []  # d) the person who has that number now does not get the download
    row = db.q1("SELECT * FROM offline_inventory WHERE device_id = ?", (dev,))
    assert row["item_id"] == new_id and row["unassigned"] == 0 and row["owners"] == ""


def test_number_of_another_title_without_hit_is_shown_with_the_device_title():
    lib, u = _lib(), _user()
    wrong = _movie(lib, _uniq("Tierfilm"))
    fp = {"type": "episode", "title": "Der Ausflug", "show": _uniq("Beispielserie"), "season": 2, "episode": 2}
    dev, r, _ = _report(u, [{"id": wrong, "state": "done", "db": "alte-datenbank", "fp": fp, "title": "Beispielserie · S02E02 – Der Ausflug", "owners": [u["id"]]}])
    assert r[wrong] == {"id": wrong, "new_id": None, "ok": False, "owners": []}
    adm = offline.api_offline_admin(u)
    d = next(x for x in adm["devices"] if x["device_id"] == dev)
    assert len(d["items"]) == 1 and d["items"][0]["unassigned"]
    assert d["items"][0]["title"] == "Beispielserie · S02E02 – Der Ausflug"  # never the title that has the number now
    # and never in the column "Auf Geräten" of the copies on the server
    assert all(dv.get("device") != "Tablet" for c in offline.api_offline_copies(u)["copies"] for dv in c["devices"] if c["item_id"] == wrong)


def test_restored_backup_same_database_id_but_contradicting_features():
    lib, u = _lib(), _user()
    now_other = _movie(lib, _uniq("Anderer Film"))
    fp = {"type": "movie", "title": _uniq("Gesuchter Film"), "year": 2001}
    _, r, _ = _report(u, [{"id": now_other, "state": "done", "db": offline.db_uid(), "fp": fp, "owners": [u["id"]]}])
    assert r[now_other]["new_id"] is None and not r[now_other]["ok"]


def test_ambiguous_hit_is_not_taken():
    lib1, lib2, u = _lib(), _lib(), _user()
    t = _uniq("Doppelt")
    a, b = _movie(lib1, t, 2010), _movie(lib2, t, 2010)
    _, r, _ = _report(u, [{"id": 99999999, "state": "done", "db": "alt", "fp": {"type": "movie", "title": t, "year": 2010}}])
    assert r[99999999]["new_id"] is None and a and b


def test_episode_by_show_season_and_number():
    lib, u = _lib(), _user()
    show = _uniq("Serie")
    e1, e2 = _episode(lib, show, 1, 3, "Im Wald"), _episode(lib, show, 2, 2, "Der Ausflug")
    fp = {"type": "episode", "title": "Der Ausflug (neu benannt)", "show": show, "season": 2, "episode": 2}
    _, r, _ = _report(u, [{"id": e1, "state": "done", "db": "alt", "fp": fp}])
    assert r[e1]["new_id"] == e2


def test_old_app_without_features():
    lib, u = _lib(), _user()
    asked, never = _movie(lib, _uniq("Angefordert")), _movie(lib, _uniq("Nie angefordert"))
    db.ex("INSERT INTO offline_requests(item_id, profile, user_id, requested_at) VALUES(?, 'offline720', ?, ?)", (asked, u["id"], db.now()))
    _, r, _ = _report(u, [{"id": asked, "state": "done", "owners": [u["id"]]}, {"id": never, "state": "done", "owners": [u["id"]]}])
    assert r[asked] == {"id": asked, "new_id": asked, "ok": True, "owners": [u["id"]]}  # f) works as before
    assert r[never]["ok"] is False  # rebuilt database: never asked for here -> not assigned


def test_owner_that_does_not_exist_any_more_is_dropped():
    lib, u = _lib(), _user()
    m = _movie(lib, _uniq("Film"))
    _, r, _ = _report(u, [{"id": m, "state": "done", "db": offline.db_uid(), "fp": offline.fingerprint(_item(m)), "owners": [u["id"], 987654321]}])
    assert r[m]["owners"] == [u["id"]]


def test_retry_with_features_of_another_title_is_refused():
    lib, u = _lib(), _user()
    m = _movie(lib, _uniq("Jetzt was anderes"))
    with pytest.raises(HTTPException) as e:
        offline.api_offline_request(offline.OfflineBody(item_id=m, fp={"type": "movie", "title": "Ganz anderer Titel"}), u)
    assert e.value.status_code == 409


def test_device_label():
    lib, u = _lib(), _user()
    dev, _, _ = _report(u, [])
    offline.api_offline_admin_label(dev, offline.LabelBody(label="Mein Tablet"), u)
    d = next(x for x in offline.api_offline_admin(u)["devices"] if x["device_id"] == dev)
    assert d["label"] == "Mein Tablet" and d["own_label"] == "Mein Tablet"


# ---------------------------------------------------------------- reuse instead of encoding again

H265_1080 = {"streams": [{"type": "video", "index": 0, "codec": "hevc", "bit_depth": "10", "height": 1080},
                         {"type": "audio", "index": 1, "codec": "eac3", "channels": 6, "language": "eng"},
                         {"type": "audio", "index": 2, "codec": "aac", "channels": 2, "language": "ger"}]}


def test_offline_copy_takes_the_picture_of_an_existing_optimised_version(tmp_path):
    lib = _lib()
    m = _movie(lib, _uniq("Film"), media=H265_1080)
    assert offline.optimize.offline_plan(_item(m), "offline720")["fast"] is False  # nothing to reuse: encoded
    f = tmp_path / "mobile.mp4"
    f.write_bytes(b"x")
    db.ex("INSERT INTO optimized(item_id, profile, status, path, created_at) VALUES(?, 'mobile', 'done', ?, ?)", (m, str(f), db.now()))
    p = optimize.offline_plan(_item(m), "offline720")
    assert p["fast"] and p["video_input"] == str(f) and p["video"] == ["-c:v", "copy"]
    assert p["audio"][:4] == ["-map", "0:2", "-map", "0:1"]  # German first, all languages from the original
    assert "aac" in p["audio"]  # 5.1 E-AC3 has to become stereo
    # a 720p version does not fit a 1080p offline copy
    assert optimize.offline_plan(_item(m), "offline1080")["video_input"] is None


def test_audio_already_stereo_aac_is_copied():
    lib = _lib()
    media = {"streams": [{"type": "video", "index": 0, "codec": "h264", "height": 720}, {"type": "audio", "index": 1, "codec": "aac", "channels": 2}]}
    p = optimize.offline_plan(_item(_movie(lib, _uniq("Film"), media=media)), "offline720")
    assert p["fast"] and p["video"] == ["-c:v", "copy"] and "-c:a" in p["audio"] and p["audio"][p["audio"].index("-c:a") + 1] == "copy"


# ---------------------------------------------------------------- admin: "Offline bereitstellen"

def test_prepared_copies_are_queued_and_never_cleaned_up(tmp_path):
    from app import serverconf
    lib, u = _lib(), _user()
    show = _uniq("Serie")
    e1, e2 = _episode(lib, show, 1, 1), _episode(lib, show, 1, 2)
    season = _item(e1)["parent_id"]
    r = offline.api_offline_prepare(offline.PrepareBody(ids=[season], quality="720"), u)
    assert r["total"] == 2 and r["ready"] == 0
    rows = db.q("SELECT * FROM optimized WHERE item_id IN (?, ?)", (e1, e2))
    assert len(rows) == 2 and all(x["status"] == "queued" and x["keep"] == 1 and x["profile"] == "offline720" for x in rows)
    # long finished and never downloaded: an ordinary copy goes, a prepared one stays
    f = tmp_path / "x.mp4"
    f.write_bytes(b"x")
    old = db.now() - 400 * 86400
    db.ex("UPDATE optimized SET status = 'done', path = ?, finished_at = ? WHERE item_id IN (?, ?)", (str(f), old, e1, e2))
    db.ex("UPDATE optimized SET keep = 0 WHERE item_id = ?", (e2,))
    serverconf.set_values({"offline_keep_days": 30})
    optimize.cleanup_offline()
    assert db.q1("SELECT 1 FROM optimized WHERE item_id = ?", (e1,)) and not db.q1("SELECT 1 FROM optimized WHERE item_id = ?", (e2,))
