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


def device_labels() -> dict:
    """Öffentliche Sitzungs-ID → Name, den das Gerät unter „Alle Geräte“ bekommen hat (✎)."""
    return {auth.session_id(r["token"]): r["label"] for r in db.q("SELECT token, label FROM sessions WHERE label IS NOT NULL AND label <> ''")}


def _profile(quality: str) -> str:
    return QUALITIES.get(str(quality).replace("p", ""), "offline720")


def _effective(item_id: int, profile: str) -> str:
    """Sources up to 720p give the same file in both qualities: always use (and share) the 720p copy then."""
    it = db.q1("SELECT height FROM items WHERE id = ?", (item_id,))
    return "offline720" if it and (it["height"] or 0) and it["height"] <= 720 else profile


def _drop_other_queued(item_id: int, profile: str) -> None:
    """A new quality was chosen: copies of the other quality that have not started yet are not needed any more."""
    for r in db.q("SELECT id FROM optimized WHERE item_id = ? AND profile != ? AND profile LIKE 'offline%' AND status = 'queued'", (item_id, profile)):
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
    r = db.q1("SELECT status, progress, size, error, path FROM optimized WHERE item_id = ? AND profile = ?", (item_id, profile))
    if not r:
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
        _drop_other_queued(x["id"], prof)
        st = _state(x["id"], prof)
        if st["state"] in ("none", "error"):
            optimize.enqueue(x["id"], prof)
            st = _state(x["id"], prof)
        elif st["state"] == "done":  # keep it on the server while this device downloads it
            db.ex("UPDATE optimized SET finished_at = ? WHERE item_id = ? AND profile = ?", (db.now(), x["id"], prof))
        db.ex("""INSERT INTO offline_requests(item_id, profile, user_id, requested_at) VALUES(?,?,?,?)
                 ON CONFLICT(item_id, profile, user_id) DO UPDATE SET requested_at = excluded.requested_at""", (x["id"], prof, user["id"], db.now()))
        out.append({**_meta(x), **st, "quality": profile})
    return {"items": out, "profile": profile, "user_id": user["id"]}  # the app keeps who downloaded what (per profile)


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
    r = db.q1("SELECT path FROM optimized WHERE item_id = ? AND profile = ? AND status = 'done'", (item_id, profile))
    if not r or not r["path"] or not os.path.exists(r["path"]):
        raise HTTPException(404, "Offline-Version noch nicht fertig")
    db.ex("UPDATE optimized SET finished_at = ? WHERE item_id = ? AND profile = ?", (db.now(), item_id, profile))
    db.ex("""INSERT INTO offline_requests(item_id, profile, user_id, requested_at, downloaded_at) VALUES(?,?,?,?,?)
             ON CONFLICT(item_id, profile, user_id) DO UPDATE SET downloaded_at = excluded.downloaded_at""", (item_id, profile, user["id"], db.now(), db.now()))
    return FileResponse(r["path"], media_type="video/mp4", filename=f"laterna-{item_id}.mp4")


# ---------------------------------------------------------------- what is on which device (admin overview)

class InvItem(BaseModel):
    id: int
    state: str | None = None
    quality: str | None = None
    size: int | None = None
    pos: float | None = None
    watched: bool = False
    owners: list[int] | None = None  # profiles that downloaded it on this device (empty = from before 1.0.57)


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
    ids = [i.id for i in body.items][:5000]
    if ids:
        db.ex(f"DELETE FROM offline_inventory WHERE device_id = ? AND item_id NOT IN ({','.join('?' * len(ids))})", (dev, *ids))
    else:
        db.ex("DELETE FROM offline_inventory WHERE device_id = ?", (dev,))
    for i in body.items[:5000]:
        owners = ",".join(str(int(o)) for o in (i.owners or [])[:20])
        db.ex("""INSERT INTO offline_inventory(device_id, item_id, user_id, state, quality, size, pos, watched, added_at, updated_at, owners)
                 VALUES(?,?,?,?,?,?,?,?,?,?,?)
                 ON CONFLICT(device_id, item_id) DO UPDATE SET state = excluded.state, quality = excluded.quality, size = excluded.size,
                 pos = excluded.pos, watched = excluded.watched, updated_at = excluded.updated_at,
                 owners = COALESCE(NULLIF(excluded.owners, ''), offline_inventory.owners),
                 user_id = CASE WHEN excluded.owners <> '' THEN excluded.user_id ELSE offline_inventory.user_id END""",
              (dev, i.id, (i.owners or [user["id"]])[0], (i.state or "")[:20], (i.quality or "")[:10], i.size, i.pos, 1 if i.watched else 0, now, now, owners))
    return {"ok": True}


@router.get("/admin")
def api_offline_admin(user: dict = Depends(auth.admin_user)):
    """Admin: every device with its downloads, who downloaded what."""
    devices = db.q("""SELECT d.*, COALESCE(u.full_name, u.username) AS user_name FROM offline_devices d
                      LEFT JOIN users u ON u.id = d.user_id ORDER BY d.last_seen DESC""")
    labels = device_labels()
    for d in devices:
        d["label"] = labels.get(d.pop("session_id", None) or "")
    rows = db.q("""SELECT v.*, i.title, i.type, i.season_number, i.episode_number, i.year,
                          s.id AS show_id, s.title AS show_title, COALESCE(u.full_name, u.username) AS user_name
                   FROM offline_inventory v JOIN items i ON i.id = v.item_id
                   LEFT JOIN items se ON se.id = i.parent_id AND i.type = 'episode'
                   LEFT JOIN items s ON s.id = se.parent_id
                   LEFT JOIN users u ON u.id = v.user_id
                   ORDER BY COALESCE(s.title, i.title), i.season_number, i.episode_number""")
    names = {u["id"]: u["full_name"] or u["username"] for u in db.q("SELECT id, full_name, username FROM users")}
    by = {}
    for r in rows:
        ids = [int(x) for x in (r.get("owners") or "").split(",") if x.strip().isdigit()]
        r["owner_names"] = [names.get(x, "?") for x in ids] or ([r["user_name"]] if r["user_name"] else [])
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
    rows = db.q(f"""SELECT o.id, o.item_id, o.profile, o.status, o.progress, o.error, o.size, o.created_at, o.finished_at,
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
    for r in db.q("""SELECT v.item_id, v.state, v.owners, v.user_id, d.device_name, d.session_id FROM offline_inventory v
                     LEFT JOIN offline_devices d ON d.device_id = v.device_id"""):
        ids = [int(x) for x in (r["owners"] or "").split(",") if x.strip().isdigit()] or ([r["user_id"]] if r["user_id"] else [])
        name, label = r["device_name"] or "Gerät", labels.get(r["session_id"] or "")
        devs.setdefault(r["item_id"], []).append({"device": f"{name} ({label})" if label else name, "state": r["state"],
                                                  "owners": [names.get(x, "?") for x in ids]})
    for r in rows:
        r["requests"] = reqs.get((r["item_id"], r["profile"]), [])
        r["devices"] = devs.get(r["item_id"], [])
        if not r["requests"]:  # copies from before the request log: the profiles that have it on a device asked for it
            seen = []
            for d in r["devices"]:
                for o in d["owners"]:
                    if o not in seen:
                        seen.append(o)
                        r["requests"].append({"user": o, "requested_at": r["created_at"], "downloaded_at": None, "device": d["device"]})
        keep = optimize.offline_keep_seconds()
        r["delete_at"] = ((r["finished_at"] or r["created_at"]) + keep) if keep and r["status"] in ("done", "error") else None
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
