"""Intro/credits detection: a file that cannot be read (share not mounted) must not be marked "analysed, nothing found" -
the episode stays open and is tried again. Old marks of that kind (no fingerprint behind them) are reopened. An episode
alone in its season is not counted as open: there is nothing to compare it with."""
import os
import sys
import tempfile
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import db, segments  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()


def _show(episodes_per_season):
    now = int(time.time())
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'tv', ?, ?)", (f"Serien {now}", f"/nirgends/{time.time_ns()}", now))
    sh = db.ex("INSERT INTO items(library_id, type, title, sort_title, added_at, updated_at) VALUES(?, 'show', 'Beispielserie', 'Beispielserie', ?, ?)", (lib, now, now))
    eps = []
    for sn, count in enumerate(episodes_per_season, 1):
        se = db.ex("INSERT INTO items(library_id, type, parent_id, title, sort_title, season_number, added_at, updated_at) VALUES(?, 'season', ?, ?, ?, ?, ?, ?)",
                   (lib, sh, f"Staffel {sn}", f"Staffel {sn}", sn, now, now))
        for en in range(1, count + 1):
            eps.append(db.ex("""INSERT INTO items(library_id, type, parent_id, title, sort_title, season_number, episode_number, path, duration, added_at, updated_at)
                                VALUES(?, 'episode', ?, 'Folge', 'Folge', ?, ?, ?, 1500, ?, ?)""",
                             (lib, se, sn, en, f"/nirgends/{time.time_ns()}/s{sn}e{en}.mkv", now, now)))
    return sh, eps


def test_nicht_lesbare_dateien_bleiben_offen(monkeypatch):
    sh, eps = _show([3])
    called = []
    monkeypatch.setattr(segments, "fingerprint", lambda *a, **k: called.append(a) or [])
    segments.detect_show(sh)
    assert not called  # files do not exist: ffmpeg is not even started
    assert not db.q(f"SELECT 1 FROM segments WHERE item_id IN ({','.join('?' * len(eps))})", eps)
    assert sh in {r["id"] for r in segments.pending_shows()}


def test_alte_markierung_ohne_fingerabdruck_wird_wieder_offen():
    sh, eps = _show([2])
    segments._save(eps[0], "no_intro", None, None)
    segments._save(eps[1], "no_intro", None, None)
    db.ex("INSERT INTO fingerprints(item_id, part, length, data) VALUES(?, 'intro:ger', 600, ?)", (eps[1], b"\0\0\0\0"))
    assert segments.reopen_unread() >= 1
    assert not db.q1("SELECT 1 FROM segments WHERE item_id = ? AND kind = 'no_intro'", (eps[0],))
    assert db.q1("SELECT 1 FROM segments WHERE item_id = ? AND kind = 'no_intro'", (eps[1],))  # was really compared


def test_einzelne_folge_zaehlt_nicht_als_offen():
    sh, eps = _show([1, 2])
    row = next(r for r in segments.overview()["shows"] if r["id"] == sh)
    assert row["episodes"] == 3 and row["single"] == 1 and row["open"] == 2


def test_unterbrochene_erkennung_wird_fortgesetzt(monkeypatch):
    import json
    sh1, _ = _show([2])
    sh2, _ = _show([2])
    db.set_setting(segments.RESUME_KEY, json.dumps({"ids": [sh1, sh2], "force": True}))  # left by a restart
    started = []
    monkeypatch.setattr(segments, "detect_async", lambda **k: started.append(k) or True)
    segments.resume()
    assert started == [{"show_ids": [sh1, sh2], "force": True}]
    db.set_setting(segments.RESUME_KEY, "kaputt")
    segments.resume()  # unreadable: forgotten, nothing started
    assert len(started) == 1 and not db.get_setting(segments.RESUME_KEY)


def test_fertige_erkennung_hinterlaesst_nichts(monkeypatch):
    sh, _ = _show([2])
    monkeypatch.setattr(segments, "fingerprint", lambda *a, **k: [])
    monkeypatch.setattr(segments.threading, "Thread", lambda target, **k: type("T", (), {"start": lambda self: target()})())
    segments.detect_async(show_id=sh, force=True)
    assert not db.get_setting(segments.RESUME_KEY)


def _wait(show, ticket):
    end = time.time() + 5
    while time.time() < end:
        r = segments.result(show, ticket)
        if r:
            return r
        time.sleep(0.01)
    raise AssertionError("kein Ergebnis")


def test_neu_erkennen_meldet_ergebnis_und_geht_nicht_verloren(monkeypatch):
    """"Neu erkennen" says what came out, and a click while another detection runs is done too (it was dropped)."""
    import threading
    a, eps = _show([2])
    b, _ = _show([2])
    hold, started, seen = threading.Event(), threading.Event(), []

    def detect(show, force=False):
        seen.append((show, force))
        if not force:                                        # the run after a scan, still busy
            started.set()
            hold.wait(5)
        elif show == a:
            segments._save(eps[0], "intro", 10.0, 40.0)
        return {"episodes": 2, "unread": 0}
    monkeypatch.setattr(segments, "detect_show", detect)
    segments.detect_async(show_ids=[b])
    assert started.wait(5)
    t = segments.ask(a)
    assert segments.ask(a) == t and segments.overview()["state"]["asked"] == [a] and segments.result(a, t) is None
    hold.set()
    r = _wait(a, t)
    assert r["intro"] == 1 and not r["same"] and not r["error"] and seen == [(b, False), (a, True)]
    t2 = segments.ask(a)
    r = _wait(a, t2)
    assert t2 > t and r["same"] and r["intro"] == 1          # same result: the page says "unverändert"
    monkeypatch.setattr(segments, "detect_show", lambda *x: 1 / 0)
    assert _wait(a, segments.ask(a))["error"]
