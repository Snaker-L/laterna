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
    for t in ("lang_verify", "lang_queue", "progress"):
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
