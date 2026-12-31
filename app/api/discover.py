"""Suche & Anfragen (siehe app/discover.py)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from .. import auth, db, discover

router = APIRouter(prefix="/api")


def _err(e: Exception):
    raise HTTPException(403 if isinstance(e, PermissionError) else 400, str(e))


def owner_user(user: dict = Depends(auth.current_user)) -> dict:
    """Approving and the Radarr/Sonarr settings of a request: only the Hauptadmins."""
    if not discover.can_add(user):
        raise HTTPException(403, "Das darf nur der Hauptadmin")
    return user


@router.get("/discover")
def api_discover(q: str, kind: str = "all", user: dict = Depends(auth.current_user)):
    if kind not in ("all", "movie", "tv", "music"):
        raise HTTPException(400, "Unbekannte Art")
    if not discover.can_discover(user):
        raise HTTPException(403, "Suchen und Anfordern ist für dich ausgeschaltet")
    try:
        return {**discover.search(q, kind), "can_add": discover.can_add(user)}
    except Exception as e:  # noqa: BLE001 - TMDB/Dienste nicht erreichbar: lesbare Meldung statt 500
        _err(e)


@router.get("/discover/options")
def api_discover_options(kind: str, user: dict = Depends(owner_user)):
    if kind not in ("movie", "tv", "music"):
        raise HTTPException(400, "Unbekannte Art")
    return {"instances": discover.arr_options(kind), "defaults": discover._defaults().get(kind, {})}


class RequestBody(BaseModel):
    kind: str
    key: str
    title: str
    year: int | None = None
    poster: str | None = None
    via: str = "arr"  # "arr" (Radarr/Sonarr/Lidarr) oder "seerr"
    opts: dict | None = None  # Admin: {service, profile, root, metadata}


@router.post("/discover/request")
def api_discover_request(body: RequestBody, user: dict = Depends(auth.current_user)):
    try:
        return discover.request(user, body.kind, body.key, body.title, body.year, body.poster, body.via, body.opts)
    except (ValueError, RuntimeError, PermissionError) as e:
        _err(e)


@router.get("/requests")
def api_requests(user: dict = Depends(auth.current_user)):
    admin = discover.can_add(user)
    return {"items": discover.list_requests(user), "mode": discover.requests_mode(), "admin": admin,
            **({"seerr": bool(discover._seerr()), "seerr_no_autoapprove": discover.seerr_no_autoapprove(), "seerr_last": dict(discover._seerr_last)} if admin else {})}


class SeerrAutoBody(BaseModel):
    on: bool


@router.put("/requests/seerr-autoapprove")
def api_seerr_autoapprove(body: SeerrAutoBody, user: dict = Depends(owner_user)):
    """on = Laterna takes Auto-Approve from everyone except the Hauptadmins in Seerr (default). Off: Seerr's own
    settings stay as they are (nothing is given back)."""
    db.set_setting("seerr_no_autoapprove", "1" if body.on else "0")
    return discover.enforce_seerr_permissions() if body.on else {"users": [], "defaults": False, "error": None}


class DecideBody(BaseModel):
    opts: dict | None = None
    note: str = ""


@router.post("/requests/{req_id}/approve")
def api_request_approve(req_id: int, body: DecideBody, user: dict = Depends(owner_user)):
    try:
        return discover.decide(req_id, True, user, body.opts)
    except (ValueError, RuntimeError) as e:
        _err(e)


@router.post("/requests/{req_id}/decline")
def api_request_decline(req_id: int, body: DecideBody, user: dict = Depends(owner_user)):
    try:
        return discover.decide(req_id, False, user, note=body.note)
    except ValueError as e:
        _err(e)


@router.delete("/requests/{req_id}")
def api_request_delete(req_id: int, user: dict = Depends(auth.current_user)):
    r = db.q1("SELECT * FROM media_requests WHERE id = ?", (req_id,))
    if not r:
        raise HTTPException(404, "Nicht gefunden")
    if not discover.can_add(user) and (r["user_id"] != user["id"] or r["status"] != "pending"):
        raise HTTPException(403, "Nur eigene offene Anfragen lassen sich zurückziehen")
    db.ex("DELETE FROM media_requests WHERE id = ?", (req_id,))
    return {"ok": True}


class ModeBody(BaseModel):
    mode: str


@router.put("/requests/mode")
def api_requests_mode(body: ModeBody, user: dict = Depends(owner_user)):
    if body.mode not in ("approve", "off"):
        raise HTTPException(400, "Unbekannte Einstellung")
    db.set_setting("requests_mode", body.mode)
    return {"mode": body.mode}
