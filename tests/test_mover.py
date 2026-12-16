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
    mover._arr_cache.clear()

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


def test_folder_keeps_structure_and_target_joins_library(world):
    src = os.path.join(world["a"], "P", "Der Pate (1972)")
    f = _w(os.path.join(src, "Der Pate (1972).mkv"), b"v" * 5000)
    _w(os.path.join(src, "Der Pate (1972).de.srt"), b"s" * 10)
    os.makedirs(os.path.join(src, "Extras"))  # empty folders move too
    mid = world["item"](type="movie", title="Der Pate", year=1972, path=f, size=5000)
    tgt = os.path.join(world["b"], "P")
    os.makedirs(tgt)

    chk = mover.check([src], tgt)
    assert chk["ok"] and chk["total"] == 5010 and chk["units"][0]["dest"] == os.path.join(tgt, "Der Pate (1972)"), chk
    assert "_u" not in chk["units"][0]  # internal plan (with Sonarr/Radarr API keys) stays on the server
    mover.start([src], tgt)
    st = _wait()
    assert not st["errors"] and len(st["done"]) == 1, st
    dest = os.path.join(tgt, "Der Pate (1972)")
    assert os.path.isfile(os.path.join(dest, "Der Pate (1972).mkv")) and os.path.isfile(os.path.join(dest, "Der Pate (1972).de.srt"))
    assert os.path.isdir(os.path.join(dest, "Extras"))
    assert not os.path.exists(src)  # original gone
    assert db.q1("SELECT path FROM items WHERE id = ?", (mid,))["path"] == os.path.join(dest, "Der Pate (1972).mkv")  # same item, new path
    # the source lay in <Filme>/P, the target is <B>/P: <B> becomes the library folder, not <B>/P
    assert db.q1("SELECT 1 FROM library_folders WHERE library_id = ? AND path = ?", (world["lib"], world["b"]))
    assert not [n for n in os.listdir(tgt) if n.startswith(".laterna")]  # no temp folders left


def test_file_moves_with_its_companion_files_only(world):
    f = _w(os.path.join(world["a"], "Alien (1979).mkv"))
    nfo = _w(os.path.join(world["a"], "Alien (1979).nfo"), b"n")
    other = _w(os.path.join(world["a"], "Aliens (1986).mkv"))
    world["item"](type="movie", title="Alien", year=1979, path=f)
    world["item"](type="movie", title="Aliens", year=1986, path=other)
    chk = mover.check([f, nfo], world["b"])  # marking the .nfo too must not plan it twice
    assert len(chk["units"]) == 1 and "Begleitdatei" in chk["units"][0]["title"], chk
    mover.start([f], world["b"])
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
    mover.start([sf, os.path.join(sf, "Season 01")], world["b"])  # the marked season lies in the marked show: moves with it
    st = _wait()
    assert not st["errors"] and st["count"] == 1, st
    nf = os.path.join(world["b"], "Bluey")
    assert db.q1("SELECT folder FROM items WHERE id = ?", (sid,))["folder"] == nf
    assert db.q1("SELECT folder FROM items WHERE id = ?", (se,))["folder"] == os.path.join(nf, "Season 01")
    assert db.q1("SELECT path FROM items WHERE id = ?", (eid,))["path"] == os.path.join(nf, "Season 01", "Bluey - S01E01.mkv")


def test_check_blocks_existing_read_only_and_nonsense_targets(world, monkeypatch):
    src = os.path.join(world["a"], "Heat (1995)")
    _w(os.path.join(src, "Heat (1995).mkv"))
    os.makedirs(os.path.join(world["b"], "Heat (1995)"))
    chk = mover.check([src], world["b"])
    assert not chk["ok"] and chk["units"][0]["problem"] == "am Ziel gibt es das schon"
    assert mover.check([src], world["a"])["units"][0]["problem"] == "liegt schon dort"
    assert mover.check([world["a"]], src)["units"][0]["problem"] == "das Ziel liegt in diesem Ordner"
    assert not mover.check([src], "/gibts-nicht/auch-nicht")["ok"]
    monkeypatch.setattr(mover, "_probe_write", lambda t: False)
    chk = mover.check([src], world["b"])
    assert not chk["ok"] and "nur lesen" in chk["problems"][0]


def test_failed_copy_leaves_original(world, monkeypatch):
    src = os.path.join(world["a"], "Ran (1985)")
    f = _w(os.path.join(src, "Ran (1985).mkv"))
    mid = world["item"](type="movie", title="Ran", year=1985, path=f)

    def boom(s, d):
        raise OSError("NAS weg")
    monkeypatch.setattr(mover, "_copy_file", boom)
    mover.start([src], world["b"])
    st = _wait()
    assert st["errors"] and "NAS weg" in st["errors"][0]["error"]
    assert os.path.isfile(f) and db.q1("SELECT path FROM items WHERE id = ?", (mid,))["path"] == f
    assert not os.path.exists(os.path.join(world["b"], "Ran (1985)")) and not [n for n in os.listdir(world["b"]) if n.startswith(".laterna")]


def test_library_target_keeps_the_layout_below_the_library_folder(world):
    roots = mover._roots()
    a, b = world["a"], world["b"]
    lib = world["lib"]
    assert mover._library_target(os.path.join(a, "A", "Titel"), os.path.join(b, "A"), lib, roots) == b
    assert mover._library_target(os.path.join(a, "A", "Titel"), os.path.join(b, "X"), lib, roots) == os.path.join(b, "X")
    assert mover._library_target(os.path.join(a, "Titel"), os.path.join(b, "A"), lib, roots) == os.path.join(b, "A")


# ---------------------------------------------------------------- the panes

def test_browse_lists_folders_first_with_what_laterna_knows(world, monkeypatch):
    a = world["a"]
    world["item"](type="movie", title="Heat", year=1995, path=_w(os.path.join(a, "Heat (1995)", "Heat (1995).mkv")), size=3000)
    for n in (1, 2):
        world["item"](type="movie", title=f"Teil {n}", year=2000 + n, path=_w(os.path.join(a, "Reihe", f"Teil {n} (200{n})", "t.mkv")), size=100)
    sf = os.path.join(a, "Bluey")
    world["item"](type="show", title="Bluey", year=2018, folder=sf)
    world["item"](type="episode", title="E1", path=_w(os.path.join(sf, "Season 01", "e1.mkv")), size=50)
    _w(os.path.join(a, "lose.mkv"), b"x" * 7)
    _w(os.path.join(a, ".versteckt", "x"))
    monkeypatch.setattr(mover.arr, "_cache", {"at": 1.0, "movies": {"heat1995": {"id": 1}}, "series": {}})
    d = mover.browse(a)
    names = [e["name"] for e in d["entries"]]
    assert names == ["Bluey", "Heat (1995)", "Reihe", "lose.mkv"], names  # folders first, hidden ones left out
    e = {x["name"]: x for x in d["entries"]}
    assert (e["Heat (1995)"]["title"], e["Heat (1995)"]["year"], e["Heat (1995)"]["managed"], e["Heat (1995)"]["size"]) == ("Heat", 1995, "Radarr", 3000)
    assert e["Reihe"]["titles"] == 2 and e["Reihe"]["title"] is None and e["Reihe"]["size"] == 200
    assert e["Bluey"]["title"] == "Bluey" and e["Bluey"]["kind"] == "show" and e["Bluey"]["managed"] is None
    assert e["lose.mkv"]["size"] == 7 and not e["lose.mkv"]["dir"]
    assert d["parent"] == os.path.dirname(a)


def test_browse_and_places_do_not_hang_on_a_dead_mount(world, monkeypatch):
    monkeypatch.setattr(mover, "BROWSE_WAIT", 0.3)
    monkeypatch.setattr(mover.os, "listdir", lambda p: time.sleep(30))
    t = time.time()
    with pytest.raises(RuntimeError, match="antwortet nicht"):
        mover.browse(world["a"])
    assert time.time() - t < 10  # far below the 30 s a hanging NAS would take
    with pytest.raises(RuntimeError, match="gibt es nicht"):
        monkeypatch.undo()
        mover.browse(os.path.join(world["a"], "fehlt"))


def test_places_offer_library_folders_and_mark_dead_mounts(world, monkeypatch):
    monkeypatch.setattr(mover, "MOUNT_WAIT", 0.3)
    real = mover._free
    monkeypatch.setattr(mover, "_free", lambda p: time.sleep(30) if p == world["a"] else real(p))
    t = time.time()
    d = mover.places(world["lib"])
    assert time.time() - t < 10  # far below the 30 s the dead mount would take (a slow test machine needs some slack)
    assert d["library"] == world["lib"] and any(x["id"] == world["lib"] for x in d["libraries"])
    p = next(x for x in d["places"] if x["path"] == world["a"])
    assert p["error"] == "antwortet nicht" and p["writable"] is False


def test_mkdir_validates_the_name(world):
    assert mover.mkdir(world["b"], "Neu") == os.path.join(world["b"], "Neu")
    for bad in ("", "..", "a/b", ".versteckt", "Neu"):
        with pytest.raises(RuntimeError):
            mover.mkdir(world["b"], bad)


# ---------------------------------------------------------------- Sonarr/Radarr

class FakeRadarr:
    """Radarr in its own container: sees NAS B as /archiv/Filme (Laterna: <tmp>/archiv/Filme)."""

    def __init__(self, laterna_b, rid=7):
        self.b, self.rid = laterna_b, rid
        self.svc = {"id": "r1", "type": "radarr", "name": "Radarr", "url": "http://radarr", "api_key": "k"}
        self.movie = {"id": rid, "title": "Heat", "path": "/data/Filme/Heat (1995)"}
        self.roots = [{"path": "/data/Filme"}]
        self.calls = []
        self.finds = True  # False: after reading in again it does not find the file (e.g. the folder is empty for it)

    def _fs(self, path):  # Radarr's view: / -> data, archiv; /archiv -> Filme; /archiv/Filme = Laterna's b
        path = path.rstrip("/") or "/"
        tree = {"/": ["data", "archiv", "proc"], "/data": ["Filme"], "/data/Filme": [], "/archiv": ["Filme"]}
        if path == "/archiv/Filme":
            return {"directories": [], "files": [{"name": n} for n in os.listdir(self.b)]}
        return {"directories": [{"name": n, "path": (path.rstrip("/") + "/" + n)} for n in tree.get(path, [])], "files": []}

    def get_json(self, svc, path, timeout=30):
        if path == "/api/v3/system/status":
            self.calls.append(("GET", path, None))
            return {"version": "5.0"}
        if path.startswith("/api/v3/rootfolder"):
            return self.roots
        if path.startswith("/api/v3/filesystem"):
            from urllib.parse import parse_qs, urlparse
            return self._fs(parse_qs(urlparse(path).query)["path"][0])
        if path == f"/api/v3/movie/{self.rid}":
            m = dict(self.movie)
            p = m["path"]
            if p.startswith("/archiv/Filme/"):  # Radarr reads Laterna's b: does the film's folder hold a file?
                d = os.path.join(self.b, p[len("/archiv/Filme/"):])
                files = [f for f in (os.listdir(d) if os.path.isdir(d) else []) if f.endswith(".mkv")]
                m["hasFile"] = bool(files) and self.finds
                m["movieFile"] = {"path": f"{p}/{files[0]}"} if m["hasFile"] else None
            else:
                m["hasFile"] = True
            return m
        if path.startswith("/api/v3/command/"):
            return {"status": "completed"}
        raise AssertionError(path)

    def send_json(self, svc, method, path, body=None, timeout=60):
        self.calls.append((method, path, json.loads(json.dumps(body))))
        if method == "POST" and path == "/api/v3/rootfolder":
            self.roots.append({"path": body["path"]})
        if method == "PUT":
            self.movie = body
        if method == "POST" and path == "/api/v3/command":
            return {"id": 1}


def test_arr_locate_finds_target_under_other_path(world, monkeypatch):
    r = FakeRadarr(world["b"])
    monkeypatch.setattr(services, "get_json", r.get_json)
    assert mover.arr_locate(r.svc, world["b"]) == "/archiv/Filme"
    assert not os.listdir(world["b"])  # marker removed again



def test_managed_movie_path_updated_in_radarr_without_adding_root_folder(world, monkeypatch):
    src = os.path.join(world["a"], "H", "Heat (1995)")
    world["item"](type="movie", title="Heat", year=1995, path=_w(os.path.join(src, "Heat (1995).mkv")))
    world["item"](type="movie", title="Hero", year=2002, path=_w(os.path.join(world["a"], "H", "Hero (2002)", "Hero (2002).mkv")))
    r = FakeRadarr(world["b"])
    monkeypatch.setattr(services, "get_json", r.get_json)
    monkeypatch.setattr(services, "send_json", r.send_json)
    monkeypatch.setattr(services, "all_", lambda: [r.svc])
    monkeypatch.setattr(mover, "_arr_maps", lambda: {"movies": {"heat1995": {**r.movie, "_svc": r.svc}}})
    folder = os.path.join(world["a"], "H")  # a whole letter folder: the managed film in it is updated
    chk = mover.check([folder], world["b"])
    assert chk["ok"] and chk["arr"][0]["path"] == "/archiv/Filme" and not chk["arr"][0]["root_exists"], chk
    assert chk["arr"][0]["root_hint"]  # the dialog says that the root folder belongs into Radarr
    assert chk["units"][0]["managed"] == ["Radarr"]
    mover.start([folder], world["b"])
    st = _wait()
    assert not st["errors"], st
    methods = [(m, p) for m, p, _ in r.calls]
    assert ("POST", "/api/v3/rootfolder") not in methods  # Laterna legt keinen Stammordner an
    assert not st["pre"], st["pre"]
    assert ("PUT", "/api/v3/movie/7?moveFiles=false") in methods  # Radarr verschiebt nicht selbst
    assert r.movie["path"] == "/archiv/Filme/H/Heat (1995)"
    assert any(p == "/api/v3/command" and b["name"] == "RescanMovie" for m, p, b in r.calls)


def test_managed_movie_blocked_when_radarr_does_not_see_target(world, monkeypatch):
    src = os.path.join(world["a"], "Ronin (1998)")
    world["item"](type="movie", title="Ronin", year=1998, path=_w(os.path.join(src, "Ronin (1998).mkv")))
    r = FakeRadarr(world["b"])
    r._fs = lambda path: {"directories": [], "files": []}  # NAS B not mounted in Radarr's container
    monkeypatch.setattr(services, "get_json", r.get_json)
    monkeypatch.setattr(mover, "_arr_maps", lambda: {"movies": {"ronin1998": {**r.movie, "_svc": r.svc}}})
    chk = mover.check([src], world["b"])
    assert not chk["ok"] and "sieht" in chk["units"][0]["problem"] and "Radarr" in chk["units"][0]["problem"]
    assert chk["arr"][0]["ask"]  # the dialog asks: path by hand or leave Radarr as it is


def test_radarr_not_seeing_target_path_by_hand_or_skip(world, monkeypatch):
    src = os.path.join(world["a"], "Ronin (1998)")
    world["item"](type="movie", title="Ronin", year=1998, path=_w(os.path.join(src, "Ronin (1998).mkv")))
    r = FakeRadarr(world["b"])
    r._fs = lambda path: {"directories": [], "files": []}
    monkeypatch.setattr(services, "get_json", r.get_json)
    monkeypatch.setattr(services, "send_json", r.send_json)
    monkeypatch.setattr(services, "all_", lambda: [r.svc])
    monkeypatch.setattr(mover, "_arr_maps", lambda: {"movies": {"ronin1998": {**r.movie, "_svc": r.svc}}})
    # path typed by the user: not verifiable, still entered (with a warning); no root folder for an unseen path
    chk = mover.check([src], world["b"], choices={"r1": {"mode": "path", "path": "/data/archiv/"}})
    assert chk["ok"] and chk["arr"][0]["path"] == "/data/archiv" and not chk["arr"][0]["verified"]
    assert any("derzeit nicht" in w for w in chk["warnings"])
    assert chk["arr"][0]["root_hint"]  # not a root folder there: the dialog says so
    # skip: moved, Radarr keeps the old path but no longer monitors the film
    mover.start([src], world["b"], {"r1": {"mode": "skip"}})
    st = _wait()
    assert not st["errors"] and os.path.isdir(os.path.join(world["b"], "Ronin (1998)")), st
    assert r.movie["path"] == "/data/Filme/Heat (1995)" and r.movie["monitored"] is False
    assert not any(p == "/api/v3/rootfolder" for _m, p, _b in r.calls)
    steps = {s["key"]: s["state"] for s in st["items"][0]["steps"]}
    assert steps == {"copy": "ok", "switch": "ok", "unmon:r1": "ok", "delete": "ok"}, steps
    assert st["items"][0]["state"] == "ok" and st["items"][0]["copied"] == st["items"][0]["size"]


def test_missing_target_folder_is_created_and_missing_radarr_reported(world, monkeypatch):
    src = os.path.join(world["a"], "Alien (1979)")
    world["item"](type="movie", title="Alien", year=1979, path=_w(os.path.join(src, "Alien (1979).mkv")))
    monkeypatch.setattr(services, "of_type", lambda t: [])
    tgt = os.path.join(world["b"], "Neu", "A")
    chk = mover.check([src], tgt)
    assert chk["ok"] and chk["create_target"] and chk["arr_missing"] == ["radarr"], chk
    assert not os.path.exists(tgt)  # the check touches nothing
    mover.start([src], tgt)
    st = _wait()
    assert not st["errors"] and st["pre"][0]["state"] == "ok" and os.path.isdir(os.path.join(tgt, "Alien (1979)")), st


def test_radarr_path_set_back_when_switching_over_fails(world, monkeypatch):
    src = os.path.join(world["a"], "Heat (1995)")
    f = _w(os.path.join(src, "Heat (1995).mkv"))
    world["item"](type="movie", title="Heat", year=1995, path=f)
    r = FakeRadarr(world["b"])
    monkeypatch.setattr(services, "get_json", r.get_json)
    monkeypatch.setattr(services, "send_json", r.send_json)
    monkeypatch.setattr(services, "all_", lambda: [r.svc])
    monkeypatch.setattr(mover, "_arr_maps", lambda: {"movies": {"heat1995": {**r.movie, "_svc": r.svc}}})

    def boom(old, new):
        raise RuntimeError("Datenbank gesperrt")
    monkeypatch.setattr(mover, "_repath", boom)
    mover.start([src], world["b"])
    st = _wait()
    assert st["errors"] and "Datenbank gesperrt" in st["errors"][0]["error"]
    assert r.movie["path"] == "/data/Filme/Heat (1995)"  # back to the old path
    assert os.path.isfile(f) and not os.path.exists(os.path.join(world["b"], "Heat (1995)"))  # the copy is gone again


def test_quick_browse_shows_what_laterna_knows_without_asking_the_nas(world, monkeypatch):
    a = world["a"]
    world["item"](type="movie", title="Heat", year=1995, path=_w(os.path.join(a, "Heat (1995)", "Heat (1995).mkv")), size=3000)
    _w(os.path.join(a, "unbekannt.txt"))

    def no_nas(p):
        raise AssertionError("quick darf das NAS nicht fragen")
    monkeypatch.setattr(mover.os, "listdir", no_nas)
    d = mover.browse(a, quick=True)
    assert d["partial"] and [e["name"] for e in d["entries"]] == ["Heat (1995)"] and d["entries"][0]["title"] == "Heat"
    monkeypatch.undo()
    assert not mover.browse(a)["partial"] and len(mover.browse(a)["entries"]) == 2


def test_layout_hint_suggests_the_same_folder_on_the_other_share(world, monkeypatch):
    nas1, nas2 = os.path.dirname(world["a"]), os.path.dirname(world["b"])
    monkeypatch.setattr(mover, "_share_roots", lambda: [nas1, nas2])
    src = os.path.join(world["a"], "Alien (1979)")
    _w(os.path.join(src, "Alien (1979).mkv"))
    os.rmdir(world["b"])  # the other share has no "Filme" yet
    hint = mover.check([src], nas2)["layout"]
    assert hint == {"target": world["b"], "exists": False, "rel": "Filme"}, hint
    chk = mover.check([src], world["b"])  # moving there instead: created at the start, nothing more to suggest
    assert chk["ok"] and chk["create_target"] and chk["layout"] is None
    assert mover.check([src], world["a"])["layout"] is None  # same share


def test_radarr_path_suggested_from_how_it_names_its_titles(world, monkeypatch):
    src = os.path.join(world["a"], "Ronin (1998)")
    world["item"](type="movie", title="Ronin", year=1998, path=_w(os.path.join(src, "Ronin (1998).mkv")))
    r = FakeRadarr(world["b"])
    r._fs = lambda path: {"directories": [], "files": []}
    nas1 = os.path.dirname(os.path.dirname(world["a"]))  # <tmp>: Laterna <tmp>/nas1/Filme/X = Radarr /data/nas1/Filme/X
    r.movie = {"id": 7, "title": "Ronin", "path": "/data/nas1/Filme/Ronin (1998)"}
    monkeypatch.setattr(services, "get_json", r.get_json)
    monkeypatch.setattr(mover, "_arr_maps", lambda: {"movies": {"ronin1998": {**r.movie, "_svc": r.svc}}})
    a = mover.check([src], world["b"])["arr"][0]
    assert a["ask"] and a["suggest"] == "/data/nas2/Filme" and a["titles"] == ["Ronin (1998)"], (a, nas1)


def test_check_asks_radarr_once_and_reports_its_steps(world, monkeypatch):
    src = os.path.join(world["a"], "Ronin (1998)")
    world["item"](type="movie", title="Ronin", year=1998, path=_w(os.path.join(src, "Ronin (1998).mkv")))
    r = FakeRadarr(world["b"])
    searched = []
    real = mover.arr_locate
    monkeypatch.setattr(mover, "arr_locate", lambda svc, t: searched.append(t) or real(svc, t))
    monkeypatch.setattr(services, "get_json", r.get_json)
    monkeypatch.setattr(mover, "_arr_maps", lambda: {"movies": {"ronin1998": {**r.movie, "_svc": r.svc}}})
    assert mover.check([src], world["b"], check_id="c1")["arr"][0]["path"] == "/archiv/Filme"
    steps = {s["key"]: s for s in mover.check_progress("c1")["steps"]}
    assert steps["login:r1"]["state"] == "ok" and "5.0" in steps["login:r1"]["detail"]
    assert steps["loc:r1"]["detail"] == "als /archiv/Filme" and steps["target"]["state"] == "ok"
    mover.check([src], world["b"], check_id="c2")  # again: the answer of before, Radarr is not searched again
    assert len(searched) == 1 and "von vorhin" in {s["key"]: s for s in mover.check_progress("c2")["steps"]}["loc:r1"]["detail"]


def test_running_scan_is_stopped_briefly_and_started_again(world, monkeypatch):
    from app import scanner
    src = os.path.join(world["a"], "Ran (1985)")
    _w(os.path.join(src, "Ran (1985).mkv"))
    calls = []
    scanner._scan_lock.acquire()  # a scan holds the lock; cancelling it lets it go

    def cancel():
        calls.append("cancel")
        scanner._scan_lock.release()
        return True
    monkeypatch.setattr(scanner, "cancel_scan", cancel)
    monkeypatch.setattr(scanner, "scan_async", lambda *a, **k: calls.append("rescan") or True)
    mover.start([src], world["b"])
    st = _wait()
    assert not st["errors"] and calls == ["cancel", "rescan"], (st, calls)
    assert os.path.isdir(os.path.join(world["b"], "Ran (1985)"))


def test_copy_left_by_a_restart_is_removed_at_the_next_start(world):
    src = os.path.join(world["a"], "Ran (1985)")
    _w(os.path.join(src, "Ran (1985).mkv"))
    mover.start([src], world["b"])
    _wait()
    assert json.loads(mover._tmp_list_file().read_text()) == []  # a finished move leaves nothing to clean up
    left = os.path.join(world["b"], ".laterna-move-dead")  # as if the server had been restarted while copying
    _w(os.path.join(left, "Film.mkv"))
    mover._tmp_note(left, True)
    mover.cleanup_leftovers()
    assert not os.path.exists(left) and json.loads(mover._tmp_list_file().read_text()) == []



def test_original_stays_when_radarr_does_not_find_the_file_at_the_new_place(world, monkeypatch):
    src = os.path.join(world["a"], "Heat (1995)")
    f = _w(os.path.join(src, "Heat (1995).mkv"))
    mid = world["item"](type="movie", title="Heat", year=1995, path=f)
    r = FakeRadarr(world["b"])
    r.finds = False
    monkeypatch.setattr(services, "get_json", r.get_json)
    monkeypatch.setattr(services, "send_json", r.send_json)
    monkeypatch.setattr(services, "all_", lambda: [r.svc])
    monkeypatch.setattr(mover, "_arr_maps", lambda: {"movies": {"heat1995": {**r.movie, "_svc": r.svc}}})
    mover.start([src], world["b"])
    st = _wait()
    assert st["errors"] and "findet die Datei am neuen Ort nicht" in st["errors"][0]["error"], st
    steps = {x["key"]: x["state"] for x in st["items"][0]["steps"]}
    assert steps["verify:r1"] == "err" and steps["delete"] == "todo", steps
    assert os.path.isfile(f) and not os.path.exists(os.path.join(world["b"], "Heat (1995)"))  # original kept, copy gone
    assert r.movie["path"] == "/data/Filme/Heat (1995)"  # Radarr back on the old path ...
    assert db.q1("SELECT path FROM items WHERE id = ?", (mid,))["path"] == f  # ... and Laterna too
    assert [p for m, p, b in r.calls if m == "POST" and p == "/api/v3/command"][-1:]  # and reads the old place in again


def test_radarr_confirms_the_file_before_the_original_goes(world, monkeypatch):
    src = os.path.join(world["a"], "Heat (1995)")
    _w(os.path.join(src, "Heat (1995).mkv"))
    r = FakeRadarr(world["b"])
    monkeypatch.setattr(services, "get_json", r.get_json)
    monkeypatch.setattr(services, "send_json", r.send_json)
    monkeypatch.setattr(services, "all_", lambda: [r.svc])
    monkeypatch.setattr(mover, "_arr_maps", lambda: {"movies": {"heat1995": {**r.movie, "_svc": r.svc}}})
    world["item"](type="movie", title="Heat", year=1995, path=os.path.join(src, "Heat (1995).mkv"))
    mover.start([src], world["b"])
    st = _wait()
    assert not st["errors"], st
    steps = [(x["key"], x["state"]) for x in st["items"][0]["steps"]]
    assert steps == [("copy", "ok"), ("set:r1", "ok"), ("switch", "ok"), ("verify:r1", "ok"), ("delete", "ok")], steps
    assert not os.path.exists(src) and r.movie["path"] == "/archiv/Filme/Heat (1995)"


def test_lidarr_artist_folder_gets_the_new_path(world, monkeypatch):
    art = os.path.join(world["a"], "Abba")
    t = _w(os.path.join(art, "Gold", "01 Dancing Queen.mp3"))
    world["item"](type="track", title="Dancing Queen", path=t)
    svc = {"id": "l1", "type": "lidarr", "name": "Lidarr", "url": "http://lidarr", "api_key": "k"}
    artist = {"id": 3, "artistName": "ABBA", "path": "/music/Abba", "statistics": {"trackFileCount": 1}, "_svc": svc}
    puts, cur = [], {"path": artist["path"]}

    def send(s, m, p, b=None, timeout=60):
        puts.append((m, p, b))
        if m == "PUT":
            cur["path"] = b["path"]
        return {"id": 9} if p.endswith("/command") else None
    monkeypatch.setattr(mover, "_arr_maps", lambda: {"artists": {"abba": artist}})
    monkeypatch.setattr(services, "send_json", send)
    monkeypatch.setattr(services, "get_json", lambda s, p, timeout=30: {"status": "completed"} if "/command/" in p else {**artist, **cur})
    u = mover._unit(art, world["b"], mover._arr_maps())
    assert [(r["kind"], r["old"]) for r in u["refs"]] == [("lidarr", art)] and "music" in u["kinds"]
    mover.move_unit(u, world["b"], {"l1": "/archiv/Musik"}, verify={"l1"})
    put = [b for m, p, b in puts if m == "PUT"][0]
    assert put["path"] == "/archiv/Musik/Abba" and [p for m, p, b in puts if m == "PUT"][0] == "/api/v1/artist/3?moveFiles=false"
    assert os.path.isfile(os.path.join(world["b"], "Abba", "Gold", "01 Dancing Queen.mp3")) and not os.path.exists(art)


def test_locate_works_when_service_hides_dot_files(world, monkeypatch):
    """Lidarr's file system API leaves hidden files out: the probe file must not start with a dot."""
    r = FakeRadarr(world["b"])
    plain = r._fs
    r._fs = lambda path: {**plain(path), "files": [f for f in plain(path)["files"] if not f["name"].startswith(".")]}
    monkeypatch.setattr(services, "get_json", r.get_json)
    assert mover.arr_locate(r.svc, world["b"]) == "/archiv/Filme"
    assert not [n for n in os.listdir(world["b"]) if "laterna-probe" in n]  # removed again
