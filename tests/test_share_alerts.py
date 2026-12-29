"""Admin notice for network shares: a share with an error (mount failed, connection lost) is listed, one the admin
disconnected by hand (no error) is not; a wrong password is recognised, so it is retried only rarely."""
import os
import sys
import tempfile
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import db, shares  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()


def _share(name, err):
    sid = db.ex("""INSERT INTO shares(name, slug, type, host, share, read_only, enabled, created_at, last_error)
                   VALUES(?, ?, 'smb', 'nas.example', 'medien', 1, 1, ?, ?)""", (name, f"{name.lower()}{time.time_ns()}", int(time.time()), err))
    return sid


def test_nur_freigaben_mit_fehler_werden_gemeldet():
    bad = _share("Kaputt", "mount fehlgeschlagen (rc=32): mount error(13): Permission denied (Benutzername/Passwort oder Freigabename prüfen)")
    lost = _share("Weg", shares.LOST)
    manual = _share("VonHand", None)
    got = {p["id"]: p for p in shares.problems()}
    assert bad in got and got[bad]["auth"] is True
    assert lost in got and got[lost]["auth"] is False
    assert manual not in got


def test_fehler_nur_einmal_als_ereignis(monkeypatch):
    from app import events
    seen = []
    monkeypatch.setattr(events, "record", lambda kind, text: seen.append(text))
    sid = _share("Doppelt", None)
    shares._set_error(sid, "Host nicht erreichbar")
    shares._set_error(sid, "Host nicht erreichbar")  # the watchdog tries again: no second event
    assert len(seen) == 1


def test_pfade_auf_getrennter_freigabe_sind_gesperrt():
    sid = _share("Gesperrt", "Host nicht erreichbar")
    mp = str(shares.mount_point(shares.get(sid)))
    assert shares.blocked_by(mp + "/Serien/x.mkv") == "Gesperrt"
    assert shares.blocked_by(mp + "x/y.mkv") is None  # only that folder, not one with a longer name
    assert shares.blocked_by("/medien/anderswo.mkv") is None
    shares._set_error(sid, None)
    assert shares.blocked_by(mp + "/Serien/x.mkv") is None
