"""Jellyfin-compatible API subset, so request tools like Seerr/Jellyseerr can use Laterna as a "Jellyfin" server.

Covers what Seerr calls: server info, login (/Users/AuthenticateByName), users, libraries, library contents with
ProviderIds (TMDB/IMDb), recently added, seasons/episodes and API keys (/Auth/Keys). Ids are 32 hex digits like in
Jellyfin; libraries and users get their own prefix so they never collide with item ids.
"""
import json
import re
import secrets
import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from .. import __version__, auth, db

router = APIRouter(tags=["jellyfin"], include_in_schema=False)

JF_VERSION = "10.10.7"  # Jellyfin version we pretend to be (Seerr only checks that the server answers)
LIB_PREFIX, USER_PREFIX = "f", "e"
COLLECTION_TYPES = {"movie": "movies", "tv": "tvshows", "music": "music", "photo": "homevideos", "other": "homevideos", "mixed": "mixed"}
KEYS_SETTING = "jellyfin_api_keys"


# ---------- ids ----------

def _item_id(i: int) -> str:
    return f"{i:032x}"


def _lib_id(i: int) -> str:
    return LIB_PREFIX + f"{i:031x}"


def _user_id(i: int) -> str:
    return USER_PREFIX + f"{i:031x}"


def _parse(raw: str | None, prefix: str | None = None) -> int | None:
    """Our hex ids (with or without dashes), plain numbers also work."""
    s = (raw or "").replace("-", "").strip().lower()
    if not s:
        return None
    if s.isdigit() and len(s) < 32:
        return int(s)
    if len(s) != 32 or not re.fullmatch(r"[0-9a-f]+", s):
        return None
    if prefix:
        return int(s[1:], 16) if s.startswith(prefix) else None
    return int(s, 16) if s[0] not in (LIB_PREFIX, USER_PREFIX) else None


def server_id() -> str:
    sid = db.get_setting("jellyfin_server_id")
    if not sid:
        sid = uuid.uuid4().hex
        db.set_setting("jellyfin_server_id", sid)
    return sid


def server_name() -> str:
    return db.get_setting("server_name") or "Laterna"


def _iso(ts: int | None) -> str | None:
    return datetime.fromtimestamp(ts, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.0000000Z") if ts else None


def _params(request: Request) -> dict[str, str]:
    """Jellyfin treats query parameters case-insensitively."""
    return {k.lower(): v for k, v in request.query_params.items()}


# ---------- authentication ----------

def _token(request: Request) -> str | None:
    for h in ("x-emby-authorization", "authorization"):
        m = re.search(r'Token="([^"]+)"', request.headers.get(h) or "")
        if m:
            return m.group(1)
    p = _params(request)
    return request.headers.get("x-emby-token") or request.headers.get("x-mediabrowser-token") or p.get("api_key") or p.get("apikey")


def _keys() -> list[dict]:
    try:
        return json.loads(db.get_setting(KEYS_SETTING) or "[]")
    except ValueError:
        return []


def _user(request: Request) -> dict:
    token = _token(request)
    if token:
        key = next((k for k in _keys() if secrets.compare_digest(k["token"], token)), None)
        if key:
            user = db.q1("SELECT * FROM users WHERE id = ?", (key["user_id"],))
            if user:
                return user
        user = db.q1("SELECT u.* FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ? AND s.expires_at > ?", (token, db.now())) \
            or db.q1("SELECT * FROM users WHERE api_key = ?", (token,))
        if user:
            return user
    raise HTTPException(401, "Unauthorized")


def _admin(request: Request) -> dict:
    user = _user(request)
    if not user["is_admin"]:
        raise HTTPException(403, "Forbidden")
    return user


def _allowed_libraries(user: dict) -> list[dict]:
    libs = db.q("SELECT * FROM libraries ORDER BY COALESCE(position, 1000000), name")
    if not user.get("allowed_libraries"):
        return libs
    try:
        allowed = set(json.loads(user["allowed_libraries"]))
    except ValueError:
        return libs
    return [lib for lib in libs if lib["id"] in allowed]


def _user_dto(user: dict) -> dict:
    return {"Name": user["username"], "ServerId": server_id(), "ServerName": server_name(), "Id": _user_id(user["id"]),
            "HasPassword": user.get("password_hash") != "!external", "HasConfiguredPassword": True,
            "Configuration": {"GroupedFolders": [], "PlayDefaultAudioTrack": True},
            "Policy": {"IsAdministrator": bool(user["is_admin"]), "IsDisabled": False, "EnableAllFolders": True},
            **({"PrimaryImageTag": str(user["has_avatar"])} if user.get("has_avatar") else {})}


# ---------- item serialisation ----------

def _media_sources(it: dict) -> list[dict]:
    if not it.get("path"):
        return []
    stream = {"Type": "Video", "Codec": it.get("video_codec") or "", "Width": it.get("width"), "Height": it.get("height"),
              "DisplayTitle": f"{it.get('height') or ''}p {(it.get('video_codec') or '').upper()}".strip()}
    return [{"Protocol": "File", "Id": _item_id(it["id"]), "Path": it["path"], "Type": "Default", "VideoType": "VideoFile",
             "Container": it.get("container"), "Size": it.get("size"), "MediaStreams": [stream]}]


def _dto(it: dict, parents: dict[int, dict] | None = None, media: bool = True) -> dict:
    kind = {"movie": "Movie", "show": "Series", "season": "Season", "episode": "Episode"}.get(it["type"], "Video")
    d = {"Name": it["title"], "Id": _item_id(it["id"]), "ServerId": server_id(), "Type": kind, "IsFolder": kind in ("Series", "Season"),
         "MediaType": "Video" if kind in ("Movie", "Episode", "Video") else "Unknown", "HasSubtitles": False,
         "LocationType": "Virtual" if it.get("missing") else "FileSystem", "DateCreated": _iso(it.get("added_at")),
         "ProductionYear": it.get("year"), "ProviderIds": {}}
    if it.get("tmdb_id"):
        d["ProviderIds"]["Tmdb"] = str(it["tmdb_id"])
    if it.get("imdb_id"):
        d["ProviderIds"]["Imdb"] = it["imdb_id"]
    if kind == "Season":
        d["IndexNumber"] = it.get("season_number")
        show = (parents or {}).get(it["parent_id"]) or {}
        d.update(SeriesId=_item_id(it["parent_id"]) if it.get("parent_id") else None, SeriesName=show.get("title"))
    if kind == "Episode":
        season = (parents or {}).get(it["parent_id"]) or {}
        d.update(IndexNumber=it.get("episode_number"), ParentIndexNumber=season.get("season_number"),
                 SeasonId=_item_id(season["id"]) if season else None, SeasonName=season.get("title"),
                 SeriesId=_item_id(season["parent_id"]) if season.get("parent_id") else None)
    if kind in ("Movie", "Episode", "Video"):
        d.update(Width=it.get("width"), Height=it.get("height"), IsHD=(it.get("height") or 0) >= 720)
        if it.get("duration"):
            d["RunTimeTicks"] = int(it["duration"] * 10_000_000)
        if media:
            d["MediaSources"] = _media_sources(it)
    return d


def _items(rows: list[dict], start: int = 0) -> dict:
    return {"Items": rows, "TotalRecordCount": len(rows), "StartIndex": start}


def _check_item_access(user: dict, it: dict | None) -> dict:
    if not it or it["library_id"] not in {lib["id"] for lib in _allowed_libraries(user)}:
        raise HTTPException(404, "Not found")
    return it


# ---------- system ----------

def _public_info(request: Request) -> dict:
    return {"LocalAddress": str(request.base_url).rstrip("/"), "ServerName": server_name(), "Version": JF_VERSION,
            "ProductName": "Jellyfin Server", "OperatingSystem": "Linux", "Id": server_id(), "StartupWizardCompleted": True,
            "LaternaVersion": __version__}


@router.get("/System/Info/Public")
def system_info_public(request: Request):
    return _public_info(request)


@router.get("/System/Info")
def system_info(request: Request):
    _user(request)
    return {**_public_info(request), "OperatingSystemDisplayName": "Linux", "HasPendingRestart": False, "IsShuttingDown": False,
            "SupportsLibraryMonitor": True, "CanSelfRestart": False, "CanLaunchWebBrowser": False}


@router.get("/System/Ping")
@router.post("/System/Ping")
def system_ping():
    return Response("Jellyfin Server", media_type="text/plain")


# ---------- users ----------

@router.post("/Users/AuthenticateByName")
async def authenticate_by_name(request: Request):
    try:
        body = await request.json()
    except ValueError:
        body = {}
    user = auth.authenticate_app(str(body.get("Username") or ""), str(body.get("Pw") or body.get("Password") or ""))
    # two-factor accounts cannot answer a code prompt over this API, so they are not allowed in
    if not user or user.get("totp_enabled"):
        return JSONResponse({"error": "Invalid username or password"}, status_code=401)
    token = auth.create_session(user["id"], request)
    return {"User": _user_dto(user), "SessionInfo": {"UserId": _user_id(user["id"]), "UserName": user["username"], "ServerId": server_id()},
            "AccessToken": token, "ServerId": server_id()}


@router.get("/Users")
def users(request: Request):
    _admin(request)
    return [_user_dto(u) for u in db.q("SELECT * FROM users WHERE is_guest = 0 ORDER BY id")]


@router.get("/Users/Me")
def users_me(request: Request):
    return _user_dto(_user(request))


@router.get("/Users/{uid}")
def user_by_id(uid: str, request: Request):
    me = _user(request)
    target = _parse(uid, USER_PREFIX)
    if target != me["id"] and not me["is_admin"]:
        raise HTTPException(403, "Forbidden")
    user = db.q1("SELECT * FROM users WHERE id = ?", (target,)) if target else None
    if not user:
        raise HTTPException(404, "Not found")
    return _user_dto(user)


@router.get("/Users/{uid}/Images/Primary")
def user_image(uid: str):
    raise HTTPException(404, "No image")  # Seerr then shows its default avatar


# ---------- libraries ----------

def _folder_dto(lib: dict) -> dict:
    return {"Name": lib["name"], "Id": _lib_id(lib["id"]), "ServerId": server_id(), "Type": "CollectionFolder", "IsFolder": True,
            "CollectionType": COLLECTION_TYPES.get(lib["type"], "mixed")}


@router.get("/Library/MediaFolders")
def media_folders(request: Request):
    return _items([_folder_dto(lib) for lib in _allowed_libraries(_user(request))])


@router.get("/Users/{uid}/Views")
def user_views(uid: str, request: Request):
    return _items([_folder_dto(lib) for lib in _allowed_libraries(_user(request))])


def _parents_for(rows: list[dict]) -> dict[int, dict]:
    """Seasons and their shows for episode/season rows (one query per level)."""
    parents: dict[int, dict] = {}
    ids = {r["parent_id"] for r in rows if r["type"] in ("season", "episode") and r.get("parent_id")}
    for _ in range(2):
        ids -= parents.keys()
        if not ids:
            break
        found = db.q(f"SELECT * FROM items WHERE id IN ({','.join('?' * len(ids))})", list(ids))
        parents.update({p["id"]: p for p in found})
        ids = {p["parent_id"] for p in found if p.get("parent_id")}
    return parents


@router.get("/Items")
@router.get("/Users/{uid}/Items")
def items(request: Request, uid: str | None = None):
    user = _user(request)
    p = _params(request)
    allowed = {lib["id"] for lib in _allowed_libraries(user)}
    want_media = "mediasources" in (p.get("fields") or "").lower() or "ids" in p
    if p.get("ids"):
        ids = [i for i in (_parse(x) for x in p["ids"].split(",")) if i]
        rows = db.q(f"SELECT * FROM items WHERE id IN ({','.join('?' * len(ids))})", ids) if ids else []
        rows = [r for r in rows if r["library_id"] in allowed]
        parents = _parents_for(rows)
        return _items([_dto(r, parents, media=want_media) for r in rows])
    lib = _parse(p.get("parentid"), LIB_PREFIX)
    parent_item = None if lib is not None else _parse(p.get("parentid"))
    types = {t.strip().lower() for t in (p.get("includeitemtypes") or "").split(",") if t.strip()}
    our_types = [t for t, jf in (("movie", "movie"), ("show", "series"), ("season", "season"), ("episode", "episode"), ("video", "video"))
                 if not types or jf in types]
    if not our_types:
        return _items([])
    sql = f"SELECT * FROM items WHERE type IN ({','.join('?' * len(our_types))})"
    args: list = list(our_types)
    if lib is not None:
        if lib not in allowed:
            return _items([])
        sql += " AND library_id = ?"
        args.append(lib)
    elif parent_item is not None:
        sql += " AND parent_id = ?"
        args.append(parent_item)
    else:
        sql += f" AND library_id IN ({','.join('?' * len(allowed)) or 'NULL'})"
        args += list(allowed)
    start = int(p.get("startindex") or 0)
    sql += (" ORDER BY COALESCE(json_extract(extra, '$.rel.col_sort'), sort_title), "
            "COALESCE(json_extract(extra, '$.rel.col_order'), year, 9999), sort_title")
    if p.get("limit"):
        sql += f" LIMIT {int(p['limit'])} OFFSET {start}"
    elif start:
        sql += f" LIMIT -1 OFFSET {start}"
    rows = db.q(sql, args)
    parents = _parents_for(rows)
    return _items([_dto(r, parents, media=want_media) for r in rows], start)


@router.get("/Items/Latest")
@router.get("/Users/{uid}/Items/Latest")
def items_latest(request: Request, uid: str | None = None):
    """Newest movies, and shows ordered by their newest episode (like Jellyfin's grouped "latest")."""
    user = _user(request)
    p = _params(request)
    allowed = {lib["id"] for lib in _allowed_libraries(user)}
    lib = _parse(p.get("parentid"), LIB_PREFIX)
    libs = [lib] if lib is not None and lib in allowed else ([] if lib is not None else list(allowed))
    if not libs:
        return []
    limit = max(1, min(int(p.get("limit") or 20), 100))
    marks = ",".join("?" * len(libs))
    rows = db.q(f"""
        SELECT * FROM (
          SELECT i.*, i.added_at AS _t FROM items i WHERE i.type = 'movie' AND i.missing = 0 AND i.library_id IN ({marks})
          UNION ALL
          SELECT sh.*, MAX(e.added_at) AS _t FROM items e JOIN items se ON se.id = e.parent_id JOIN items sh ON sh.id = se.parent_id
          WHERE e.type = 'episode' AND e.missing = 0 AND sh.type = 'show' AND sh.library_id IN ({marks}) GROUP BY sh.id
        ) ORDER BY _t DESC LIMIT ?""", libs + libs + [limit])
    return [_dto(r, media=False) for r in rows]


@router.get("/Items/{iid}")
@router.get("/Users/{uid}/Items/{iid}")
def item(iid: str, request: Request, uid: str | None = None):
    user = _user(request)
    it = _check_item_access(user, db.q1("SELECT * FROM items WHERE id = ?", (_parse(iid),)))
    return _dto(it, _parents_for([it]))


# ---------- shows ----------

@router.get("/Shows/{sid}/Seasons")
def seasons(sid: str, request: Request):
    user = _user(request)
    show = _check_item_access(user, db.q1("SELECT * FROM items WHERE id = ? AND type = 'show'", (_parse(sid),)))
    rows = db.q("SELECT * FROM items WHERE parent_id = ? AND type = 'season' ORDER BY season_number", (show["id"],))
    return _items([_dto(r, {show["id"]: show}) for r in rows])


@router.get("/Shows/{sid}/Episodes")
def episodes(sid: str, request: Request):
    user = _user(request)
    p = _params(request)
    show = _check_item_access(user, db.q1("SELECT * FROM items WHERE id = ? AND type = 'show'", (_parse(sid),)))
    season_id = _parse(p.get("seasonid"))
    if season_id:
        seasons_ = db.q("SELECT * FROM items WHERE id = ? AND parent_id = ? AND type = 'season'", (season_id, show["id"]))
    elif p.get("season"):
        seasons_ = db.q("SELECT * FROM items WHERE parent_id = ? AND type = 'season' AND season_number = ?", (show["id"], int(p["season"])))
    else:
        seasons_ = db.q("SELECT * FROM items WHERE parent_id = ? AND type = 'season'", (show["id"],))
    if not seasons_:
        return _items([])
    by_id = {s["id"]: s for s in seasons_}
    rows = db.q(f"SELECT * FROM items WHERE type = 'episode' AND parent_id IN ({','.join('?' * len(by_id))}) ORDER BY episode_number",
                list(by_id))
    want_media = "mediasources" in (p.get("fields") or "").lower()
    return _items([_dto(r, {**by_id, show["id"]: show}, media=want_media) for r in rows])


# ---------- API keys ----------

@router.get("/Auth/Keys")
def auth_keys(request: Request):
    _admin(request)
    keys = _keys()
    return _items([{"Id": n, "AccessToken": k["token"], "AppName": k["app"], "DateCreated": _iso(k["created"]), "IsActive": True}
                   for n, k in enumerate(keys, 1)])


@router.post("/Auth/Keys")
def auth_keys_create(request: Request):
    user = _admin(request)
    app = (_params(request).get("app") or "API")[:60]
    keys = _keys()
    keys.append({"token": secrets.token_hex(16), "app": app, "user_id": user["id"], "created": db.now()})
    db.set_setting(KEYS_SETTING, json.dumps(keys))
    return Response(status_code=204)


@router.delete("/Auth/Keys/{token}")
def auth_keys_delete(token: str, request: Request):
    _admin(request)
    db.set_setting(KEYS_SETTING, json.dumps([k for k in _keys() if k["token"] != token]))
    return Response(status_code=204)
