"""Audio tracks with a wrong language tag (app/langverify.py): strict verdict, result survives a rescan, "keep" stays,
nothing runs while somebody watches."""
import json
import os
import sys
import tempfile
import threading
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth, db, langdetect, langverify, scanner, streaming  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def _clean():
    db.init()
    langverify._todo = None
    langverify.stop_all()
    db.set_setting(langverify.HOLD_KEY, None)
    db.set_setting(langverify.PLAY_KEY, None)
    for t in ("lang_verify", "lang_queue", "progress", "items"):
        db.ex(f"DELETE FROM {t}")


def _v(**n):
    return [(lang, 0.97) for lang, k in n.items() for _ in range(k)]


def test_urteil():
    j = langverify.judge
    assert j(_v(en=15), "de")["lang"] == "eng" and j(_v(en=15), "de")["state"] == "wrong"
    assert j(_v(en=14, de=1), "de")["state"] == "wrong"      # a single excerpt is not reliable
    assert j(_v(en=12, de=3), "de")["state"] == "unsure"     # two languages
    assert j(_v(en=8, fr=5), "de")["state"] == "unsure"
    assert j(_v(en=5) + [("en", 0.4)] * 10, "de")["state"] == "unsure"  # music, hardly any speech
    assert j([], "de")["state"] == "unsure"
    assert j(_v(de=3, fr=1), "de")["state"] == "ok"          # one place misheard as "fr"
    assert j(_v(da=15), "no")["state"] == "unsure" and j(_v(hr=15), "sr")["state"] == "unsure"  # easily confused
    assert j(_v(hr=15), "de")["state"] == "unsure"           # no flag for it


def _check(monkeypatch, base, small=None, tag="de"):
    """check() with fake excerpts: base/small(position number) -> (language, probability)"""
    asked = []
    monkeypatch.setattr(langdetect, "_clip", lambda job, f: asked.append(f) or len(asked) - 1)
    monkeypatch.setattr(langdetect, "_vote", lambda model, clips: [model(c) for c in clips])
    monkeypatch.setattr(langdetect, "BIG_MODEL_DIR", tempfile.gettempdir())
    res = langverify.check({"code": tag, "duration": 1300, "path": __file__}, {"base": lambda: base, "small": lambda: small or base})
    return res, len(asked)


def test_stufen(monkeypatch):
    res, n = _check(monkeypatch, lambda c: ("de", 0.99))
    assert res["state"] == "ok" and n == 2                   # right tag: two short reads
    res, n = _check(monkeypatch, lambda c: ("en", 0.99))
    assert res["state"] == "wrong" and n == 15
    res, n = _check(monkeypatch, lambda c: ("en", 0.99), lambda c: ("de", 0.99))
    assert res["state"] == "unsure" and res["lang"] is None  # the larger model disagrees
    res, n = _check(monkeypatch, lambda c: ("en", 0.3))
    assert res["state"] == "unsure" and n == 5               # music only
    with pytest.raises(OSError):                             # share not connected: no result at all, tried again later
        langverify.check({"code": "de", "duration": 1300, "path": "/nirgends/x.mkv"}, {})


def _file(tmp_path, *langs):
    """A scanned film with audio tracks of these tags; returns (item, scan again)."""
    name = f"Beispielfilm {time.time_ns()}"
    f = tmp_path / f"{name}.mkv"
    f.write_bytes(b"x" * (1000 + time.time_ns() % 100000))
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'movie', ?, 0)", (name, str(tmp_path)))

    def scan():
        probe = {"duration": 1300, "container": "matroska", "video_codec": "h264", "audio_codec": "aac", "width": 1920, "height": 1080, "bitrate": 1,
                 "chapters": [], "streams": [{"index": 0, "type": "video"}] + [{"index": i, "type": "audio", "language": x, "codec": "aac"} for i, x in enumerate(langs, 1)]}
        scanner._upsert_file_item(lib, "movie", None, name, 2020, f, probe=probe)
        langverify.refresh_flags()
        return db.q1("SELECT * FROM items WHERE path = ?", (str(f),))
    return scan(), scan


def _jobs(item):
    return [j for j in langverify.jobs() if j["item"] == item["id"]]


def _audio(item):
    return [(s["language"], s.get("lang_tag")) for s in db.item_media_info(db.q1("SELECT media_info FROM items WHERE id = ?", (item["id"],)))["streams"] if s["type"] == "audio"]


def _flags(item):
    return db.q1("SELECT audio_langs FROM items WHERE id = ?", (item["id"],))["audio_langs"]


WRONG = {"state": "wrong", "lang": "eng", "p": 0.98, "n": 15, "heard": {"en": 15}}
OK = {"state": "ok", "lang": None, "p": 0.98, "n": 2, "heard": {}}


def test_ergebnis_uebersteht_scan_und_behalten(tmp_path):
    item, scan = _file(tmp_path, "ger", "eng")
    assert _flags(item) == "de,en"
    jobs = _jobs(item)
    assert [(j["index"], j["code"]) for j in jobs] == [(1, "de"), (2, "en")]
    assert langverify.store(jobs[0], WRONG) and not langverify.store(jobs[1], OK)
    langverify.refresh_flags()
    assert _audio(item) == [("eng", "ger"), ("eng", None)] and _flags(item) == "en"
    assert _jobs(item) == []                                 # every file once
    item = scan()                                            # probed again, same file
    assert _audio(item) == [("eng", "ger"), ("eng", None)] and _flags(item) == "en"
    row = next(r for r in langverify.mislabelled() if r["item_id"] == item["id"])
    assert (row["tag"], row["lang"], row["state"]) == ("ger", "eng", "wrong")
    # "Angabe der Datei behalten": never overruled again, not by a new check either
    assert langverify.set_keep(row["id"], True)
    assert _audio(item) == [("ger", None), ("eng", None)] and _flags(item) == "de,en"
    langverify.store(jobs[0], WRONG)
    item = scan()
    assert _audio(item)[0] == ("ger", None)
    langverify.request(item)
    assert [j["index"] for j in _jobs(item)] in ([], [2])
    # and back
    assert langverify.set_keep(row["id"], False) and _audio(item)[0] == ("eng", "ger")


def test_neue_datei_gilt_als_ungeprueft(tmp_path):
    item, scan = _file(tmp_path, "ger")
    langverify.store(_jobs(item)[0], WRONG)
    with open(item["path"], "ab") as f:
        f.write(b"neu")
    item = scan()
    assert _audio(item) == [("ger", None)] and len(_jobs(item)) == 1


def test_knopf_und_liste(tmp_path):
    item, _ = _file(tmp_path, "ger")
    langverify.store(_jobs(item)[0], OK)
    assert _jobs(item) == []
    uid = db.ex("INSERT INTO users(username, password_hash, is_admin, created_at) VALUES(?, 'x', 1, 0)", (f"ton{time.time_ns()}",))
    c = TestClient(app)
    c.cookies.set(auth.COOKIE_NAME, auth.create_session(uid))
    langdetect_available, langdetect.available = langdetect.available, lambda: True
    try:
        db.ex("UPDATE lang_verify SET at = at - 10")
        assert c.post(f"/api/items/{item['id']}/check-audio-language").json()["files"] == 1
    finally:
        langdetect.available = langdetect_available
    job = _jobs(item)[0]
    assert job["forced"]
    langverify.store(job, WRONG)
    row = next(r for r in c.get("/api/admin/langdetect").json()["wrong"] if r["item_id"] == item["id"])
    assert c.get(f"/api/items/{item['id']}").json()["streams"][1]["lang_tag"] == "ger"
    assert c.post(f"/api/admin/langdetect/wrong/{row['id']}", json={"keep": True}).status_code == 200
    assert _audio(item) == [("ger", None)]


def test_wiedergabe_bricht_pruefung_ab(monkeypatch):
    s = streaming.Session(id="w", user_id=1, username="x", item_id=1, title="x", method="directplay", quality="original", hw="")
    streaming.SESSIONS["w"] = s
    try:
        assert langverify.watching()
        s.last_seen -= 1000
        assert not langverify.watching()
    finally:
        streaming.SESSIONS.pop("w")
    # a check that is already running is stopped (its process too) and not counted as a result
    monkeypatch.setattr(langverify, "watching", lambda: True)
    monkeypatch.setattr(langverify.sys, "executable", "cat")  # answers nothing useful
    w = langverify._Worker()
    import subprocess
    real = subprocess.Popen
    monkeypatch.setattr(langverify.subprocess, "Popen", lambda cmd, **k: real(["sleep", "60"], **k))
    t = time.time()
    assert w.run({"x": 1}, threading.Event()) is None and time.time() - t < 10
    assert w.proc is None


def test_flaggen_json_bleibt_lesbar(tmp_path):
    item, _ = _file(tmp_path, "ger")
    langverify.store(_jobs(item)[0], WRONG)
    assert json.loads(db.q1("SELECT heard FROM lang_verify")["heard"]) == {"en": 15}


def _untagged(tmp_path, tag=""):
    """A show with two episodes: one without a tag in the file, one tagged German."""
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'tv', ?, 0)", (f"S{time.time_ns()}", str(tmp_path)))

    def add(**k):
        k = {"library_id": lib, "added_at": 1, "updated_at": 1, "sort_title": k["title"], **k}
        return db.ex(f"INSERT INTO items({','.join(k)}) VALUES({','.join('?' * len(k))})", tuple(k.values()))
    show = add(type="show", title="Beispielserie")
    season = add(type="season", title="Staffel 1", parent_id=show, season_number=1)
    ids = []
    for n, t in ((1, tag), (2, "ger")):
        f = tmp_path / f"folge{n}.mkv"
        f.write_bytes(b"x" * (10 + n))
        ids.append(add(type="episode", title=f"Folge {n}", parent_id=season, season_number=1, episode_number=n, path=str(f), size=10 + n, mtime=5, duration=300,
                       media_info=json.dumps({"streams": [{"index": 0, "type": "video"}, {"index": 1, "type": "audio", "language": t}]})))
    return show, ids


def test_uebersicht_je_titel(tmp_path, monkeypatch):
    monkeypatch.setattr(langdetect, "available", lambda: True)
    show, (a, b) = _untagged(tmp_path)
    o = langverify.overview()
    g, = o["titles"]
    assert (g["id"], g["files"], g["open"], g["checked"]) == (show, 2, 2, 0) and langverify.unclear(show) == []  # not checked yet: "Offen"
    langdetect._apply({"item": a, "index": 1, "method": "whisper", "lang": None, "why": "kaum Sprache (Musik/Geräusche)"})
    langverify.store(next(j for j in langverify.jobs() if j["item"] == b), {"state": "unsure", "why": "zwei Sprachen", "p": 0.5, "n": 15})
    o = langverify.overview()
    g, = o["titles"]
    assert (g["open"], g["checked"], g["unclear"], g["untagged"]) == (0, 2, 2, 1)
    assert g["why"] == {"kaum Sprache (Musik/Geräusche)": 1, "zwei Sprachen": 1} and g["tags"] == {"": 1, "ger": 1} and g["audio"] == {"ger": 1}
    assert o["totals"]["unclear"] == 2 and o["totals"]["open"] == 0
    assert [(r["item_id"], r["track"], r["tag"], r["why"]) for r in langverify.unclear(show)] == \
        [(a, 1, None, "kaum Sprache (Musik/Geräusche)"), (b, 1, "ger", "zwei Sprachen")]
    # "Neu prüfen": both files again, also the one without a tag; the old result stays until the new one is there
    db.ex("UPDATE lang_verify SET at = at - 10")
    mi = db.item_media_info(db.q1("SELECT media_info FROM items WHERE id = ?", (a,)))
    mi["streams"][1]["lang_check"]["at"] -= 10
    db.ex("UPDATE items SET media_info = ? WHERE id = ?", (json.dumps(mi), a))
    assert langverify.request({"id": show, "type": "show"}) == 2
    assert {(j["item"], j["kind"], j["forced"]) for j in langverify.jobs()} == {(a, "audio", True), (b, "tagged", True)}
    assert langdetect._apply({"item": a, "index": 1, "method": "whisper", "lang": "ger", "p": 0.9})
    assert [j["item"] for j in langverify.jobs()] == [b] and langverify.overview()["titles"][0]["asked"] == 1


def _run_loop(seconds_until, monkeypatch):
    """The real background loop with a worker that answers at once; runs until seconds_until() is true."""
    stop = threading.Event()
    monkeypatch.setattr(langverify, "_nap", lambda s, n: s.wait(0.02))
    real_wait = stop.wait
    monkeypatch.setattr(stop, "wait", lambda t=None: real_wait(min(t or 0, 0.02)))
    th = threading.Thread(target=langverify.loop, args=(stop,), daemon=True)
    th.start()
    end = time.time() + 5
    while time.time() < end and not seconds_until():
        time.sleep(0.01)
    stop.set()
    th.join(5)
    assert not th.is_alive()
    return seconds_until()


def test_jetzt_pruefen_anhalten_weiter(tmp_path, monkeypatch):
    monkeypatch.setattr(langdetect, "available", lambda: True)
    monkeypatch.setattr(langverify, "night", lambda: False)
    db.set_setting("lang_verify_since", str(int(time.time()) + 100))  # existing collection, nothing new
    for _ in range(4):
        _file(tmp_path, "ger")
    done, look = [], {"on": False}

    def run(self, job, stop, gentle=False):
        if db.get_setting(langverify.HOLD_KEY):
            return None
        done.append(job["item"])
        if len(done) == 2:
            langverify.stop_all()  # "Anhalten" while it runs
        return dict(OK)
    monkeypatch.setattr(langverify._Worker, "run", run)
    monkeypatch.setattr(langverify, "watching", lambda: look["on"])
    assert not _run_loop(lambda: bool(done) or None, monkeypatch) or done == []  # by day nothing starts by itself
    langverify.start_all()
    _run_loop(lambda: len(done) > 2, monkeypatch)
    assert len(done) == 2 and langverify.overview()["totals"]["open"] == 2 and langverify.overview()["state"]["held"]
    look["on"] = True                                        # somebody watches: pause, then on with the rest only
    langverify.start_all()
    _run_loop(lambda: langverify.state["paused"], monkeypatch)
    assert len(done) == 2
    look["on"] = False
    _run_loop(lambda: db.get_setting(langverify.RUN_KEY) is None, monkeypatch)
    assert len(done) == 4 and len(set(done)) == 4 and langverify.overview()["totals"]["open"] == 0


def test_anhalten_gilt_bis_zur_naechsten_nacht(tmp_path, monkeypatch):
    monkeypatch.setattr(langdetect, "available", lambda: True)
    db.set_setting("lang_verify_since", str(int(time.time()) + 100))
    _file(tmp_path, "ger")
    dark, done = {"on": True}, []
    monkeypatch.setattr(langverify, "night", lambda: dark["on"])
    monkeypatch.setattr(langverify._Worker, "run", lambda self, job, stop, gentle=False: done.append(1) or dict(OK))
    langverify.stop_all()
    stop_at = time.time() + 0.3
    _run_loop(lambda: time.time() > stop_at, monkeypatch)
    assert not done                                          # stopped in the night: not this night any more
    dark["on"] = False
    times = iter([False] * 3)
    monkeypatch.setattr(langverify, "night", lambda: next(times, True))
    assert _run_loop(lambda: bool(done), monkeypatch)


def test_uebersicht_zeigt_neu_pruefen_sofort(tmp_path, monkeypatch):
    """While the thread rebuilds the queue the page must not show the old one."""
    monkeypatch.setattr(langdetect, "available", lambda: True)
    monkeypatch.setattr(langverify, "night", lambda: False)
    db.set_setting("lang_verify_since", str(int(time.time()) + 100))
    _file(tmp_path, "ger")
    real, seen = langverify.jobs, []

    def jobs():
        if not seen:
            seen.append(1)
            seen.append(langverify.overview()["totals"]["open"])
        return real()
    langverify._todo = []                                    # the old queue: nothing open
    langverify._dirty.set()
    monkeypatch.setattr(langverify, "jobs", jobs)
    _run_loop(lambda: len(seen) > 1, monkeypatch)
    assert seen[1] == 1


def test_neu_pruefen_liest_geaenderte_datei(tmp_path, monkeypatch):
    """The tag was corrected in the file by another program/server: "Neu prüfen" must see it without a library scan."""
    monkeypatch.setattr(langdetect, "available", lambda: True)
    monkeypatch.setattr(langverify, "night", lambda: False)
    monkeypatch.setattr(langverify, "watching", lambda: False)
    db.set_setting("lang_verify_since", str(int(time.time()) + 100))
    item, _ = _file(tmp_path, "ger")
    langverify.store(_jobs(item)[0], WRONG)
    assert _audio(item) == [("eng", "ger")]
    db.ex("UPDATE lang_verify SET at = at - 100")
    os.utime(item["path"], (time.time() - 9000,) * 2)
    monkeypatch.setattr(scanner.ffmpeg, "probe", lambda path: {
        "duration": 1300, "container": "matroska", "video_codec": "h264", "audio_codec": "aac", "width": 1, "height": 1, "bitrate": 1, "chapters": [],
        "streams": [{"index": 0, "type": "video"}, {"index": 1, "type": "audio", "language": "eng", "codec": "aac"}]})
    tags = []
    monkeypatch.setattr(langverify._Worker, "run", lambda self, job, stop, gentle=False: tags.append(job["tag"]) or dict(OK))
    langverify.request(item)
    _run_loop(lambda: bool(tags) and not db.q("SELECT 1 FROM lang_queue"), monkeypatch)
    o = langverify.overview()
    assert tags == ["eng"] and _audio(item) == [("eng", None)] and o["wrong"] == [] and o["totals"]["open"] == 0


def test_schalter_pruefen_waehrend_jemand_schaut(tmp_path, monkeypatch):
    monkeypatch.setattr(langdetect, "available", lambda: True)
    monkeypatch.setattr(langverify, "night", lambda: False)
    db.set_setting("lang_verify_since", str(int(time.time()) + 100))
    _file(tmp_path, "ger")
    done = []
    monkeypatch.setattr(langverify._Worker, "run", lambda self, job, stop, gentle=False: done.append(gentle) or dict(OK))
    s = streaming.Session(id="w", user_id=1, username="x", item_id=1, title="x", method="directplay", quality="original", hw="none")
    streaming.SESSIONS["w"] = s
    c = TestClient(app)
    assert c.post("/api/admin/langdetect/while-watching", json={"on": True}).status_code == 401
    app.dependency_overrides[auth.admin_user] = lambda: {"id": 1, "is_admin": 1}
    try:
        langverify.start_all()
        _run_loop(lambda: langverify.state["paused"], monkeypatch)
        assert not done                                      # switch off: pause as before
        assert c.post("/api/admin/langdetect/while-watching", json={"on": True}).status_code == 200
        s.method, s.hw = "transcode", "software"             # a video is being converted: pause all the same
        langverify.state["paused"] = False
        _run_loop(lambda: langverify.state["paused"], monkeypatch)
        assert not done
        s.hw = "copy"                                        # only repackaged
        assert not langverify.must_pause()
        s.method, s.hw = "directplay", "none"
        _run_loop(lambda: bool(done), monkeypatch)
        assert done == [True]                                # goes on, gently
        st = c.get("/api/admin/langdetect").json()["state"]
        assert st["while_watching"] and st["watching"]
    finally:
        streaming.SESSIONS.pop("w")
        app.dependency_overrides.clear()
