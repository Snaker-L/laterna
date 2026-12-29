"""A scan while the TMDB key was wrong (or TMDB down) must not mark titles as "nothing found": they stay open and are
fetched later; a title TMDB really does not know is marked so it is not asked again and again."""
import os
import sys
import tempfile
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx  # noqa: E402
import pytest  # noqa: E402

from app import db, metadata  # noqa: E402


@pytest.fixture(scope="module", autouse=True)
def _db():
    db.init()


def _lib(tmp_path, titles):
    now = int(time.time())
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'movie', ?, ?)", (f"Filme {time.time_ns()}", str(tmp_path), now))
    ids = [db.ex("INSERT INTO items(library_id, type, title, sort_title, added_at, updated_at) VALUES(?, 'movie', ?, ?, ?, ?)",
                 (lib, t, t, now, now)) for t in titles]
    return lib, ids


def _tmdb(monkeypatch, status):
    calls = []
    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(status, json={"results": []})
    monkeypatch.setattr(metadata, "_client", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(metadata, "api_key", lambda: "k")
    monkeypatch.setattr(metadata, "arr_artwork", lambda item_id: None)
    return calls


def _fetched(ids):
    return [db.q1("SELECT metadata_fetched FROM items WHERE id = ?", (i,))["metadata_fetched"] for i in ids]


def test_falscher_schluessel_laesst_titel_offen(monkeypatch, tmp_path):
    lib, ids = _lib(tmp_path, ["Beispielfilm A", "Beispielfilm B", "Beispielfilm C"])
    calls = _tmdb(monkeypatch, 401)
    metadata.refresh_library(lib)
    assert _fetched(ids) == [0, 0, 0]
    assert len(calls) <= 3  # stops after the first title instead of asking for every one


def test_tmdb_nicht_erreichbar_laesst_titel_offen(monkeypatch, tmp_path):
    lib, ids = _lib(tmp_path, ["Beispielfilm D"])
    _tmdb(monkeypatch, 503)
    metadata.refresh_library(lib)
    assert _fetched(ids) == [0]


def test_wirklich_nicht_gefunden_wird_vermerkt(monkeypatch, tmp_path):
    lib, ids = _lib(tmp_path, ["Beispielfilm E"])
    _tmdb(monkeypatch, 200)  # empty search result
    metadata.refresh_library(lib)
    assert _fetched(ids) == [1]


def test_autor_vor_dem_titel():
    # folders often name the author in front, TMDB lists the bare title
    assert metadata._similarity("Beispielautor Name's Beispiel", "Beispiel") >= 0.9
    assert metadata._similarity("Beispielautor Name's Beispiel", "Ganz anderes") < 0.5
    assert metadata._similarity("Beispielfilm", "Beispielfilm") == 1.0
