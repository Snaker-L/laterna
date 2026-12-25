"""'Offline verfügbar' for the phone/tablet app: the server prepares a phone-friendly MP4 (optimize.py, profiles
offline720/offline1080), the app polls the state and downloads the file into its own storage."""
import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import auth, db, optimize, segments, serverconf
from .routes import _check_access

router = APIRouter(prefix="/api/offline", tags=["offline"])

QUALITIES = {"720": "offline720", "1080": "offline1080"}


class OfflineBody(BaseModel):
    item_id: int
    quality: str = "720"
    fp: dict | None = None  # „Nochmal“ in der App: die Merkmale des Downloads, damit nie ein anderer Titel angefordert wird


# ---------------------------------------------------------------- Zuordnung nach einem Neuaufbau der Datenbank
# Die App kennt ihre Downloads nur unter der Titelnummer von damals. Nach einem Neuaufbau (oder dem Einspielen einer
# älteren Sicherung) gehört diese Nummer womöglich einem anderen Titel. Darum speichert die App zu jedem Download die
# Kennung der Datenbank (db_uid) und feste Merkmale (fingerprint); der Server verwendet eine Nummer nur, wenn sie dazu
# passt, sucht sonst den Titel über die Merkmale und übernimmt die neue Nummer nur bei einem eindeutigen Treffer.

def db_uid() -> str:
    return db.get_setting("db_uid") or ""


def _norm(s) -> str:
    return "".join(ch for ch in str(s or "").casefold() if ch.isalnum())


def fingerprint(it: dict) -> dict:
    """Feste Merkmale eines Films/einer Folge, die einen Neuaufbau der Datenbank überstehen."""
    fp = {"type": it["type"], "title": it["title"], "year": it.get("year"), "tmdb": it.get("tmdb_id"), "imdb": it.get("imdb_id")}
    if it["type"] == "episode":
        season = db.q1("SELECT parent_id, season_number FROM items WHERE id = ?", (it["parent_id"],)) if it.get("parent_id") else None
        show = db.q1("SELECT title, tmdb_id FROM items WHERE id = ?", (season["parent_id"],)) if season and season.get("parent_id") else None
        fp.update(show=(show or {}).get("title"), show_tmdb=(show or {}).get("tmdb_id"),
                  season=it.get("season_number") if it.get("season_number") is not None else (season or {}).get("season_number"),
                  episode=it.get("episode_number"))
    return fp


def _int(v):
    try:
        return int(v) if v not in (None, "") else None
    except (TypeError, ValueError):
        return None


def matches(it: dict | None, fp: dict | None) -> bool:
    """Passt der Titel it zu den Merkmalen fp vom Gerät? Im Zweifel nein."""
    if not it or not fp or it["type"] not in ("movie", "episode", "video"):
        return False
    if fp.get("type") and fp["type"] != it["type"]:
        return False
    mine = fingerprint(it)
    if it["type"] == "episode":
        s, e = _int(fp.get("season")), _int(fp.get("episode"))
        if s is not None and e is not None and (s, e) != (_int(mine["season"]), _int(mine["episode"])):
            return False
        if _int(fp.get("show_tmdb")) and _int(mine["show_tmdb"]):
            show_ok = _int(fp["show_tmdb"]) == _int(mine["show_tmdb"])
        else:
            show_ok = bool(_norm(fp.get("show"))) and _norm(fp.get("show")) == _norm(mine["show"])
        if not show_ok:
            return False
        # ohne Staffel/Folge (sehr alte Downloads) muss zusätzlich der Folgentitel stimmen
        return (s is not None and e is not None) or (_norm(fp.get("title")) and _norm(fp.get("title")) == _norm(mine["title"]))
    if _int(fp.get("tmdb")) and _int(mine["tmdb"]):
        return _int(fp["tmdb"]) == _int(mine["tmdb"])
    if fp.get("imdb") and mine["imdb"]:
        return fp["imdb"] == mine["imdb"]
    if not _norm(fp.get("title")) or _norm(fp.get("title")) != _norm(mine["title"]):
        return False
    y1, y2 = _int(fp.get("year")), _int(mine["year"])
    return not (y1 and y2 and abs(y1 - y2) > 1)


def find_by_fingerprint(fp: dict | None) -> int | None:
    """Titelnummer zu den Merkmalen, nur bei genau einem Treffer (sonst None)."""
    if not fp or fp.get("type") not in ("movie", "episode", "video"):
        return None
    if fp["type"] == "episode":
        if _int(fp.get("show_tmdb")):
            shows = db.q("SELECT id, title, tmdb_id FROM items WHERE type = 'show' AND tmdb_id = ?", (_int(fp["show_tmdb"]),))
        else:
            want = _norm(fp.get("show"))
            shows = [s for s in db.q("SELECT id, title, tmdb_id FROM items WHERE type = 'show'") if want and _norm(s["title"]) == want]
        cands = []
        for s in shows:
            cands += db.q("""SELECT e.* FROM items e JOIN items se ON se.id = e.parent_id
                             WHERE se.parent_id = ? AND e.type = 'episode' AND e.missing = 0""", (s["id"],))
    elif _int(fp.get("tmdb")):
        cands = db.q("SELECT * FROM items WHERE type = ? AND tmdb_id = ? AND missing = 0", (fp["type"], _int(fp["tmdb"])))
    elif fp.get("imdb"):
        cands = db.q("SELECT * FROM items WHERE type = ? AND imdb_id = ? AND missing = 0", (fp["type"], fp["imdb"]))
    else:
        want = _norm(fp.get("title"))
        cands = [r for r in db.q("SELECT * FROM items WHERE type = ? AND missing = 0", (fp["type"],)) if want and _norm(r["title"]) == want]
    hits = [c["id"] for c in cands if matches(c, fp)]
    return hits[0] if len(hits) == 1 else None


def device_labels() -> dict:
    """Öffentliche Sitzungs-ID → Name, den das Gerät unter „Alle Geräte“ bekommen hat (✎)."""
    return {auth.session_id(r["token"]): r["label"] for r in db.q("SELECT token, label FROM sessions WHERE label IS NOT NULL AND label <> ''")}


def _profile(quality: str) -> str:
    return QUALITIES.get(str(quality).replace("p", ""), "offline720")


def _effective(item_id: int, profile: str) -> str:
    """Sources up to 720p give the same file in both qualities: always use (and share) the 720p copy then."""
    it = db.q1("SELECT height FROM items WHERE id = ?", (item_id,))
    return "offline720" if it and (it["height"] or 0) and it["height"] <= 720 else profile


def _drop_other_queued(item_id: int, profile: str, user_id: int) -> None:
    """Jemand wählt eine andere Qualität: noch nicht begonnene Kopien der anderen Qualität fallen weg - aber nur, wenn sonst
    niemand sie angefordert hat und der Admin sie nicht bereitgestellt hat (sonst stünde ein anderer Benutzer ohne da)."""
    for r in db.q("SELECT id, profile FROM optimized WHERE item_id = ? AND profile != ? AND profile LIKE 'offline%' AND status = 'queued' AND keep = 0",
                  (item_id, profile)):
        if not db.q1("SELECT 1 FROM offline_requests WHERE item_id = ? AND profile = ? AND user_id != ?", (item_id, r["profile"], user_id)):
            optimize.remove(r["id"])


def _segments(item_id: int) -> dict:
    """Intro / recap / credits marks for "überspringen" in the app's offline player."""
    try:
        return segments.for_item(item_id)
    except Exception:  # noqa: BLE001
        return {}


def _meta(it: dict) -> dict:
    """What the app shows in its download list without asking the server again."""
    m = {"id": it["id"], "title": it["title"], "kind": it["type"], "duration": it.get("duration") or 0,
         "year": it.get("year"), "subtitle": "", "poster": None, "segments": _segments(it["id"])}
    if it["type"] == "episode":
        season = db.q1("SELECT id, parent_id, title, season_number, has_poster FROM items WHERE id = ?", (it["parent_id"],)) if it.get("parent_id") else None
        show = db.q1("SELECT id, title, has_poster FROM items WHERE id = ?", (season["parent_id"],)) if season and season.get("parent_id") else None
        se = f"S{(it.get('season_number') if it.get('season_number') is not None else (season or {}).get('season_number') or 0):02d}E{(it.get('episode_number') or 0):02d}"
        m["subtitle"] = f"{show['title']} · {se}" if show else se
        m["show_id"] = show["id"] if show else None
        m["show"] = show["title"] if show else ""
        src = season if season and season.get("has_poster") else show
        if src and src.get("has_poster"):
            m["poster"] = f"/api/items/{src['id']}/image/poster"
    elif it.get("has_poster"):
        m["poster"] = f"/api/items/{it['id']}/image/poster"
    return m


def _state(item_id: int, profile: str) -> dict:
    r = db.q1("SELECT id, status, progress, size, error, path, direct FROM optimized WHERE item_id = ? AND profile = ?", (item_id, profile))
    if not r:
        return {"state": "none", "progress": 0}
    if r["direct"]:  # Original direkt: gilt nur, solange die Mediathek noch genau diese passende Datei hat
        it = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
        if not it or it["path"] != r["path"] or not optimize.direct_ok(dict(it), profile):
            db.ex("DELETE FROM optimized WHERE id = ? AND direct = 1", (r["id"],))  # nur der Eintrag, die Datei bleibt
            return {"state": "none", "progress": 0}
    if r["status"] == "done" and not (r["path"] and os.path.exists(r["path"])):
        return {"state": "none", "progress": 0}
    return {"state": r["status"], "progress": round(r["progress"] or 0, 1), "size": r["size"], "error": r["error"]}


@router.post("/request")
def api_offline_request(body: OfflineBody, user: dict = Depends(auth.current_user)):
    """Film/episode, or a whole season/show: queue the offline copies and return what the app needs for its list."""
    it = db.q1("SELECT * FROM items WHERE id = ?", (body.item_id,))
    if not it:
        raise HTTPException(404, "Nicht gefunden")
    _check_access(user, it)
    if body.fp and not matches(it, body.fp):
        raise HTTPException(409, "Dieser Download gehört auf dem Server zu keinem Titel mehr (Datenbank neu aufgebaut?). Bitte den Titel neu suchen und offline speichern.")
    profile = _profile(body.quality)
    if it["type"] in ("show", "season"):
        items = db.q("""WITH RECURSIVE sub(id) AS (SELECT ? UNION ALL SELECT i.id FROM items i JOIN sub ON i.parent_id = sub.id)
                        SELECT * FROM items WHERE id IN (SELECT id FROM sub) AND type = 'episode' AND missing = 0
                        ORDER BY season_number, episode_number""", (it["id"],))
    elif it["type"] in ("movie", "episode", "video"):
        items = [it]
    else:
        raise HTTPException(400, "Nur Filme, Serien, Staffeln und Folgen lassen sich offline speichern")
    out = []
    for x in items:
        if x["missing"] or not x["path"]:
            continue
        prof = _effective(x["id"], profile)
        _drop_other_queued(x["id"], prof, user["id"])
        st = _state(x["id"], prof)
        if st["state"] in ("none", "error"):
            optimize.enqueue(x["id"], prof)
            st = _state(x["id"], prof)
        elif st["state"] == "done":  # keep it on the server while this device downloads it
            db.ex("UPDATE optimized SET finished_at = ? WHERE item_id = ? AND profile = ?", (db.now(), x["id"], prof))
        db.ex("""INSERT INTO offline_requests(item_id, profile, user_id, requested_at) VALUES(?,?,?,?)
                 ON CONFLICT(item_id, profile, user_id) DO UPDATE SET requested_at = excluded.requested_at""", (x["id"], prof, user["id"], db.now()))
        out.append({**_meta(x), **st, "quality": profile, "fp": fingerprint(x)})
    # the app keeps who downloaded what (per profile), and the database id + fingerprint to every download
    return {"items": out, "profile": profile, "user_id": user["id"], "db": db_uid()}


class PrepareBody(BaseModel):
    ids: list[int]
    quality: str = "720"


@router.post("/prepare")
def api_offline_prepare(body: PrepareBody, user: dict = Depends(auth.admin_user)):
    """Admin: Offline-Kopien vorab erstellen („Offline bereitstellen“) – Film, Folge, Staffel oder Serie. Wer den Titel
    später in der App offline speichert, lädt sofort herunter. Bereitgestellte Kopien räumt Laterna nicht automatisch weg."""
    profile, total, ready = _profile(body.quality), 0, 0
    for item_id in body.ids[:5000]:
        it = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
        if not it:
            continue
        if it["type"] in ("show", "season"):
            eps = db.q("""WITH RECURSIVE sub(id) AS (SELECT ? UNION ALL SELECT i.id FROM items i JOIN sub ON i.parent_id = sub.id)
                          SELECT * FROM items WHERE id IN (SELECT id FROM sub) AND type = 'episode' AND missing = 0""", (it["id"],))
        elif it["type"] in ("movie", "episode", "video"):
            eps = [it]
        else:
            continue
        for x in eps:
            if x["missing"] or not x["path"]:
                continue
            prof = _effective(x["id"], profile)
            st = _state(x["id"], prof)
            if st["state"] in ("none", "error"):
                optimize.enqueue(x["id"], prof)
            elif st["state"] == "done":
                ready += 1
            db.ex("UPDATE optimized SET keep = 1 WHERE item_id = ? AND profile = ?", (x["id"], prof))
            total += 1
    return {"total": total, "ready": ready, "profile": profile}


@router.get("/status")
def api_offline_status(ids: str, quality: str = "720", meta: bool = False, user: dict = Depends(auth.current_user)):
    profile = _profile(quality)
    res = []
    for s in ids.split(",")[:500]:
        if s.strip().isdigit():
            r = {"id": int(s), **_state(int(s), _effective(int(s), profile))}
            if meta:  # app catching up on data it did not have yet (skip marks of older downloads)
                r["segments"] = _segments(int(s))
            res.append(r)
    return {"items": res}


@router.get("/file/{item_id}")
def api_offline_file(item_id: int, quality: str = "720", user: dict = Depends(auth.current_user)):
    it = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not it:
        raise HTTPException(404, "Nicht gefunden")
    _check_access(user, it)
    profile = _effective(item_id, _profile(quality))
    if _state(item_id, profile)["state"] != "done":
        raise HTTPException(404, "Offline-Version noch nicht fertig")
    r = db.q1("SELECT path, direct FROM optimized WHERE item_id = ? AND profile = ? AND status = 'done'", (item_id, profile))
    if not r or not r["path"] or not os.path.exists(r["path"]):
        raise HTTPException(404, "Offline-Version noch nicht fertig")
    db.ex("UPDATE optimized SET finished_at = ? WHERE item_id = ? AND profile = ?", (db.now(), item_id, profile))
    db.ex("""INSERT INTO offline_requests(item_id, profile, user_id, requested_at, downloaded_at) VALUES(?,?,?,?,?)
             ON CONFLICT(item_id, profile, user_id) DO UPDATE SET downloaded_at = excluded.downloaded_at""", (item_id, profile, user["id"], db.now(), db.now()))
    mkv = r["direct"] and r["path"].lower().endswith((".mkv", ".webm"))  # Original direkt: die App erkennt MKV am Inhalt
    return FileResponse(r["path"], media_type="video/x-matroska" if mkv else "video/mp4", filename=f"laterna-{item_id}.{'mkv' if mkv else 'mp4'}")


# ---------------------------------------------------------------- what is on which device (admin overview)

class InvItem(BaseModel):
    id: int
    state: str | None = None
    quality: str | None = None
    size: int | None = None
    pos: float | None = None
    watched: bool = False
    owners: list[int] | None = None  # profiles that downloaded it on this device (empty = from before 1.0.57)
    db: str | None = None     # Kennung der Datenbank, aus der Nummer und Besitzer stammen (App ab 1.0.80)
    fp: dict | None = None    # feste Merkmale (Typ, Titel, Jahr, TMDB/IMDb, Serie/Staffel/Folge)
    title: str | None = None  # Titel, wie das Gerät ihn kennt (Anzeige, wenn nichts mehr passt)


class Inventory(BaseModel):
    device_id: str
    device_name: str | None = None
    app_version: str | None = None
    items: list[InvItem] = []


@router.post("/inventory")
def api_offline_inventory(body: Inventory, user: dict = Depends(auth.current_user)):
    """The app reports its downloads (on every sync). New entries belong to the profile signed in at that moment."""
    dev = (body.device_id or "").strip()[:64]
    if not dev:
        raise HTTPException(400, "Geräte-ID fehlt")
    now = db.now()
    db.ex("""INSERT INTO offline_devices(device_id, device_name, user_id, app_version, last_seen, session_id) VALUES(?,?,?,?,?,?)
             ON CONFLICT(device_id) DO UPDATE SET device_name = excluded.device_name, user_id = excluded.user_id,
             app_version = excluded.app_version, last_seen = excluded.last_seen,
             session_id = COALESCE(excluded.session_id, offline_devices.session_id)""",
          (dev, (body.device_name or "")[:120], user["id"], (body.app_version or "")[:20], now, user.get("_session")))
    cur = db_uid()
    users = {r["id"] for r in db.q("SELECT id FROM users")}
    prev = {r["item_id"]: {int(x) for x in (r["owners"] or "").split(",") if x.strip().isdigit()}
            for r in db.q("SELECT item_id, owners FROM offline_inventory WHERE device_id = ? AND unassigned = 0", (dev,))}
    rows, result = [], []
    for i in body.items[:5000]:
        it = db.q1("SELECT * FROM items WHERE id = ?", (i.id,))
        same = bool(i.db) and i.db == cur
        new_id = None
        if i.fp:
            # gleiche Datenbank oder (noch) ohne Kennung: die Nummer gilt nur, wenn die Merkmale dazu passen
            # (auch bei gleicher Kennung: nach dem Einspielen einer älteren Sicherung können Nummern neu vergeben sein)
            if (same or not i.db) and matches(it, i.fp):
                new_id = i.id
            if new_id is None:
                new_id = find_by_fingerprint(i.fp)
        elif same and it:
            new_id = i.id
        elif not i.db and it and db.q1("SELECT 1 FROM offline_requests WHERE item_id = ? LIMIT 1", (i.id,)):
            new_id = i.id  # alte App ohne Merkmale: nur, wenn dieser Titel in dieser Datenbank offline angefordert wurde
        owners = [int(o) for o in (i.owners or [])[:20]]
        if new_id is None:
            ok_owners = []
        elif same:
            ok_owners = [o for o in owners if o in users]
        elif not i.db and new_id == i.id:
            # ohne Kennung: nur Profile, die diesen Titel hier angefordert haben oder schon bisher als Besitzer gemeldet waren -
            # eine Nummer aus einer früheren Datenbank kann jetzt einer anderen Person gehören
            ok_owners = [o for o in owners if o in users and (o in prev.get(new_id, set()) or
                         db.q1("SELECT 1 FROM offline_requests WHERE item_id = ? AND user_id = ?", (new_id, o)))]
        else:
            ok_owners = []  # andere Datenbank oder neue Nummer: Besitzer von damals nicht übernehmen („ohne Besitzer“)
        if not owners and new_id is not None and not i.db:
            uid = user["id"]  # Downloads von vor 1.0.57 (ohne Besitzer): wie bisher
        else:
            uid = ok_owners[0] if ok_owners else None
        dev_title = (i.title or (i.fp or {}).get("title") or "")[:200]
        rows.append((dev, new_id if new_id is not None else -abs(i.id), uid, (i.state or "")[:20], (i.quality or "")[:10], i.size, i.pos,
                     1 if i.watched else 0, now, now, ",".join(map(str, ok_owners)), i.id, dev_title, 0 if new_id is not None else 1))
        result.append({"id": i.id, "new_id": new_id, "ok": new_id is not None, "owners": ok_owners})
    keys = [r[1] for r in rows]
    if keys:
        db.ex(f"DELETE FROM offline_inventory WHERE device_id = ? AND item_id NOT IN ({','.join('?' * len(keys))})", (dev, *keys))
    else:
        db.ex("DELETE FROM offline_inventory WHERE device_id = ?", (dev,))
    for r in rows:
        db.ex("""INSERT INTO offline_inventory(device_id, item_id, user_id, state, quality, size, pos, watched, added_at, updated_at, owners,
                                               orig_id, dev_title, unassigned)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                 ON CONFLICT(device_id, item_id) DO UPDATE SET state = excluded.state, quality = excluded.quality, size = excluded.size,
                 pos = excluded.pos, watched = excluded.watched, updated_at = excluded.updated_at, owners = excluded.owners,
                 user_id = excluded.user_id, orig_id = excluded.orig_id, dev_title = excluded.dev_title, unassigned = excluded.unassigned""", r)
    # the app (from 1.0.80) takes over new numbers, drops owners that are not valid here and marks what fits nothing any more
    return {"ok": True, "db": cur, "items": result}


@router.get("/admin")
def api_offline_admin(user: dict = Depends(auth.admin_user)):
    """Admin: every device with its downloads, who downloaded what."""
    devices = db.q("""SELECT d.*, COALESCE(u.full_name, u.username) AS user_name FROM offline_devices d
                      LEFT JOIN users u ON u.id = d.user_id ORDER BY d.last_seen DESC""")
    labels = device_labels()
    for d in devices:
        # eigener Name (hier vergeben) vor dem Namen aus „Alle Geräte“
        d["own_label"] = d.get("label") or ""
        d["label"] = d["own_label"] or labels.get(d.pop("session_id", None) or "")
    # unassigned rows (item_id < 0) have no title in this database: shown with the device's title, never with another one
    rows = db.q("""SELECT v.*, i.title, i.type, i.season_number, i.episode_number, i.year,
                          s.id AS show_id, s.title AS show_title, COALESCE(u.full_name, u.username) AS user_name
                   FROM offline_inventory v LEFT JOIN items i ON i.id = v.item_id AND v.unassigned = 0
                   LEFT JOIN items se ON se.id = i.parent_id AND i.type = 'episode'
                   LEFT JOIN items s ON s.id = se.parent_id
                   LEFT JOIN users u ON u.id = v.user_id
                   ORDER BY COALESCE(s.title, i.title, v.dev_title), i.season_number, i.episode_number""")
    names = {u["id"]: u["full_name"] or u["username"] for u in db.q("SELECT id, full_name, username FROM users")}
    by = {}
    for r in rows:
        if r["title"] is None:  # nicht mehr zugeordnet (oder Titel inzwischen gelöscht)
            r.update(unassigned=1, type="unassigned", title=r.get("dev_title") or f"Unbekannter Titel (Nr. {r.get('orig_id') or abs(r['item_id'])})")
        ids = [int(x) for x in (r.get("owners") or "").split(",") if x.strip().isdigit()]
        r["owner_names"] = [names[x] for x in ids if x in names] or ([r["user_name"]] if r["user_name"] else [])
        by.setdefault(r["device_id"], []).append(r)
    for d in devices:
        d["items"] = by.get(d["device_id"], [])
        d["total_size"] = sum(r["size"] or 0 for r in d["items"])
    return {"devices": devices, "shared": db.get_setting("downloads_shared") == "1"}


class SharedBody(BaseModel):
    shared: bool


@router.put("/settings")
def api_offline_settings(body: SharedBody, user: dict = Depends(auth.admin_user)):
    """Downloads on a device visible to every profile (on) or only to the profile that downloaded them (off, default)."""
    db.set_setting("downloads_shared", "1" if body.shared else "0")
    return {"ok": True}


class LabelBody(BaseModel):
    label: str = ""


@router.put("/admin/{device_id}/label")
def api_offline_admin_label(device_id: str, body: LabelBody, user: dict = Depends(auth.admin_user)):
    """Eigener Name für ein Gerät unter „Downloads auf Geräten“ (leer = automatischer Name)."""
    db.ex("UPDATE offline_devices SET label = ? WHERE device_id = ?", (body.label.strip()[:60] or None, device_id))
    return {"ok": True}


@router.delete("/admin/{device_id}")
def api_offline_admin_forget(device_id: str, user: dict = Depends(auth.admin_user)):
    """Forget a device (it reports itself again on its next sync)."""
    db.ex("DELETE FROM offline_inventory WHERE device_id = ?", (device_id,))
    db.ex("DELETE FROM offline_devices WHERE device_id = ?", (device_id,))
    return {"ok": True}


@router.get("/copies")
def api_offline_copies(user: dict = Depends(auth.admin_user)):
    """Admin › Offline & Downloads: the server's offline copies with title (show/season/episode), who asked for them,
    which devices have them, last download and when the server deletes them by itself."""
    names = {u["id"]: u["full_name"] or u["username"] for u in db.q("SELECT id, full_name, username FROM users")}
    rows = db.q(f"""SELECT o.id, o.item_id, o.profile, o.status, o.progress, o.error, o.size, o.created_at, o.finished_at, o.keep, o.direct,
                          i.title, i.type, i.year, i.season_number, i.episode_number, i.width, i.height, s.title AS show_title,
                          s.id AS show_id, i.library_id, l.name AS library_name
                   FROM optimized o JOIN items i ON i.id = o.item_id
                   LEFT JOIN items se ON se.id = i.parent_id AND i.type = 'episode'
                   LEFT JOIN items s ON s.id = se.parent_id
                   LEFT JOIN libraries l ON l.id = i.library_id
                   WHERE o.profile IN ({','.join('?' * len(optimize.OFFLINE_PROFILES))})
                   ORDER BY COALESCE(s.title, i.title), i.season_number, i.episode_number""", optimize.OFFLINE_PROFILES)
    reqs, devs = {}, {}
    for r in db.q("SELECT * FROM offline_requests"):
        reqs.setdefault((r["item_id"], r["profile"]), []).append(
            {"user": names.get(r["user_id"], "?"), "requested_at": r["requested_at"], "downloaded_at": r["downloaded_at"]})
    labels = device_labels()
    for r in db.q("""SELECT v.item_id, v.state, v.quality, v.owners, v.user_id, d.device_name, d.session_id, d.label FROM offline_inventory v
                     LEFT JOIN offline_devices d ON d.device_id = v.device_id WHERE v.unassigned = 0"""):
        ids = [int(x) for x in (r["owners"] or "").split(",") if x.strip().isdigit()] or ([r["user_id"]] if r["user_id"] else [])
        name, label = r["device_name"] or "Gerät", r["label"] or labels.get(r["session_id"] or "")
        devs.setdefault(r["item_id"], []).append({"device": f"{name} ({label})" if label else name, "state": r["state"], "quality": r["quality"] or "",
                                                  "owners": [names.get(x, "?") for x in ids]})
    versions = {}
    for r in rows:
        versions.setdefault(r["item_id"], set()).add(r["profile"])
    for r in rows:
        r["requests"] = reqs.get((r["item_id"], r["profile"]), [])
        # je Version nur die Geräte, die genau diese Qualität gemeldet haben (gibt es nur eine Version, alle)
        alld = devs.get(r["item_id"], [])
        mine = [d for d in alld if d["quality"] and f"offline{d['quality']}" == r["profile"]]
        if len(versions.get(r["item_id"], ())) <= 1:
            mine = alld
        elif r["profile"] == min(versions[r["item_id"]]):  # Meldung ohne passende Version (z. B. 1080 gewählt, Quelle 720p)
            mine += [d for d in alld if f"offline{d['quality']}" not in versions[r["item_id"]]]
        r["devices"] = mine
        if not r["requests"]:  # copies from before the request log: the profiles that have it on a device asked for it
            seen = []
            for d in r["devices"]:
                for o in d["owners"]:
                    if o not in seen:
                        seen.append(o)
                        r["requests"].append({"user": o, "requested_at": r["created_at"], "downloaded_at": None, "device": d["device"]})
        keep = optimize.offline_keep_seconds()
        r["delete_at"] = ((r["finished_at"] or r["created_at"]) + keep) if keep and not r["keep"] and not r["direct"] and r["status"] in ("done", "error") else None
    st = optimize.space_status(optimize.OFFLINE_PROFILES[0])  # where new offline copies go, and how much room is left there
    return {"copies": rows, "keep_days": serverconf.get("offline_keep_days"), "storage": {**st, "own": optimize.offline_dir_set()},
            "move": optimize.move_offline_status()}


@router.get("/move")
def api_offline_move_status(user: dict = Depends(auth.admin_user)):
    """Admin: moving the existing offline copies into the current offline folder - how far it is, what is left."""
    return optimize.move_offline_status()


@router.post("/move")
def api_offline_move(user: dict = Depends(auth.admin_user)):
    """Admin: move every finished offline copy outside the current offline folder into it (in the background)."""
    try:
        return optimize.move_offline_start()
    except ValueError as e:
        raise HTTPException(400, str(e))


class DirBody(BaseModel):
    path: str = ""


@router.post("/check-dir")
def api_offline_check_dir(body: DirBody, user: dict = Depends(auth.admin_user)):
    """Admin: check a folder for the offline copies right after it was picked (same test as when saving)."""
    try:
        p = serverconf.check_offline_dir(body.path)
    except ValueError as e:
        return {"ok": False, "message": str(e)}
    if not p:
        return {"ok": True, "message": "Leer: Offline-Kopien landen im Ordner der optimierten Versionen."}
    return {"ok": True, "path": p, "message": f"✓ Laterna kann in {p} schreiben · {optimize.free_gb(Path(p)):.1f} GB frei"}


class RetryBody(BaseModel):
    ids: list[int] = []


@router.post("/retry")
def api_offline_retry(body: RetryBody, user: dict = Depends(auth.admin_user)):
    """Admin: start failed offline copies again (one or a whole show/season)."""
    return {"queued": optimize.retry(body.ids)}
