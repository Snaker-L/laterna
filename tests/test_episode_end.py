"""A file holding two episodes (S01E03-E04): every answer the clients label an episode with carries its last number."""
import os
import sys
import tempfile
import time

os.environ.setdefault("CONFIG_DIR", tempfile.mkdtemp(prefix="laterna-test-"))
os.environ.setdefault("TRANSCODE_DIR", tempfile.mkdtemp(prefix="laterna-test-tr-"))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from fastapi.testclient import TestClient  # noqa: E402

from app import auth, db  # noqa: E402
from app.main import app  # noqa: E402


def _add(**k):
    now = int(time.time())
    k = {"added_at": now, "updated_at": now, "sort_title": k["title"], **k}
    return db.ex(f"INSERT INTO items ({','.join(k)}) VALUES ({','.join('?' * len(k))})", tuple(k.values()))


def test_episode_end_in_every_answer():
    db.init()
    name = f"doppel{time.time_ns()}"
    uid = db.ex("INSERT INTO users(username, password_hash, is_admin, created_at) VALUES(?, 'x', 1, 0)", (name,))
    c = TestClient(app)
    c.cookies.set(auth.COOKIE_NAME, auth.create_session(uid))
    lib = db.ex("INSERT INTO libraries (name, type, path, created_at) VALUES (?, 'tv', ?, 0)", (name, f"/x/{name}"))
    show = _add(library_id=lib, type="show", title="Beispielserie")
    season = _add(library_id=lib, type="season", parent_id=show, title="Staffel 1", season_number=1)
    eps = [_add(library_id=lib, type="episode", parent_id=season, title=f"Folge {n}", season_number=1, episode_number=n,
                path=f"/x/{name}/{n}.mkv", duration=1300, extra=extra)
           for n, extra in ((1, '{"episode_end": 2}'), (3, '{"episode_end": 4}'), (5, None))]
    assert c.get(f"/api/items/{eps[1]}").json()["episode_end"] == 4
    up = c.get(f"/api/items/{show}").json()["up_next"]
    assert (up["episode_number"], up["episode_end"]) == (1, 2)
    assert c.get(f"/api/items/{eps[0]}/next").json()["episode_end"] == 4
    assert c.get(f"/api/items/{eps[1]}/next").json()["episode_end"] is None
