"""Standard picture chosen by the admin and changing pictures (every few days another one from the ticked ones)."""
import os
import sys
import tempfile
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import arr, artrotate, db, metadata, serverconf  # noqa: E402

P = ["/a1.jpg", "/a2.jpg", "/a3.jpg"]


@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()


@pytest.fixture()
def film(monkeypatch, tmp_path):
    monkeypatch.setattr(arr, "artwork", lambda item: {})
    monkeypatch.setattr(metadata, "api_key", lambda: None)
    got = []
    monkeypatch.setattr(metadata, "_download", lambda c, i, k, path, size: got.append(path) or metadata.store_image(i, k, path.encode()))
    now = int(time.time())
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'movie', ?, ?)", (f"Filme {time.time_ns()}", str(tmp_path), now))
    fid = db.ex("INSERT INTO items(library_id, type, title, sort_title, added_at, updated_at) VALUES(?, 'movie', 'Beispielfilm', 'Beispielfilm', ?, ?)", (lib, now, now))
    serverconf.set_values({"art_rotate": True, "art_rotate_libs": str(lib), "art_rotate_kinds": "poster", "art_rotate_count": 3, "art_rotate_auto": False})
    yield fid, got
    serverconf.set_values({"art_rotate": False, "art_rotate_libs": ""})


def _poster(fid):
    return metadata.image_path(fid, "poster").read_bytes()


def _wait():
    for _ in range(200):
        if not artrotate.state["running"]:
            return
        time.sleep(0.02)
    raise AssertionError("hängt")


def test_als_standard_kein_zuruecksetzen_und_kommt_zurueck(film):
    fid, _ = film
    metadata.set_artwork(fid, "poster", P[0], as_default=True)
    assert metadata.manual_art(fid) == [] and metadata.art_defaults(fid) == {"poster": P[0]}
    metadata.set_artwork(fid, "poster", P[1])  # only for now
    assert metadata.manual_art(fid) == ["poster"]
    assert metadata.reset_artwork(fid, "poster")["source"] == "Standard"
    assert _poster(fid) == P[0].encode() and metadata.manual_art(fid) == []


def test_eigenes_bild_als_standard_bleibt_nach_neu_laden(film):
    fid, _ = film
    metadata.upload_artwork(fid, "poster", b"eigen", as_default=True)
    metadata.delete_images(fid)  # what "Metadaten neu laden" does to the picture folder
    metadata.apply_defaults(fid)
    assert _poster(fid) == b"eigen"


def test_wechsel_nimmt_ein_anderes_angehaktes(film):
    fid, _ = film
    artrotate.set_pool(fid, "poster", P)
    seen, prev = set(), None
    for _ in range(4):
        artrotate.start(); _wait()
        cur = _poster(fid).decode()
        assert cur in P and cur != prev  # always another one than shown before
        seen.add(cur); prev = cur
    assert len(seen) >= 2
    with pytest.raises(ValueError, match="Höchstens"):
        artrotate.set_pool(fid, "poster", P + ["/a4.jpg"])


def test_fest_gewaehltes_wechselt_nicht_und_zurueck_zum_standard(film):
    fid, _ = film
    artrotate.set_pool(fid, "poster", P[:2])
    metadata.set_artwork(fid, "poster", "/fest.jpg")  # picked by hand: stays
    artrotate.start(); _wait()
    assert _poster(fid) == b"/fest.jpg"
    metadata.reset_artwork(fid, "poster")
    artrotate.start(); _wait()
    assert _poster(fid).decode() in P[:2]
    artrotate.start("restore"); _wait()
    assert "art_rot" not in (metadata._extra_of(fid)[1])
