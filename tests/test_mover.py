"""Moving films and shows to another NAS (app/mover.py): folder structure, Laterna's paths, Sonarr/Radarr."""
import json
import os
import sys
import tempfile
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import db, mover, services  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()


def _w(p, data=b"x" * 1000):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as f:
        f.write(data)
    return p


@pytest.fixture
def world(tmp_path, monkeypatch):
    """NAS A (source, library folder) and NAS B (target, not yet in the library); no Sonarr/Radarr."""
    a, b = tmp_path / "nas1" / "Filme", tmp_path / "nas2" / "Filme"
    a.mkdir(parents=True)
    b.mkdir(parents=True)
    now = int(time.time())
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'movie', ?, ?)", (f"Filme {tmp_path.name}", str(a), now))
    db.ex("INSERT INTO library_folders (library_id, path) VALUES (?, ?)", (lib, str(a)))
    monkeypatch.setattr(mover, "_arr_maps", lambda: {})

    def item(**k):
        k = {"library_id": lib, "sort_title": k.get("title", ""), "added_at": now, "updated_at": now, **k}
        return db.ex(f"INSERT INTO items ({','.join(k)}) VALUES ({','.join('?' * len(k))})", tuple(k.values()))
    return {"a": str(a), "b": str(b), "lib": lib, "item": item}


def _wait():
    for _ in range(200):
        if not mover.status().get("running"):
            return mover.status()
        time.sleep(0.05)
    raise AssertionError("Verschieben hängt")


def test_movie_folder_keeps_structure(world):
    src = os.path.join(world["a"], "P", "Der Pate (1972)")
    f = _w(os.path.join(src, "Der Pate (1972).mkv"), b"v" * 5000)
    _w(os.path.join(src, "Der Pate (1972).de.srt"), b"s" * 10)
    mid = world["item"](type="movie", title="Der Pate", year=1972, path=f, size=5000)
    db.ex("INSERT INTO progress (user_id, item_id, position, watched, updated_at) VALUES (1, ?, 0, 1, 0)", (mid,)) if db.q1("SELECT 1 FROM users WHERE id = 1") else None

    chk = mover.check([mid], world["b"])
    assert chk["ok"] and chk["total"] == 5010, chk
    mover.start([mid], world["b"])
    st = _wait()
    assert not st["errors"] and len(st["done"]) == 1, st
    dest = os.path.join(world["b"], "P", "Der Pate (1972)")
    assert os.path.isfile(os.path.join(dest, "Der Pate (1972).mkv")) and os.path.isfile(os.path.join(dest, "Der Pate (1972).de.srt"))
    assert not os.path.exists(src)  # original gone
    assert db.q1("SELECT path FROM items WHERE id = ?", (mid,))["path"] == os.path.join(dest, "Der Pate (1972).mkv")  # same item, new path
    assert db.q1("SELECT 1 FROM library_folders WHERE library_id = ? AND path = ?", (world["lib"], world["b"]))  # target joined the library
    assert not [n for n in os.listdir(os.path.join(world["b"], "P")) if n.startswith(".laterna")]  # no temp folders left


def test_movie_without_own_folder_moves_its_files(world):
    f = _w(os.path.join(world["a"], "Alien (1979).mkv"))
    _w(os.path.join(world["a"], "Alien (1979).nfo"), b"n")
    other = _w(os.path.join(world["a"], "Aliens (1986).mkv"))
    mid = world["item"](type="movie", title="Alien", year=1979, path=f)
    world["item"](type="movie", title="Aliens", year=1986, path=other)
    mover.start([mid], world["b"])
    st = _wait()
    assert not st["errors"], st
    assert sorted(os.listdir(world["b"])) == ["Alien (1979).mkv", "Alien (1979).nfo"]
    assert os.path.isfile(other)  # the neighbour stays


def test_show_moves_with_seasons_and_episodes(world):
    sf = os.path.join(world["a"], "Bluey")
    e1 = _w(os.path.join(sf, "Season 01", "Bluey - S01E01.mkv"))
    sid = world["item"](type="show", title="Bluey", folder=sf)
    se = world["item"](type="season", title="Staffel 1", parent_id=sid, season_number=1, folder=os.path.join(sf, "Season 01"))
    eid = world["item"](type="episode", title="Magische Xylophon", parent_id=se, season_number=1, episode_number=1, path=e1)
    mover.start([sid], world["b"])
    st = _wait()
    assert not st["errors"], st
    nf = os.path.join(world["b"], "Bluey")
    assert db.q1("SELECT folder FROM items WHERE id = ?", (sid,))["folder"] == nf
    assert db.q1("SELECT folder FROM items WHERE id = ?", (se,))["folder"] == os.path.join(nf, "Season 01")
    assert db.q1("SELECT path FROM items WHERE id = ?", (eid,))["path"] == os.path.join(nf, "Season 01", "Bluey - S01E01.mkv")


def test_check_blocks_existing_target_and_read_only_target(world, monkeypatch):
    f = _w(os.path.join(world["a"], "Heat (1995)", "Heat (1995).mkv"))
    mid = world["item"](type="movie", title="Heat", year=1995, path=f)
    os.makedirs(os.path.join(world["b"], "Heat (1995)"))
    chk = mover.check([mid], world["b"])
    assert not chk["ok"] and chk["units"][0]["problem"] == "am Ziel gibt es diesen Ordner schon"
    monkeypatch.setattr(mover, "_probe_write", lambda t: False)
    chk = mover.check([mid], world["b"])
    assert not chk["ok"] and "nur lesen" in chk["problems"][0]


def test_failed_copy_leaves_original(world, monkeypatch):
    src = os.path.join(world["a"], "Ran (1985)")
    f = _w(os.path.join(src, "Ran (1985).mkv"))
    mid = world["item"](type="movie", title="Ran", year=1985, path=f)

    def boom(s, d):
        raise OSError("NAS weg")
    monkeypatch.setattr(mover, "_copy_file", boom)
    mover.start([mid], world["b"])
    st = _wait()
    assert st["errors"] and "NAS weg" in st["errors"][0]["error"]
    assert os.path.isfile(f) and db.q1("SELECT path FROM items WHERE id = ?", (mid,))["path"] == f
    assert not os.path.exists(os.path.join(world["b"], "Ran (1985)")) and not [n for n in os.listdir(world["b"]) if n.startswith(".laterna")]


# ---------------------------------------------------------------- Sonarr/Radarr

class FakeRadarr:
    """Radarr in its own container: sees NAS B as /archiv/Filme (Laterna: <tmp>/archiv/Filme)."""

    def __init__(self, laterna_b, rid=7):
        self.b, self.rid = laterna_b, rid
        self.svc = {"id": "r1", "type": "radarr", "name": "Radarr", "url": "http://radarr", "api_key": "k"}
        self.movie = {"id": rid, "title": "Heat", "path": "/data/Filme/Heat (1995)"}
        self.roots = [{"path": "/data/Filme"}]
        self.calls = []

    def _fs(self, path):  # Radarr's view: / -> data, archiv; /archiv -> Filme; /archiv/Filme = Laterna's b
        path = path.rstrip("/") or "/"
        tree = {"/": ["data", "archiv", "proc"], "/data": ["Filme"], "/data/Filme": [], "/archiv": ["Filme"]}
        if path == "/archiv/Filme":
            return {"directories": [], "files": [{"name": n} for n in os.listdir(self.b)]}
        return {"directories": [{"name": n, "path": (path.rstrip("/") + "/" + n)} for n in tree.get(path, [])], "files": []}

    def get_json(self, svc, path, timeout=30):
        if path.startswith("/api/v3/rootfolder"):
            return self.roots
        if path.startswith("/api/v3/filesystem"):
            from urllib.parse import parse_qs, urlparse
            return self._fs(parse_qs(urlparse(path).query)["path"][0])
        if path == f"/api/v3/movie/{self.rid}":
            return dict(self.movie)
        raise AssertionError(path)

    def send_json(self, svc, method, path, body=None, timeout=60):
        self.calls.append((method, path, json.loads(json.dumps(body))))
        if method == "POST" and path == "/api/v3/rootfolder":
            self.roots.append({"path": body["path"]})
        if method == "PUT":
            self.movie = body


def test_arr_locate_finds_target_under_other_path(world, monkeypatch):
    r = FakeRadarr(world["b"])
    monkeypatch.setattr(services, "get_json", r.get_json)
    assert mover.arr_locate(r.svc, world["b"]) == "/archiv/Filme"
    assert not os.listdir(world["b"])  # marker removed again


def test_managed_movie_path_updated_in_radarr_and_root_folder_created(world, monkeypatch):
    src = os.path.join(world["a"], "Heat (1995)")
    f = _w(os.path.join(src, "Heat (1995).mkv"))
    mid = world["item"](type="movie", title="Heat", year=1995, path=f)
    r = FakeRadarr(world["b"])
    monkeypatch.setattr(services, "get_json", r.get_json)
    monkeypatch.setattr(services, "send_json", r.send_json)
    monkeypatch.setattr(services, "all_", lambda: [r.svc])
    monkeypatch.setattr(mover, "_arr_maps", lambda: {"movies": {"heat1995": {**r.movie, "_svc": r.svc}}})
    chk = mover.check([mid], world["b"])
    assert chk["ok"] and chk["arr"][0]["path"] == "/archiv/Filme" and not chk["arr"][0]["root_exists"]
    mover.start([mid], world["b"])
    st = _wait()
    assert not st["errors"], st
    methods = [(m, p) for m, p, _ in r.calls]
    assert ("POST", "/api/v3/rootfolder") in methods  # Stammordner angelegt
    assert ("PUT", "/api/v3/movie/7?moveFiles=false") in methods  # Radarr verschiebt nicht selbst
    assert r.movie["path"] == "/archiv/Filme/Heat (1995)"
    assert any(p == "/api/v3/command" and b["name"] == "RescanMovie" for m, p, b in r.calls)


def test_managed_movie_blocked_when_radarr_does_not_see_target(world, monkeypatch):
    f = _w(os.path.join(world["a"], "Ronin (1998)", "Ronin (1998).mkv"))
    mid = world["item"](type="movie", title="Ronin", year=1998, path=f)
    r = FakeRadarr(world["b"])
    r._fs = lambda path: {"directories": [], "files": []}  # NAS B not mounted in Radarr's container
    monkeypatch.setattr(services, "get_json", r.get_json)
    monkeypatch.setattr(mover, "_arr_maps", lambda: {"movies": {"ronin1998": {**r.movie, "_svc": r.svc}}})
    chk = mover.check([mid], world["b"])
    assert not chk["ok"] and "sieht" in chk["units"][0]["problem"] and "Radarr" in chk["units"][0]["problem"]


def test_candidate_list_matches_per_title_units_and_is_fast(world):
    """The list counts films per folder once instead of asking the database per film, and doesn't read the NAS folders;
    what it shows must still be exactly what moving would take (own folder vs. single files)."""
    a = world["a"]
    own = world["item"](type="movie", title="Eigener Ordner", path=_w(os.path.join(a, "Eigener Ordner (2001)", "Eigener Ordner (2001).mkv")))
    loose = [world["item"](type="movie", title=f"Lose {n}", path=_w(os.path.join(a, "Sammlung", f"Lose {n}.mkv"))) for n in (1, 2)]
    nested = [world["item"](type="movie", title=f"Teil {n}", path=_w(os.path.join(a, "Reihe", f"Teil {n}", f"Teil {n}.mkv"))) for n in (1, 2)]
    top = world["item"](type="movie", title="Oben", path=_w(os.path.join(a, "Reihe", "Oben.mkv")))
    root_file = world["item"](type="movie", title="Direkt", path=_w(os.path.join(a, "Direkt.mkv")))
    got = {i["id"]: i["rel"] for i in mover.candidates("movie")["items"]}
    roots = mover._roots()
    for mid in [own, *loose, *nested, top, root_file]:
        row = db.q1("SELECT id, library_id, type, title, year, path, folder, size FROM items WHERE id = ?", (mid,))
        assert got[mid] == mover._unit(row, roots, {})["rel"], row["title"]
    assert got[own] == "Eigener Ordner (2001)" and got[loose[0]] == os.path.join("Sammlung", "Lose 1.mkv")
    assert got[nested[0]] == os.path.join("Reihe", "Teil 1") and got[top] == os.path.join("Reihe", "Oben.mkv")

    for n in range(3000):  # a big collection: films lying in their own folders that don't exist on disk
        world["item"](type="movie", title=f"Film {n}", path=os.path.join(a, f"Film {n} (2000)", f"Film {n} (2000).mkv"))
    t = time.time()
    items = mover.candidates("movie")["items"]
    assert len(items) >= 3000 and time.time() - t < 2, time.time() - t


def test_candidate_list_does_not_wait_for_hanging_mount_or_arr(world, monkeypatch):
    """A NAS mount that doesn't answer (free space hangs) or a Sonarr/Radarr that doesn't answer must not keep the
    dialog at "Lade…": the list comes back, that target can't be chosen and the "managed" badges are missing."""
    world["item"](type="movie", title="Ein Film", path=_w(os.path.join(world["a"], "Ein Film (2010)", "Ein Film (2010).mkv")))
    real = mover._target_info
    monkeypatch.setattr(mover, "_target_info", lambda p: time.sleep(30) if p == world["a"] else real(p))
    monkeypatch.setattr(mover, "_arr_maps", lambda: time.sleep(30))
    monkeypatch.setattr(mover.arr, "_cache", {"at": 0.0})
    monkeypatch.setattr(mover, "MOUNT_WAIT", 0.5)
    monkeypatch.setattr(mover, "ARR_WAIT", 0.5)
    t = time.time()
    got = mover.candidates("movie")
    assert time.time() - t < 3
    assert any(i["title"] == "Ein Film" and i["managed"] is None for i in got["items"])
    tgt = next(x for x in got["targets"] if x["path"] == world["a"])
    assert tgt["writable"] is False and tgt["error"] == "antwortet nicht"
