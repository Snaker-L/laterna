"""Picture dialog: Radarr/Sonarr pictures are offered too (a season gets its own and the show's), only addresses they
offered can be chosen, and an own picture can be reset to the automatic one."""
import os
import sys
import tempfile
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import pytest  # noqa: E402

from app import arr, db, metadata  # noqa: E402

ART = {"poster": "https://bilder.example/p.jpg", "backdrop": "https://bilder.example/f.jpg", "seasons": {1: "https://bilder.example/s1.jpg"}}


@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()


@pytest.fixture()
def show(monkeypatch, tmp_path):
    monkeypatch.setattr(arr, "artwork", lambda item: ART if item.get("type") == "show" else {})
    monkeypatch.setattr(metadata, "api_key", lambda: None)  # no TMDB in the test
    now = int(time.time())
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'tv', ?, ?)", (f"Serien {time.time_ns()}", str(tmp_path), now))
    sh = db.ex("INSERT INTO items(library_id, type, title, sort_title, folder, added_at, updated_at) VALUES(?, 'show', 'Beispielserie', 'Beispielserie', ?, ?, ?)",
               (lib, str(tmp_path), now, now))
    se = db.ex("INSERT INTO items(library_id, type, parent_id, title, sort_title, season_number, added_at, updated_at) VALUES(?, 'season', ?, 'Staffel 1', 'Staffel 1', 1, ?, ?)",
               (lib, sh, now, now))
    return sh, se


def test_staffel_bekommt_sonarr_bilder(show):
    _, se = show
    d = metadata.artwork_choices(se)
    assert not d["tmdb"] and d["arr"]
    assert [x["path"] for x in d["posters"]] == [ART["seasons"][1], ART["poster"]]
    assert d["posters"][0]["src"] == "Sonarr" and d["backdrops"][0]["path"] == ART["backdrop"]


def test_nur_angebotene_adressen(show, monkeypatch):
    _, se = show
    got = []
    monkeypatch.setattr(metadata, "_download_url", lambda c, i, k, u: got.append(u) or metadata.store_image(i, k, b"x"))
    with pytest.raises(ValueError):
        metadata.set_artwork(se, "poster", "http://127.0.0.1:8096/geheim")
    assert not got
    metadata.set_artwork(se, "poster", ART["seasons"][1])
    assert got == [ART["seasons"][1]]


def test_zuruecksetzen(show, monkeypatch):
    sh, _ = show
    metadata.store_image(sh, "poster", b"eigenes")
    loaded = []
    monkeypatch.setattr(metadata, "_download_url", lambda c, i, k, u: loaded.append((i, k)) or metadata.store_image(i, k, b"auto"))
    r = metadata.reset_artwork(sh, "poster")
    assert r["source"] == "automatisch" and (sh, "poster") in loaded
    assert metadata.image_path(sh, "poster").read_bytes() == b"auto"


def test_seerr_bilder_ohne_tmdb(show, monkeypatch):
    from app import discover
    sh, _ = show
    monkeypatch.setattr(discover, "_seerr", lambda: {"name": "Seerr"})
    monkeypatch.setattr(discover, "_seerr_search", lambda q: [
        {"mediaType": "movie", "posterPath": "/film.jpg", "title": "Beispielfilm"},
        {"mediaType": "tv", "posterPath": "/serie.jpg", "backdropPath": "/hg.jpg", "name": "Beispielserie", "firstAirDate": "1990-11-18"}])
    d = metadata.artwork_choices(sh)
    seerr = [x for x in d["posters"] if x["src"].startswith("Seerr")]
    assert [x["path"] for x in seerr] == ["/serie.jpg"]  # only shows for a show
    assert seerr[0]["src"] == "Seerr: Beispielserie (1990)"
    assert any(x["path"] == "/hg.jpg" for x in d["backdrops"])


def test_zuruecksetzen_nur_bei_selbst_gewaehltem_bild(show, monkeypatch):
    _, se = show
    monkeypatch.setattr(metadata, "_download_url", lambda c, i, k, u: metadata.store_image(i, k, b"x"))
    assert metadata.artwork_choices(se)["manual"] == []  # automatic picture: nothing to reset
    metadata.set_artwork(se, "poster", ART["seasons"][1])
    assert metadata.artwork_choices(se)["manual"] == ["poster"]
    metadata.reset_artwork(se, "poster")
    assert metadata.artwork_choices(se)["manual"] == []
