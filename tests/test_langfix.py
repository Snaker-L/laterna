"""Wrong language tag corrected in the file itself (app/langfix.py): only the tag changes, undo restores the original,
marks and results survive the next scan. Needs ffmpeg and MKVToolNix."""
import os
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import auth, db, langfix, langverify, scanner  # noqa: E402
from app.main import app  # noqa: E402

pytestmark = pytest.mark.skipif(not langfix.available(), reason="MKVToolNix fehlt")


@pytest.fixture(autouse=True)
def _clean(monkeypatch):
    monkeypatch.setattr(langfix, "SETTLE", 0)
    db.init()
    for t in ("lang_verify", "lang_queue", "progress", "items"):
        db.ex(f"DELETE FROM {t}")


def _sound(f):
    """Checksum and time of every packet of all tracks."""
    out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-map", "0", "-c", "copy", "-f", "framemd5", "-"], capture_output=True, check=True).stdout
    lines = [x for x in out.splitlines() if not x.startswith(b"#")]
    assert len(lines) > 50
    return lines


def _tags(f):
    return [(t["properties"].get("language"), t["properties"].get("language_ietf"), t["properties"].get("track_name"))
            for t in langfix._tracks(str(f)) if t["type"] == "audio"]


@pytest.fixture
def film(tmp_path):
    f = tmp_path / "Beispielfilm (2020).mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=d=2:s=64x64", "-f", "lavfi", "-i", "sine=d=2", "-f", "lavfi", "-i", "sine=300:d=2",
                    "-map", "0", "-map", "1", "-map", "2", "-metadata:s:a:0", "language=ger", "-metadata:s:a:0", "title=Deutsch AC3",
                    "-metadata:s:a:1", "language=eng", str(f)], check=True)
    os.utime(f, (time.time() - 5000,) * 2)
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'movie', ?, 0)", (f"F{time.time_ns()}", str(tmp_path)))

    def scan():
        scanner._upsert_file_item(lib, "movie", None, "Beispielfilm", 2020, f)
        return db.q1("SELECT * FROM items WHERE path = ?", (str(f),))
    it = scan()
    for idx, tag, res in ((1, "ger", {"state": "wrong", "lang": "eng", "p": 0.9, "n": 15}), (2, "eng", {"state": "ok"})):
        langverify.store({"size": it["size"], "mtime": it["mtime"], "index": idx, "path": str(f), "tag": tag}, res)
    db.ex("INSERT INTO segments(item_id, kind, start, end, source, updated_at) VALUES(?, 'intro', 1, 2, 'auto', 0)", (it["id"],))
    return f, scan, it["id"]


def _row():
    return db.q1("SELECT * FROM lang_verify WHERE idx = 1")


def _streams(item):
    return [(s["language"], s.get("lang_tag"), s["title"]) for s in db.item_media_info(item)["streams"] if s["type"] == "audio"]


def test_korrigieren_und_rueckgaengig(film):
    f, scan, item = film
    sound, before = _sound(f), _tags(f)
    assert before[0] == ("ger", None, "Deutsch AC3")
    langfix.write(_row()["id"])
    assert _tags(f) == [("eng", "en", "Englisch AC3"), before[1]] and _sound(f) == sound
    st = os.stat(f)
    it = db.q1("SELECT * FROM items WHERE id = ?", (item,))
    assert (it["size"], it["mtime"]) == (st.st_size, int(st.st_mtime)) and _streams(it) == [("eng", None, "Englisch AC3"), ("eng", None, "")]
    for again in (it, scan()):                               # the next scan takes it for the same file
        assert _streams(again) == _streams(it) and db.q1("SELECT 1 FROM segments WHERE item_id = ?", (item,))
    assert not [j for j in langverify.jobs() if j["item"] == item]  # nothing is checked again
    langverify.request(it)
    assert not [j for j in langverify.jobs() if j["item"] == item and j["index"] == 1]
    o = langverify.overview()
    assert o["totals"]["wrong"] == 0 and [(w["state"], w["tag"], w["mkv"]) for w in o["wrong"]] == [("fixed", "ger", 1)]
    langfix.write(_row()["id"], undo=True)
    assert _tags(f) == before and _sound(f) == sound and _row()["state"] == "wrong"
    assert _streams(scan())[0] == ("eng", "ger", "Deutsch AC3") and db.q1("SELECT 1 FROM segments WHERE item_id = ?", (item,))


def test_abgelehnt_laesst_datei_unveraendert(film, monkeypatch):
    f, _, item = film
    raw, row = f.read_bytes(), _row()["id"]
    user = db.ex("INSERT INTO users(username, password_hash, is_admin, created_at) VALUES(?, 'x', 1, 0)", (f"u{time.time_ns()}",))
    db.ex("INSERT INTO progress(user_id, item_id, position, updated_at) VALUES(?, ?, 5, ?)", (user, item, int(time.time())))
    with pytest.raises(langfix.Refused, match="angesehen"):
        langfix.write(row)
    db.ex("DELETE FROM progress")
    with monkeypatch.context() as m:
        real = os.access
        m.setattr(langfix.os, "access", lambda p, mode, **k: str(p) != str(f) and real(p, mode, **k))
        with pytest.raises(langfix.Refused, match="nicht schreiben"):
            langfix.write(row)
    os.link(f, f.parent / "link.bin")
    with pytest.raises(langfix.Refused, match="Hardlink"):
        langfix.write(row)
    with pytest.raises(langfix.Refused, match="nicht mehr aktuell"):
        langfix.write(row, undo=True)
    assert f.read_bytes() == raw
    os.utime(f)                                              # replaced since the last scan
    with pytest.raises(langfix.Refused, match="inzwischen geändert"):
        langfix.write(row, links=True)
    assert f.read_bytes() == raw


def test_nur_mkv_und_nur_admins(film):
    f, _, item = film
    row = _row()["id"]
    c = TestClient(app)
    assert c.get(f"/api/admin/langdetect/fix/{row}").status_code == 401 and c.post(f"/api/admin/langdetect/fix/{row}", json={}).status_code == 401
    app.dependency_overrides[auth.admin_user] = lambda: {"id": 1, "is_admin": 1}
    try:
        p = c.get(f"/api/admin/langdetect/fix/{row}").json()
        assert p["now"]["language"] == "ger" and p["want"]["language"] == "eng" and "row" not in p
        db.ex("UPDATE items SET path = ? WHERE id = ?", (str(f)[:-3] + "mp4", item))
        r = c.get(f"/api/admin/langdetect/fix/{row}")
        assert r.status_code == 409 and "MKV" in r.json()["detail"]
    finally:
        app.dependency_overrides.clear()


def test_spurname():
    n = langfix.new_name
    assert n("German DTS 5.1", "de", "en") == "English DTS 5.1" and n("Deutsch", "de", "en") == "Englisch"
    assert n("Surround 5.1", "de", "en") == "Surround 5.1" and n("Deutsch / Englisch", "de", "en") == "Deutsch / Englisch" and n(None, "de", "en") is None
