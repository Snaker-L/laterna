"""Own folder for the offline copies (setting offline_dir): only the offline profiles go there, each folder has its
own free-space brake, the folder is checked when it is saved, empty = exactly as before."""
import os
import sys
import tempfile
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import db, optimize, serverconf  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()


@pytest.fixture
def dirs(tmp_path):
    opt, off = tmp_path / "optimiert", tmp_path / "offline"
    serverconf.set_values({"optimize_dir": str(opt), "offline_dir": "", "offline_min_free_gb": 0, "optimize_min_free_gb": 1})
    db.ex("DELETE FROM optimized")
    yield opt, off
    serverconf.set_values({"offline_dir": ""})
    db.ex("DELETE FROM optimized")


def _queue(item_id, profile, t):
    db.ex("INSERT INTO optimized(item_id, profile, status, created_at) VALUES(?,?, 'queued', ?)", (item_id, profile, t))


def test_empty_means_as_before(dirs):
    opt, _ = dirs
    for p in ("mobile", "tv", "original", "offline720", "offline1080", None):
        assert optimize.out_dir(p) == opt
    assert optimize.all_out_dirs() == [opt]
    assert optimize.space_status("offline720")["dir"] == str(opt)


def test_only_offline_profiles_use_the_own_folder(dirs):
    opt, off = dirs
    serverconf.set_values({"offline_dir": str(off)})
    assert off.is_dir()  # created (and tested with a file) when saved
    assert not list(off.iterdir())  # the test file is gone again
    assert optimize.out_dir("offline720") == off and optimize.out_dir("offline1080") == off
    for p in ("mobile", "tv", "original", None):
        assert optimize.out_dir(p) == opt
    assert optimize.all_out_dirs() == [opt, off]


def test_refused_folders(dirs, tmp_path):
    lib = tmp_path / "Filme"
    lib.mkdir()
    lid = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'movie', ?, ?)", (f"Filme {tmp_path.name}", str(lib), int(time.time())))
    db.ex("INSERT INTO library_folders (library_id, path) VALUES (?, ?)", (lid, str(lib)))
    with pytest.raises(ValueError, match="Mediathek-Ordner"):
        serverconf.set_values({"offline_dir": str(lib / "offline"), "optimize_min_free_gb": 7})
    assert serverconf.get("optimize_min_free_gb") == 1  # a refused folder saves nothing of the form
    with pytest.raises(ValueError, match="vollständigen Pfad"):
        serverconf.set_values({"offline_dir": "relativ/ordner"})
    if os.name == "posix" and os.geteuid() != 0:
        ro = tmp_path / "nur-lesen"
        ro.mkdir()
        ro.chmod(0o555)
        with pytest.raises(ValueError, match="nicht schreiben|nicht anlegen"):
            serverconf.set_values({"offline_dir": str(ro / "x")})
    assert serverconf.get("offline_dir") == ""


def test_full_offline_folder_does_not_stop_the_rest(dirs, monkeypatch):
    opt, off = dirs
    serverconf.set_values({"offline_dir": str(off)})
    monkeypatch.setattr(optimize, "free_gb", lambda p=None: 0.0 if p == off else 500.0)
    _queue(1, "offline720", 100)  # older, but its folder is full
    _queue(2, "tv", 200)
    row = optimize._claim()
    assert row["profile"] == "tv"
    assert optimize._claim() is None  # only the offline copy is left: it waits


def test_full_normal_folder_does_not_stop_offline(dirs, monkeypatch):
    opt, off = dirs
    serverconf.set_values({"offline_dir": str(off)})
    monkeypatch.setattr(optimize, "free_gb", lambda p=None: 0.0 if p == opt else 500.0)
    _queue(3, "tv", 100)
    _queue(4, "offline1080", 200)
    assert optimize._claim()["profile"] == "offline1080"
    assert optimize._claim() is None


def test_without_own_folder_one_brake_for_all(dirs, monkeypatch):
    monkeypatch.setattr(optimize, "free_gb", lambda p=None: 0.0)
    _queue(5, "offline720", 100)
    assert optimize._claim() is None
    monkeypatch.setattr(optimize, "free_gb", lambda p=None: 500.0)
    assert optimize._claim()["profile"] == "offline720"


def test_own_minimum_for_the_offline_folder(dirs):
    _, off = dirs
    serverconf.set_values({"offline_dir": str(off), "offline_min_free_gb": 50, "optimize_min_free_gb": 5})
    assert optimize.min_free_gb("offline720") == 50 and optimize.min_free_gb("tv") == 5
    serverconf.set_values({"offline_min_free_gb": 0})
    assert optimize.min_free_gb("offline720") == 5


def _copy(item_id, profile, d, data=b"x" * 2048):
    d.mkdir(parents=True, exist_ok=True)
    p = d / f"{item_id}-{profile}.mp4"
    p.write_bytes(data)
    db.ex("INSERT OR IGNORE INTO items(id, library_id, type, title, sort_title, added_at, updated_at) VALUES(?, ?, 'movie', ?, ?, 0, 0)",
          (item_id, _lib(), f"Film {item_id}", f"film {item_id}"))
    oid = db.ex("INSERT INTO optimized(item_id, profile, status, path, size, created_at, finished_at) VALUES(?,?, 'done', ?, ?, 0, 0)",
                (item_id, profile, str(p), len(data)))
    return oid, p


def _lib():
    r = db.q1("SELECT id FROM libraries WHERE name = 'Offline-Test'")
    return r["id"] if r else db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES ('Offline-Test', 'movie', '/nirgends', 0)")


def _wait_move():
    for _ in range(200):
        if not optimize.move_offline_status()["running"]:
            return
        time.sleep(0.05)
    raise AssertionError("Verschieben hängt")


def test_moving_existing_copies_into_the_new_folder(dirs):
    opt, off = dirs
    a, pa = _copy(9001, "offline720", opt)
    b, pb = _copy(9002, "offline1080", opt)
    t, pt = _copy(9003, "tv", opt)  # no offline copy: never moved
    serverconf.set_values({"offline_dir": str(off)})
    st = optimize.move_offline_status()
    assert st["elsewhere"] == 2 and st["elsewhere_size"] == 4096
    optimize.move_offline_start()
    _wait_move()
    st = optimize.move_offline_status()
    assert st["done"] == 2 and st["failed"] == 0 and st["elsewhere"] == 0
    for oid, p in ((a, pa), (b, pb)):
        new = off / p.name
        assert new.exists() and not p.exists()
        assert db.q1("SELECT path FROM optimized WHERE id = ?", (oid,))["path"] == str(new)
    assert pt.exists() and db.q1("SELECT path FROM optimized WHERE id = ?", (t,))["path"] == str(pt)
    assert not list(off.glob("*.part.mp4"))
    with pytest.raises(ValueError, match="schon im aktuellen Ordner"):
        optimize.move_offline_start()


def test_moving_refused_without_room(dirs, monkeypatch):
    opt, off = dirs
    _copy(9011, "offline720", opt, b"x" * 4096)
    serverconf.set_values({"offline_dir": str(off)})
    monkeypatch.setattr(optimize, "_same_drive", lambda path, target: False)  # as on another drive (NAS)
    monkeypatch.setattr(optimize, "free_gb", lambda p=None: 1.0)
    with pytest.raises(ValueError, match="Zu wenig Platz"):
        optimize.move_offline_start()


def test_copy_deleted_while_moving_is_not_brought_back(dirs, monkeypatch):
    opt, off = dirs
    oid, p = _copy(9021, "offline720", opt)
    serverconf.set_values({"offline_dir": str(off)})
    row = optimize.offline_elsewhere()[0]
    optimize.remove(oid)  # the admin deletes it while the move is under way
    p.write_bytes(b"y" * 10)  # (the file of the row that was read before)
    optimize._move_one(row, off)
    assert not (off / p.name).exists()


def test_moving_to_another_drive_copies_the_file(dirs, monkeypatch):
    opt, off = dirs
    oid, p = _copy(9031, "offline720", opt, b"z" * 5000)
    serverconf.set_values({"offline_dir": str(off)})
    monkeypatch.setattr(optimize, "_same_drive", lambda path, target: False)  # as on a NAS share: copy instead of link
    optimize.move_offline_start()
    _wait_move()
    new = off / p.name
    assert new.read_bytes() == b"z" * 5000 and not p.exists()
    assert db.q1("SELECT path FROM optimized WHERE id = ?", (oid,))["path"] == str(new)


def test_retry_puts_only_failed_copies_back_into_the_queue(dirs):
    opt, _ = dirs
    ok, _p = _copy(9041, "offline720", opt)
    bad = db.ex("INSERT INTO optimized(item_id, profile, status, error, created_at) VALUES(9041, 'offline1080', 'error', 'kaputt', 0)")
    assert optimize.retry([ok, bad, 999999]) == 1
    assert dict(db.q1("SELECT status, error, progress FROM optimized WHERE id = ?", (bad,))) == {"status": "queued", "error": None, "progress": 0}
    assert db.q1("SELECT status FROM optimized WHERE id = ?", (ok,))["status"] == "done"  # a finished copy is not made again


def test_moving_optimized_versions_after_the_folder_changed(dirs, tmp_path):
    opt, off = dirs
    t, pt = _copy(9051, "tv", opt)
    o, po = _copy(9052, "offline720", opt)  # no own offline folder: goes along with the optimised versions
    neu = tmp_path / "neu"
    serverconf.set_values({"optimize_dir": str(neu)})
    st = optimize.move_status()
    assert st["optimized"]["elsewhere"] == 1 and st["offline"]["elsewhere"] == 1 and st["optimized"]["target"] == str(neu)
    optimize.move_start("optimized")
    _wait_move()
    assert (neu / pt.name).exists() and not pt.exists() and po.exists()  # only the optimised versions
    assert db.q1("SELECT path FROM optimized WHERE id = ?", (t,))["path"] == str(neu / pt.name)
    optimize.move_start()  # both: the rest (the offline copy) follows
    _wait_move()
    assert (neu / po.name).exists() and optimize.move_status()["offline"]["elsewhere"] == 0
