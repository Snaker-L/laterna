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
