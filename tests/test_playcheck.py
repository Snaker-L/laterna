"""Abspiel-Check: unterscheidet abgeschnittene Dateien, ein zu früh endendes Bild, ein paar Sekunden ohne Bild am Schluss und
Fehlalarme beim Springen; „Erneut prüfen“ läuft im Hintergrund und meldet, was herauskam."""
import os
import shutil
import subprocess
import sys
import tempfile
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import db, ffmpeg, playcheck  # noqa: E402

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg fehlt")


@pytest.fixture(autouse=True)
def _db():
    db.init()


def _make(path, video, audio, *extra):
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc=d={video}:s=128x72:r=3", "-f", "lavfi", "-i", f"sine=d={audio}",
                    "-c:v", "libx264", "-preset", "ultrafast", "-g", "15", "-c:a", "aac", "-b:a", "24k", *extra, str(path)], check=True)
    return str(path)


def _check(f):
    return playcheck.deep_check(f, ffmpeg.probe(f)["duration"])


def test_ende_von_bild_und_ton(tmp_path):
    assert _check(_make(tmp_path / "gut.mkv", 200, 200)) is None
    assert _check(_make(tmp_path / "kurz.mkv", 195, 200)) is None            # ein paar Sekunden sind normal
    kind, at, msg = playcheck.classify(_check(_make(tmp_path / "abspann.mkv", 170, 200)))
    assert kind == "tail" and 155 <= at <= 162 and "30 Sekunden" in msg and playcheck.explain(kind, msg) == msg
    kind, at, msg = playcheck.classify(_check(_make(tmp_path / "bild.mkv", 100, 250)))
    assert kind == "damaged" and "Das Bild endet bei 0:01:" in msg and "0:04:" in msg and 85 <= at <= 92


def test_abgeschnitten(tmp_path):
    f = _make(tmp_path / "ganz.mkv", 300, 300)
    with open(f, "r+b") as h:                                                # Download bricht ab: der Kopf nennt die volle Laufzeit
        h.truncate(int(os.path.getsize(f) * 0.6))
    kind, _at, msg = playcheck.classify(playcheck.deep_check(f, 300))
    assert kind == "damaged" and "Bild und Ton enden bei" in msg
    with open(f, "ab") as h:                                                 # volle Größe, aber der Rest ist Datenmüll
        h.write(os.urandom(os.path.getsize(f) // 2))
    kind, _at, msg = playcheck.classify(playcheck.deep_check(f, 300))
    assert kind == "damaged" and "enden bei" in msg


def test_wirklich_kaputtes_bild_am_ende(tmp_path):
    f = _make(tmp_path / "kaputt.mkv", 200, 200)
    size = os.path.getsize(f)
    with open(f, "r+b") as h:
        for pos in range(int(size * 0.88), int(size * 0.97), 200):
            h.seek(pos)
            h.write(os.urandom(30))
    assert playcheck.classify(_check(f))[0] == "damaged"


def test_unlesbare_bilddaten_nur_am_schluss(monkeypatch, tmp_path):
    f = _make(tmp_path / "schluss.mkv", 200, 200)

    def decode(path, start, length, after=0, seen=None):
        if seen is not None:
            seen.extend(range(start, 170))                                    # ab 170 s kommt kein Bild mehr, Pakete schon
        return None, ["[h264 @ 0x1] Invalid NAL unit size (9 > 2)."] * 20 if start else [], 0
    monkeypatch.setattr(playcheck, "_decode", decode)
    kind, at, msg = playcheck.classify(_check(f))
    assert kind == "tail" and at == 159 and "31 Sekunden" in msg


def test_meldungen_beim_springen_sind_kein_defekt(monkeypatch, tmp_path):
    f = _make(tmp_path / "offen.mkv", 200, 200)
    calls = []

    def decode(path, start, length, after=0, seen=None):
        calls.append((start, after))
        return (None, ["[hevc @ 0x1] Could not find ref with POC 1"] * 20 if start and not after else [], 0)
    monkeypatch.setattr(playcheck, "_decode", decode)
    assert _check(f) is None and len(calls) == 3 and calls[2][1] == playcheck.SETTLE


def test_ersetzte_datei_wird_neu_eingelesen(monkeypatch, tmp_path):
    db.init()
    f = _make(tmp_path / "Beispielfilm (2020).mkv", 70, 70, "-c:a", "pcm_s16le")
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'movie', ?, 0)", (f"E{time.time_ns()}", str(tmp_path)))
    i = db.ex("""INSERT INTO items(library_id, type, title, sort_title, path, size, mtime, duration, media_info, added_at, updated_at)
                 VALUES(?, 'movie', 'Beispielfilm', 'b', ?, 5, 1, 9000, '{"streams":[{"type":"video","codec":"h264"},{"type":"audio","codec":"aac"}]}', 0, 0)""", (lib, f))
    assert playcheck.recheck(i)["ok"]                                         # mit der alten Laufzeit (2,5 h) wäre sie „abgeschnitten“
    assert 69 < db.q1("SELECT duration FROM items WHERE id = ?", (i,))["duration"] < 72


def test_erneut_pruefen_im_hintergrund(monkeypatch):
    db.init()
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'movie', '/x', 0)", (f"F{time.time_ns()}",))
    ids = [db.ex("""INSERT INTO items(library_id, type, title, sort_title, path, size, mtime, duration, media_info, added_at, updated_at)
                    VALUES(?, 'movie', ?, 'b', ?, 9999999, 1, 1000, '{"streams":[{"type":"video","codec":"h264"},{"type":"audio","codec":"aac"}]}', 0, 0)""",
                 (lib, f"Beispielfilm {n}", f"/x/{time.time_ns()}{n}.mkv")) for n in (1, 2)]
    for i in ids:
        db.ex("INSERT INTO playcheck(item_id, problem, size, mtime, checked_at) VALUES(?, '[at=980] [h264 @ 0x1] Invalid NAL unit size', 9999999, 1, 5)", (i,))
    assert set(ids) <= playcheck._stale_harmless()                            # Befund der alten Prüfung: wird neu angesehen
    seen = []

    def deep(path, duration):
        seen.append(playcheck.rechecks())
        return None if len(seen) == 1 else "[tail at=950] Die letzten 30 Sekunden haben kein Bild, der Ton läuft weiter."
    monkeypatch.setattr(playcheck, "deep_check", deep)
    playcheck._re_busy[0] = True                                              # beide warten, bevor die erste beginnt
    for i in ids:
        playcheck.recheck_async(i)
    playcheck._run_rechecks()
    assert [seen[0][i]["state"] for i in ids] == ["running", "waiting"] and len(seen) == 2
    rep = {r["id"]: r for r in playcheck.report()["items"]}
    assert ids[0] not in rep and playcheck.rechecks()[ids[0]]["ok"]
    assert [p["kind"] for p in rep[ids[1]]["problems"]] == ["tail"] and rep[ids[1]]["checked_at"] > 5 and "Ende ohne Bild" in playcheck.rechecks()[ids[1]]["message"]
    assert ids[1] not in playcheck._stale_harmless()
