"""JSON REST API under /api."""
import json
import logging
import math
import mimetypes
import os
import random
import re
import shutil
import subprocess
import threading
import time
from datetime import date, timedelta
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel
from starlette.concurrency import run_in_threadpool
from starlette.requests import ClientDisconnect

from .. import arr, auth, completeness, services, config, db, events, ffmpeg, hls, langdetect, langfix, langverify, lidarr, mail, metadata, names, oauth, replacements, scanner, segments, serverconf, shares, streaming, upload

router = APIRouter(prefix="/api", tags=["api"])
log = logging.getLogger("laterna.api")
UPLOAD_BLOCK = 8 * 1024 * 1024  # bytes collected before one write to the share


def allowed_library_ids(user: dict) -> list[int] | None:
    """Libraries a user may see (Mediatheken-Zugriff); None = all. Admins too: they may hide a library from their own
    browsing (e.g. adult content) - managing it in the settings still works (/libraries?all=1, admin endpoints)."""
    if not user.get("allowed_libraries"):
        return None
    try:
        return [int(x) for x in json.loads(user["allowed_libraries"])]
    except (TypeError, ValueError):
        return []


RATED_TYPES = ("movie", "show", "season", "episode", "video")


def age_limit(user: dict) -> tuple[int | None, bool]:
    """(max age, hide titles without rating) of a profile; admins are never limited."""
    if user.get("is_admin"):
        return None, False
    return user.get("max_age"), bool(user.get("block_unrated"))


def age_sql(max_age: int | None, block_unrated: bool, alias: str = "") -> tuple[str, tuple]:
    if max_age is None and not block_unrated:
        return "", ()
    p = f"{alias}." if alias else ""
    cond = f"{p}age_rating IS NOT NULL" if block_unrated else f"({p}age_rating IS NULL"
    if max_age is not None:
        cond = f"({p}age_rating IS NOT NULL AND {p}age_rating <= ?)" if block_unrated else f"({p}age_rating IS NULL OR {p}age_rating <= ?)"
    types = ",".join(f"'{t}'" for t in RATED_TYPES)
    return f" AND ({p}type NOT IN ({types}) OR {cond})", ((max_age,) if max_age is not None else ())


def _acl(user: dict, alias: str = "") -> tuple[str, tuple]:
    """Library access + age rating of the profile as an SQL fragment (" AND ...", params)."""
    ids = allowed_library_ids(user)
    col = f"{alias}.library_id" if alias else "library_id"
    if ids is None:
        clause, params = "", ()
    else:
        clause, params = ((f" AND {col} IN ({','.join('?' * len(ids))})", tuple(ids)) if ids else (" AND 0", ()))
    a_clause, a_params = age_sql(*age_limit(user), alias)
    return clause + a_clause, params + a_params


def age_allowed(user: dict, item: dict) -> bool:
    max_age, block = age_limit(user)
    if item.get("type") not in RATED_TYPES or (max_age is None and not block):
        return True
    age = item.get("age_rating")
    if age is None:
        return not block
    return max_age is None or age <= max_age


def _check_access(user: dict, item: dict | None) -> None:
    ids = allowed_library_ids(user)
    if item and ((ids is not None and item.get("library_id") not in ids) or not age_allowed(user, item)):
        raise HTTPException(404, "Nicht gefunden")

ITEM_COLS = ("id, library_id, type, parent_id, title, sort_title, year, season_number, episode_number, overview, tmdb_id, "
             "imdb_id, rating, genres, content_rating, age_rating, has_poster, has_backdrop, duration, container, video_codec, audio_codec, width, height, "
             "bitrate, missing, added_at, updated_at, audio_langs")


# ---------------------------------------------------------------- auth

class LoginBody(BaseModel):
    username: str
    password: str
    code: str | None = None  # two-factor code, if enabled


@router.post("/auth/login")
def api_login(body: LoginBody, request: Request, response: Response):
    user = auth.authenticate(body.username, body.password)
    if not user:
        raise HTTPException(401, "Falsche Zugangsdaten")
    if user["totp_enabled"] and not auth.totp_verify(user["totp_secret"], body.code or ""):
        raise HTTPException(401, "Zwei-Faktor-Code erforderlich oder ungültig")
    token = auth.create_session(user["id"], request)
    response.set_cookie(auth.COOKIE_NAME, token, max_age=serverconf.session_seconds(), httponly=True,
                        samesite="lax", secure=serverconf.secure_cookie(request))
    return {"token": token, "user": auth.public_user(user)}


@router.post("/auth/logout")
def api_logout(request: Request, response: Response):
    """Sign out this device: browser (cookie) as well as the apps (X-Laterna-Token header)."""
    token = request.headers.get("x-laterna-token") or request.cookies.get(auth.COOKIE_NAME)
    if token:
        auth.delete_session(token)
    response.delete_cookie(auth.COOKIE_NAME)
    return {"ok": True}


@router.get("/auth/me")
def api_me(user: dict = Depends(auth.current_user)):
    return {**auth.public_user(user), "api_key": user["api_key"], "identities": auth.identities(user["id"]),
            "providers": oauth.status(), "prefs": _prefs(user), "password_rules": [label for _, label, _ in auth.PASSWORD_RULES]}


@router.delete("/auth/identities/{provider}")
def api_unlink_identity(provider: str, user: dict = Depends(auth.current_user)):
    if user["password_hash"] == "!external" and len(auth.identities(user["id"])) <= 1:
        raise HTTPException(400, "Ohne Passwort ist das die einzige Anmeldemöglichkeit. Lege zuerst ein Passwort fest.")
    db.ex("DELETE FROM user_identities WHERE user_id = ? AND provider = ?", (user["id"], provider))
    return {"ok": True}


# ---------------------------------------------------------------- per-user preferences (web setup, sidebar, history sharing)

PREF_KEYS = {"policy_ok": int, "web_setup_done": bool, "hidden_nav": list, "history_visibility": str, "history_prompt_done": bool,
             "audio_lang": str, "sub_mode": str, "sub_lang": str, "watched_indicator": bool, "streaming_services": list,
             "quality": str, "card_size": int, "start_tab": str, "region": str, "notif_seen": int,
             "quality_remote": str, "direct_small": bool, "direct_play": bool, "direct_stream": bool, "debug_level": str,
             "sub_color": str, "sub_position": str, "sub_size": str, "sub_burn": str, "normalize_downmix": bool,
             "auto_login": bool, "remember_tab": bool, "theme_music": bool, "time_format": str,
             "tile_order": str, "network_order": list, "studio_order": list, "genre_order": list,
             "hidden_rows": list, "hidden_tiles": list, "layout": str, "player_back": str}
LAYOUTS = ("laterna", "netflix", "disney", "prime", "joyn")  # look of the interface per profile (web, apps, TV)


def _prefs(user: dict) -> dict:
    try:
        p = json.loads(user.get("prefs") or "{}")
    except ValueError:
        p = {}
    for k, v in (("policy_ok", 0), ("hidden_nav", []), ("history_visibility", "private"), ("audio_lang", ""), ("sub_mode", "auto"), ("sub_lang", ""),
                 ("watched_indicator", True), ("streaming_services", []), ("quality", "auto"), ("card_size", 160), ("start_tab", "home"),
                 ("region", ""), ("notif_seen", 0), ("quality_remote", "4000"), ("direct_small", True), ("direct_play", True),
                 ("direct_stream", True), ("debug_level", "off"), ("sub_color", "white"), ("sub_position", "bottom"), ("sub_size", "normal"),
                 ("sub_burn", "auto"), ("normalize_downmix", True), ("auto_login", False), ("remember_tab", True),
                 ("theme_music", False), ("time_format", "24"), ("tile_order", "auto"), ("network_order", []), ("studio_order", []), ("genre_order", []),
                 ("hidden_rows", []), ("hidden_tiles", []), ("layout", "laterna"), ("player_back", "show")):
        p.setdefault(k, v)
    p.pop("preroll_count", None)  # Kinotrailer setting, removed in 0.58.0
    return p


class ResetBody(BaseModel):
    scope: str = "custom"  # custom = sidebar/home customisations, all = every web setting


@router.post("/me/prefs/reset")
def api_reset_prefs(body: ResetBody, user: dict = Depends(auth.current_user)):
    p = _prefs(user)
    keep = {"web_setup_done", "history_prompt_done", "history_visibility", "notif_seen", "streaming_services"}
    if body.scope == "custom":
        for k in ("hidden_nav", "card_size", "start_tab", "layout", "hidden_rows", "hidden_tiles"):
            p.pop(k, None)
    else:
        p = {k: v for k, v in p.items() if k in keep}
    db.ex("UPDATE users SET prefs = ? WHERE id = ?", (json.dumps(p), user["id"]))
    return _prefs({"prefs": json.dumps(p)})


class PrefsBody(BaseModel):
    policy_ok: int | None = None  # version of the privacy notice the profile accepted
    web_setup_done: bool | None = None
    hidden_nav: list[str] | None = None
    history_visibility: str | None = None  # private | users
    history_prompt_done: bool | None = None
    audio_lang: str | None = None        # preferred audio language (ISO 639-2, e.g. ger), "" = file default
    sub_mode: str | None = None          # auto (= as on the server) | smart (automatic, own choice) | off | forced | always
    sub_lang: str | None = None
    watched_indicator: bool | None = None
    streaming_services: list[int] | None = None   # TMDB provider ids
    quality: str | None = None           # auto | original | 1080p | 720p | ...
    card_size: int | None = None
    start_tab: str | None = None         # home | trending | activity | profile
    region: str | None = None            # watch-provider region, e.g. AT
    notif_seen: int | None = None
    quality_remote: str | None = None    # max kbit/s outside the home network ("original" = no limit)
    direct_small: bool | None = None
    direct_play: bool | None = None
    direct_stream: bool | None = None
    debug_level: str | None = None       # off | error | info
    sub_color: str | None = None
    sub_position: str | None = None
    sub_size: str | None = None
    sub_burn: str | None = None          # auto | always | never
    normalize_downmix: bool | None = None
    auto_login: bool | None = None
    remember_tab: bool | None = None
    theme_music: bool | None = None
    time_format: str | None = None       # 24 | 12
    tile_order: str | None = None        # auto (most titles first) | manual (network_order / studio_order / genre_order)
    network_order: list[str] | None = None
    studio_order: list[str] | None = None
    genre_order: list[str] | None = None
    hidden_rows: list[str] | None = None   # home tile rows the profile switched off: net | stud | genre
    hidden_tiles: list[str] | None = None  # single tiles switched off: "net:<name>", "stud:<name>", "genre:<name>"
    layout: str | None = None            # laterna | netflix | disney | prime | joyn
    player_back: str | None = None       # leaving an episode: show (its series page, default) | origin (where playback was started)


@router.get("/me/server-languages")
def api_server_languages(user: dict = Depends(auth.current_user)):
    """The server defaults, so everyone sees what "Wie am Server eingestellt" means."""
    return {"auto_select": serverconf.get("auto_select_tracks"), "audio": serverconf.get("default_audio_lang"),
            "sub_mode": serverconf.get("default_sub_mode"), "sub_lang": serverconf.get("default_sub_lang")}


@router.get("/me/prefs")
def api_get_prefs(user: dict = Depends(auth.current_user)):
    return _prefs(user)


@router.put("/me/prefs")
def api_set_prefs(body: PrefsBody, user: dict = Depends(auth.current_user)):
    p = _prefs(user)
    for k in PREF_KEYS:
        v = getattr(body, k)
        if v is not None:
            p[k] = v
    if p["history_visibility"] not in ("private", "users"):
        raise HTTPException(400, "history_visibility muss private oder users sein")
    p["hidden_nav"] = [str(x) for x in p["hidden_nav"]][:200]
    p["streaming_services"] = [int(x) for x in p["streaming_services"]][:300]
    if p["sub_mode"] not in ("auto", "smart", "off", "forced", "always"):
        raise HTTPException(400, "sub_mode ungültig")
    if p["quality"] != "auto" and p["quality"] not in config.QUALITY_PROFILES:
        raise HTTPException(400, "quality ungültig")
    if p["start_tab"] not in ("home", "trending", "activity", "profile"):
        p["start_tab"] = "home"
    p["card_size"] = max(110, min(260, int(p["card_size"])))
    if p["tile_order"] not in ("auto", "manual"):
        p["tile_order"] = "auto"
    p["network_order"] = [str(x)[:120] for x in p["network_order"]][:500]
    p["studio_order"] = [str(x)[:120] for x in p["studio_order"]][:500]
    p["genre_order"] = [str(x)[:120] for x in p["genre_order"]][:500]
    if p["player_back"] not in ("show", "origin"):
        p["player_back"] = "show"
    p["hidden_rows"] = [x for x in dict.fromkeys(str(x) for x in p["hidden_rows"]) if x in TILE_ROWS]
    p["hidden_tiles"] = list(dict.fromkeys(str(x)[:130] for x in p["hidden_tiles"] if str(x).split(":", 1)[0] in TILE_ROWS))[:1500]
    p["region"] = str(p["region"] or "").upper()[:2]
    if p["layout"] not in LAYOUTS:
        p["layout"] = "laterna"
    db.ex("UPDATE users SET prefs = ? WHERE id = ?", (json.dumps(p), user["id"]))
    return p


class PasswordBody(BaseModel):
    password: str


@router.post("/auth/password")
def api_change_password(body: PasswordBody, user: dict = Depends(auth.current_user)):
    try:
        auth.check_password_policy(body.password)
        auth.set_password(user["id"], body.password, must_change=False)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


# ---------------------------------------------------------------- libraries

LIB_TYPES = ("movie", "tv", "music", "photo", "other")  # tiles shown in the library dialog
ALL_TYPES = LIB_TYPES + ("mixed",)  # valid stored types ("mixed" is created via "+ Eigene", not a tile)
TYPE_LABELS = {"movie": "Filme", "tv": "Serien", "music": "Musik", "photo": "Fotos", "other": "Andere Videos", "mixed": "Gemischt"}
TOP_TYPE = {"movie": "movie", "tv": "show", "music": "artist", "photo": "photo", "other": "video"}  # what a library "contains"
TOP_TYPES = {**{k: (v,) for k, v in TOP_TYPE.items()}, "mixed": ("show", "movie")}  # mixed holds both shows and movies
OPTION_CHOICES = {"agent": ("tmdb", "local"), "visibility": ("all", "search", "hidden")}


def _library_view(lib: dict) -> dict:
    lib["folders"] = scanner.library_roots(lib["id"]) or [lib["path"]]
    lib["options"] = scanner.library_options(lib)
    tops = TOP_TYPES[lib["type"]]
    ph = ",".join("?" * len(tops))
    lib["item_count"] = db.q1(f"SELECT COUNT(*) AS c FROM items WHERE library_id = ? AND type IN ({ph}) AND missing = 0", (lib["id"], *tops))["c"]
    lib["reachable"] = all(shares.path_available_cached(f) for f in lib["folders"])
    lib["blocked_by"] = next((n for n in (shares.blocked_by(f) for f in lib["folders"]) if n), None)
    lib["allow_upload"] = bool(lib.get("allow_upload"))
    return lib


@router.get("/libraries")
def api_libraries(all: bool = False, user: dict = Depends(auth.current_user)):
    ids = None if (all and user.get("is_admin")) else allowed_library_ids(user)  # all=1: settings pages of the admin
    return [_library_view(lib) for lib in db.q("SELECT * FROM libraries ORDER BY COALESCE(position, 1000000), name") if ids is None or lib["id"] in ids]


class LibraryOrderBody(BaseModel):
    ids: list[int]


@router.put("/libraries/order")
def api_library_order(body: LibraryOrderBody, user: dict = Depends(auth.admin_user)):
    """Order of the libraries everywhere (sidebar, start page, TV menu, DLNA): the admin moves them with ▲▼."""
    known = {r["id"] for r in db.q("SELECT id FROM libraries")}
    ids = [i for i in body.ids if i in known]
    ids += sorted(known - set(ids))
    for n, i in enumerate(ids):
        db.ex("UPDATE libraries SET position = ? WHERE id = ?", (n, i))
    return {"ok": True}


@router.get("/libraries/meta")
def api_library_meta(user: dict = Depends(auth.current_user)):
    """Choices for the library dialog."""
    return {"types": LIB_TYPES, "scanners": scanner.SCANNER_CHOICES, "default_language": metadata.language()}


class LibraryBody(BaseModel):
    name: str
    type: str
    path: str | None = None  # older clients: one folder
    folders: list[str] | None = None
    language: str | None = None
    options: dict | None = None
    icon: str | None = None


def _clean_folders(folders: list[str]) -> list[str]:
    out = []
    for f in folders:
        f = (f or "").strip().rstrip("/") or "/"
        if f and f not in out:
            out.append(f)
    if not out:
        raise HTTPException(400, "Mindestens einen Ordner hinzufügen")
    for f in out:
        if not shares.path_available(f):
            raise HTTPException(400, f"Pfad nicht gefunden oder Freigabe nicht eingebunden: {f}")
    return out


def _clean_options(lib_type: str, options: dict | None, current: dict | None = None) -> str:
    base = scanner.library_options({"type": lib_type, "options": json.dumps(current or {})})
    for k, v in (options or {}).items():
        if k not in base:
            continue
        if k in ("trailers", "auto_scan", "auto_optimize"):
            v = bool(v)
        elif k == "audiobook":
            v = None if v is None else bool(v)
        elif k == "scanner" and v not in scanner.SCANNER_CHOICES[lib_type]:
            v = scanner.DEFAULT_SCANNER[lib_type]
        elif k in OPTION_CHOICES and v not in OPTION_CHOICES[k]:
            raise HTTPException(400, f"Ungültiger Wert für {k}")
        elif k == "rating_country":
            v = str(v or "").upper()[:2]
        base[k] = v
    if base["scanner"] not in scanner.SCANNER_CHOICES[lib_type]:
        base["scanner"] = scanner.DEFAULT_SCANNER[lib_type]
    return json.dumps(base)


def _set_folders(lib_id: int, folders: list[str]) -> None:
    for f in folders:
        other = db.q1("SELECT l.name FROM library_folders f JOIN libraries l ON l.id = f.library_id WHERE f.path = ? AND f.library_id != ?", (f, lib_id))
        if other:
            raise HTTPException(400, f"Der Ordner {f} gehört schon zur Mediathek „{other['name']}“")
    db.ex(f"DELETE FROM library_folders WHERE library_id = ? AND path NOT IN ({','.join('?' * len(folders))})", (lib_id, *folders))
    for f in folders:
        db.ex("INSERT OR IGNORE INTO library_folders(library_id, path) VALUES(?,?)", (lib_id, f))
    db.ex("UPDATE libraries SET path = ? WHERE id = ?", (folders[0], lib_id))


@router.post("/libraries")
def api_add_library(body: LibraryBody, user: dict = Depends(auth.admin_user)):
    if body.type not in ALL_TYPES:
        raise HTTPException(400, "Unbekannter Mediathek-Typ")
    if not body.name.strip():
        raise HTTPException(400, "Name fehlt")
    folders = _clean_folders(body.folders if body.folders is not None else [body.path or ""])
    for f in folders:
        other = db.q1("SELECT l.name FROM library_folders f JOIN libraries l ON l.id = f.library_id WHERE f.path = ?", (f,))
        if other:
            raise HTTPException(400, f"Der Ordner {f} gehört schon zur Mediathek „{other['name']}“")
    lib_id = db.ex("INSERT INTO libraries(name, type, path, language, options, created_at) VALUES(?,?,?,?,?,?)",
                   (body.name.strip(), body.type, folders[0], (body.language or "").strip() or None,
                    _clean_options(body.type, body.options), db.now()))
    _set_folders(lib_id, folders)
    if body.icon is not None:
        db.ex("UPDATE libraries SET icon = ? WHERE id = ?", (body.icon.strip() or None, lib_id))
    scanner.scan_async(lib_id)
    return {"id": lib_id}


@router.delete("/libraries/{lib_id}")
def api_delete_library(lib_id: int, user: dict = Depends(auth.admin_user)):
    for row in db.q("SELECT id FROM items WHERE library_id = ?", (lib_id,)):
        metadata.delete_images(row["id"])
    db.ex("DELETE FROM libraries WHERE id = ?", (lib_id,))
    return {"ok": True}


class LibraryUpdateBody(BaseModel):
    name: str | None = None
    type: str | None = None
    folders: list[str] | None = None
    language: str | None = None
    options: dict | None = None
    allow_upload: bool | None = None
    icon: str | None = None


@router.put("/libraries/{lib_id}")
def api_update_library(lib_id: int, body: LibraryUpdateBody, user: dict = Depends(auth.admin_user)):
    """Edit a library. A type or scanner change drops the items and rescans, new folders trigger a scan."""
    lib = db.q1("SELECT * FROM libraries WHERE id = ?", (lib_id,))
    if not lib:
        raise HTTPException(404, "Bibliothek nicht gefunden")
    if body.type and body.type not in ALL_TYPES:
        raise HTTPException(400, "Unbekannter Mediathek-Typ")
    new_type = body.type or lib["type"]
    old_opts = scanner.library_options(lib)
    if body.name and body.name.strip():
        db.ex("UPDATE libraries SET name = ? WHERE id = ?", (body.name.strip(), lib_id))
    if body.language is not None:
        db.ex("UPDATE libraries SET language = ? WHERE id = ?", (body.language.strip() or None, lib_id))
    if body.allow_upload is not None:
        db.ex("UPDATE libraries SET allow_upload = ? WHERE id = ?", (int(body.allow_upload), lib_id))
    if body.icon is not None:
        db.ex("UPDATE libraries SET icon = ? WHERE id = ?", (body.icon.strip() or None, lib_id))
    rescan_needed = False
    if body.folders is not None:
        folders = _clean_folders(body.folders)
        rescan_needed = set(folders) != set(scanner.library_roots(lib_id))
        _set_folders(lib_id, folders)
    keep = {k: v for k, v in old_opts.items() if k != "scanner"} if new_type != lib["type"] else old_opts
    db.ex("UPDATE libraries SET options = ? WHERE id = ?", (_clean_options(new_type, body.options, keep), lib_id))
    new_opts = scanner.library_options(db.q1("SELECT * FROM libraries WHERE id = ?", (lib_id,)))
    if new_type != lib["type"] or new_opts["scanner"] != old_opts["scanner"]:
        for row in db.q("SELECT id FROM items WHERE library_id = ?", (lib_id,)):
            metadata.delete_images(row["id"])
        db.ex("DELETE FROM items WHERE library_id = ?", (lib_id,))
        db.ex("UPDATE libraries SET type = ?, last_scan = NULL WHERE id = ?", (new_type, lib_id))
        rescan_needed = True
    elif new_opts["agent"] == "tmdb" and old_opts["agent"] != "tmdb":
        rescan_needed = True
    elif new_opts["rating_country"] != old_opts["rating_country"] or (body.language is not None and (body.language.strip() or None) != lib["language"]):
        db.ex("UPDATE items SET metadata_fetched = 0 WHERE library_id = ?", (lib_id,))  # refetch texts/ratings
        rescan_needed = True
    rescan = scanner.scan_async(lib_id) if rescan_needed else False
    return {"ok": True, "rescan": rescan}


class LibraryUsersBody(BaseModel):
    user_ids: list[int] | None = None  # None = alle Benutzer


@router.put("/libraries/{lib_id}/users")
def api_library_users(lib_id: int, body: LibraryUsersBody, user: dict = Depends(auth.admin_user)):
    """Set which users may see this library (the inverse of each user's allowed_libraries). None = everyone."""
    if not db.q1("SELECT 1 FROM libraries WHERE id = ?", (lib_id,)):
        raise HTTPException(404, "Mediathek nicht gefunden")
    all_libs = [r["id"] for r in db.q("SELECT id FROM libraries")]
    chosen = set(body.user_ids) if body.user_ids is not None else None
    for u in db.q("SELECT id, allowed_libraries FROM users"):  # admins included: they may hide a library from themselves
        allowed = json.loads(u["allowed_libraries"]) if u["allowed_libraries"] else None  # None = all
        sees = allowed is None or lib_id in allowed
        should = chosen is None or u["id"] in chosen
        if should and not sees:
            allowed = sorted(set(allowed) | {lib_id})
        elif not should and sees:
            allowed = [x for x in (all_libs if allowed is None else allowed) if x != lib_id]
        else:
            continue
        db.ex("UPDATE users SET allowed_libraries = ? WHERE id = ?", (json.dumps(allowed), u["id"]))
    return {"ok": True}


@router.get("/library-rev")
def api_library_rev(user: dict = Depends(auth.current_user)):
    """A token that changes whenever the library content changes (items added, removed, or moved = marked missing).
    Clients poll this and reload themselves when it changes, so a scan propagates to every device without a manual refresh."""
    r = db.q1("SELECT COUNT(*) AS c, COALESCE(SUM(missing), 0) AS m, COALESCE(MAX(added_at), 0) AS a FROM items") or {}
    lib = db.q1("SELECT COUNT(*) AS n, COALESCE(MAX(created_at), 0) AS t FROM libraries") or {}
    return {"rev": f"{r.get('c', 0)}:{r.get('m', 0)}:{r.get('a', 0)}:{lib.get('n', 0)}:{lib.get('t', 0)}"}


@router.get("/upload/targets")
def api_upload_targets(user: dict = Depends(auth.current_user)):
    """Libraries the current user may upload into (empty if they have no upload right)."""
    return [{"id": l["id"], "name": l["name"], "type": l["type"], **upload.disk(l)} for l in upload.upload_libraries(user)]


@router.get("/upload/offset")
def api_upload_offset(lib: int, name: str, size: int, user: dict = Depends(auth.current_user)):
    """Bytes already received for a (resumable) upload, so the client knows where to continue."""
    library = db.q1("SELECT * FROM libraries WHERE id = ?", (lib,))
    if not upload.can_upload_to(user, library):
        raise HTTPException(403, "Kein Upload-Recht für diese Mediathek")
    return {"offset": upload.current_offset(library, user, name, size)}


@router.put("/upload/data")
async def api_upload_data(lib: int, name: str, size: int, request: Request, kind: str = "movie",
                          user: dict = Depends(auth.current_user)):
    """Append the streamed body at the current offset (header Upload-Offset). When the file is complete it is
    moved into the library and a scan is started. A 409 means the offset was stale - re-query /upload/offset.
    'name' may contain folders (whole folder uploads keep their structure); 'kind' (movie/tv) picks the
    Filme/Serien bucket inside a mixed library."""
    library = db.q1("SELECT * FROM libraries WHERE id = ?", (lib,))
    if not upload.can_upload_to(user, library):
        raise HTTPException(403, "Kein Upload-Recht für diese Mediathek")
    if not upload.is_video(name):
        raise HTTPException(400, "Nur Videodateien erlaubt")
    if kind not in upload.KINDS:
        raise HTTPException(400, "Unbekannte Art (movie/tv)")
    if size <= 0 or (upload.MAX_BYTES and size > upload.MAX_BYTES):
        raise HTTPException(400, "Datei zu groß")
    start = int(request.headers.get("upload-offset", "0") or "0")
    tmp = upload.tmp_path(library, user, name, size)
    await run_in_threadpool(tmp.parent.mkdir, parents=True, exist_ok=True)
    cur = await run_in_threadpool(lambda: tmp.stat().st_size if tmp.exists() else 0)
    if start != cur:
        raise HTTPException(409, f"Offset veraltet (aktuell {cur})")
    # The client sends the file in pieces (one request per chunk). Writes go to a worker thread in blocks of a few
    # MB, so a slow share never stalls the event loop (and with it every other request of the server).
    written, buf = cur, bytearray()
    try:
        async for chunk in request.stream():
            if not chunk:
                continue
            buf += chunk[: size - written - len(buf)]
            if len(buf) >= UPLOAD_BLOCK:
                written = await run_in_threadpool(upload.append, tmp, bytes(buf)); buf.clear()
            if written + len(buf) >= size:
                break
    except ClientDisconnect:
        log.info("Upload unterbrochen nach %s Bytes: %s (%s)", written + len(buf), name, user.get("username"))
    if buf:
        written = await run_in_threadpool(upload.append, tmp, bytes(buf))
    if written >= size:
        await run_in_threadpool(upload.finalize, library, user, name, tmp, kind)
        upload.schedule_scan(lib)
        return {"done": True, "received": written}
    return {"done": False, "received": written}


@router.post("/libraries/{lib_id}/scan")
def api_scan_library(lib_id: int, user: dict = Depends(auth.admin_user)):
    folders = scanner.library_roots(lib_id)
    bad = shares.broken()
    names = [shares.blocked_by(f, bad) for f in folders]
    if folders and all(names):  # nothing of it reachable: a scan would find nothing
        raise HTTPException(409, shares.blocked_message(names[0]))
    return {"started": scanner.scan_async(lib_id)}


@router.post("/scan")
def api_scan_all(user: dict = Depends(auth.admin_user)):
    return {"started": scanner.scan_async()}


@router.get("/scan/status")
def api_scan_status(user: dict = Depends(auth.current_user)):
    return scanner.scan_state


@router.get("/browse")
def api_browse(path: str = "/", user: dict = Depends(auth.admin_user)):
    """Folder browser for the library setup UI (local file system incl. mounted shares)."""
    p = Path(path)
    if not p.is_dir():
        raise HTTPException(404, "Kein Verzeichnis")
    try:
        dirs = shares.list_dirs(p)
    except PermissionError:
        raise HTTPException(403, "Keine Berechtigung")
    return {"path": str(p), "parent": str(p.parent) if p != p.parent else None, "dirs": [d["path"] for d in dirs], "entries": dirs}


# ---------------------------------------------------------------- network browser (hosts -> shares -> folders)

class MoveMediaBody(BaseModel):
    paths: list[str]
    target: str
    arr: dict | None = None  # per Sonarr/Radarr id: {"mode": "path", "path": "…"} or {"mode": "skip"}
    check_id: str | None = None  # the dialog asks for the steps of the running check under this id


class MoveMkdirBody(BaseModel):
    path: str
    name: str


@router.get("/move/places")
def api_move_places(library_id: int | None = None, user: dict = Depends(auth.admin_user)):
    """The libraries and, for one of them, the places the two panes offer (its folders, mounted shares, other libraries)."""
    from .. import mover  # noqa: PLC0415
    return mover.places(library_id)


@router.get("/move/browse")
def api_move_browse(path: str, quick: bool = False, user: dict = Depends(auth.admin_user)):
    """One pane: folders and files in path, with what Laterna knows about them (title, size, Sonarr/Radarr).
    quick: only from Laterna's database, without asking the NAS (shown at once, then completed)."""
    from .. import mover  # noqa: PLC0415
    try:
        return mover.browse(path, quick)
    except (RuntimeError, ValueError) as e:
        raise HTTPException(400, str(e))


@router.post("/move/mkdir")
def api_move_mkdir(body: MoveMkdirBody, user: dict = Depends(auth.admin_user)):
    from .. import mover  # noqa: PLC0415
    try:
        return {"path": mover.mkdir(body.path, body.name)}
    except (RuntimeError, ValueError) as e:
        raise HTTPException(400, str(e))


@router.post("/move/check")
def api_move_check(body: MoveMediaBody, user: dict = Depends(auth.admin_user)):
    """Dry run: what would stop moving these folders/files into target (space, write access, Sonarr/Radarr see it?)."""
    from .. import mover  # noqa: PLC0415
    return mover.check(body.paths, body.target, choices=body.arr, check_id=body.check_id)


@router.get("/move/check/progress")
def api_move_check_progress(id: str, user: dict = Depends(auth.admin_user)):
    """The steps of a running check (target, entries, Sonarr/Radarr login and where they see the target)."""
    from .. import mover  # noqa: PLC0415
    return mover.check_progress(id)


@router.post("/move/start")
def api_move_start(body: MoveMediaBody, user: dict = Depends(auth.admin_user)):
    from .. import mover  # noqa: PLC0415
    try:
        return mover.start(body.paths, body.target, body.arr)
    except RuntimeError as e:
        raise HTTPException(409, str(e))


@router.get("/move/status")
def api_move_status(user: dict = Depends(auth.admin_user)):
    from .. import mover  # noqa: PLC0415
    return mover.status()


@router.post("/move/cancel")
def api_move_cancel(user: dict = Depends(auth.admin_user)):
    from .. import mover  # noqa: PLC0415
    mover.cancel()
    return mover.status()


class NetHostBody(BaseModel):
    host: str
    username: str | None = None
    password: str | None = None
    domain: str | None = None


class ProbeBody(NetHostBody):
    type: str  # smb | nfs
    share: str
    options: str | None = None


class AdoptBody(BaseModel):
    name: str | None = None
    subpath: str = ""
    read_only: bool = True


@router.get("/network/hosts")
async def api_network_hosts(request: Request, subnet: str | None = None, user: dict = Depends(auth.admin_user)):
    """Scan for SMB/NFS servers in the LAN (given subnet, or the networks of known shares and of the browser)."""
    subnets = [subnet] if subnet else shares.candidate_subnets(request.client.host if request.client else None)
    hosts = await shares.scan_hosts(subnets) if subnets else []
    known = shares.known_hosts()
    for h in hosts:
        h["known"] = h["ip"] in known or h.get("name", "") in known
    return {"subnets": subnets, "hosts": hosts, "known": known}


@router.post("/network/shares")
def api_network_shares(body: NetHostBody, user: dict = Depends(auth.admin_user)):
    """List SMB shares and NFS exports of one host. auth_required=True means: ask for SMB credentials and retry."""
    host = body.host.strip()
    if not host:
        raise HTTPException(400, "Host fehlt")
    out = {"host": host, "smb": [], "nfs": [], "auth_required": False, "errors": {}}
    try:
        out["smb"] = shares.list_smb_shares(host, body.username, body.password, body.domain)
    except shares.AuthRequired as e:
        out["auth_required"] = True
        out["errors"]["smb"] = str(e)
    except RuntimeError as e:
        out["errors"]["smb"] = str(e)
    try:
        out["nfs"] = shares.list_nfs_exports(host)
    except RuntimeError as e:
        out["errors"]["nfs"] = str(e)
    existing = {(s["host"], s["type"], s["share"].strip("/")): s for s in shares.list_shares()}
    for kind in ("smb", "nfs"):
        for sh in out[kind]:
            ex = existing.get((host, kind, sh["name"].strip("/")))
            sh["existing"] = {"id": ex["id"], "name": ex["name"], "mount_point": ex["mount_point"], "mounted": ex["mounted"]} if ex else None
    return out


@router.post("/network/probe")
def api_probe_open(body: ProbeBody, user: dict = Depends(auth.admin_user)):
    """Temporarily mount a share (read-only) so its folders can be browsed before saving it."""
    if body.type not in ("smb", "nfs"):
        raise HTTPException(400, "Typ muss smb oder nfs sein")
    cap = shares.capability()
    if not cap["mount_capable"]:
        raise HTTPException(409, "Einbinden nicht möglich: " + " · ".join(cap["problems"]))
    try:
        r = shares.probe_open(body.model_dump())
    except RuntimeError as e:
        raise HTTPException(400, str(e))
    return r | shares.probe_browse(r["token"])


@router.get("/network/probe/{token}")
def api_probe_browse(token: str, path: str = "", user: dict = Depends(auth.admin_user)):
    try:
        return shares.probe_browse(token, path)
    except KeyError:
        raise HTTPException(404, "Vorschau abgelaufen, bitte Freigabe erneut öffnen")
    except FileNotFoundError:
        raise HTTPException(404, "Kein Verzeichnis")
    except PermissionError as e:
        raise HTTPException(403, str(e) or "Keine Berechtigung")


@router.delete("/network/probe/{token}")
def api_probe_close(token: str, user: dict = Depends(auth.admin_user)):
    shares.probe_close(token)
    return {"ok": True}


@router.post("/network/probe/{token}/adopt")
def api_probe_adopt(token: str, body: AdoptBody, user: dict = Depends(auth.admin_user)):
    """Save the probed share permanently and return the chosen folder's path under the mount root."""
    try:
        return shares.probe_adopt(token, body.name, body.subpath, body.read_only)
    except KeyError:
        raise HTTPException(404, "Vorschau abgelaufen, bitte Freigabe erneut öffnen")
    except (ValueError, PermissionError, RuntimeError) as e:
        raise HTTPException(400, str(e))


# ---------------------------------------------------------------- base folder -> subfolders as libraries

@router.get("/folders/assign")
def api_folder_assign_view(path: str, user: dict = Depends(auth.admin_user)):
    """Subfolders of a base folder (e.g. a mounted NAS share) with their current library and a suggested type."""
    p = Path(path)
    if not p.is_dir() or not shares.path_available(path):
        raise HTTPException(400, f"Ordner nicht erreichbar: {path}")
    used = {r["path"]: r for r in db.q("SELECT f.path, l.id, l.name, l.type FROM library_folders f JOIN libraries l ON l.id = f.library_id")}
    dirs = []
    for d in shares.list_dirs(p):
        full = str(p / d["name"])
        lib = used.get(full)
        dirs.append({"name": d["name"], "path": full, "library": {k: lib[k] for k in ("id", "name", "type")} if lib else None,
                     "suggested": scanner.suggest_type(d["name"]),
                     "has_subdirs": any(True for _ in shares.list_dirs(Path(full))[:1])})
    share = next((s for s in shares.list_shares() if path == s["mount_point"] or path.startswith(s["mount_point"] + "/")), None)
    return {"path": str(p), "parent": str(p.parent) if str(p) != "/" else None, "dirs": dirs,
            "self_library": ({k: used[str(p)][k] for k in ("id", "name", "type")} if str(p) in used else None),
            "share": {"id": share["id"], "name": share["name"], "mount_point": share["mount_point"]} if share else None}


class FolderAssignment(BaseModel):
    path: str
    type: str
    name: str | None = None


class FolderAssignBody(BaseModel):
    assignments: list[FolderAssignment]


@router.post("/folders/assign")
def api_folder_assign(body: FolderAssignBody, user: dict = Depends(auth.admin_user)):
    """Create one library per assigned subfolder (folders that already belong to a library are skipped)."""
    created, skipped = [], []
    for a in body.assignments:
        if a.type not in ALL_TYPES:
            raise HTTPException(400, f"Unbekannter Typ: {a.type}")
        path = a.path.rstrip("/") or "/"
        if db.q1("SELECT 1 FROM library_folders WHERE path = ?", (path,)):
            skipped.append(path)
            continue
        if not shares.path_available(path):
            raise HTTPException(400, f"Ordner nicht erreichbar: {path}")
        name = (a.name or Path(path).name or LIB_TYPES[0]).strip()[:60]
        lib_id = db.ex("INSERT INTO libraries(name, type, path, options, created_at) VALUES(?,?,?,?,?)",
                       (name, a.type, path, _clean_options(a.type, None), db.now()))
        _set_folders(lib_id, [path])
        created.append({"id": lib_id, "name": name, "type": a.type, "path": path})
    if created:
        scanner.scan_many_async([c["id"] for c in created])
    return {"created": created, "skipped": skipped}


# ---------------------------------------------------------------- network shares (SMB / NFS)

class ShareBody(BaseModel):
    name: str
    type: str  # smb | nfs
    host: str
    share: str  # SMB share name or NFS export path
    username: str | None = None
    password: str | None = None
    domain: str | None = None
    read_only: bool = True
    options: str | None = None
    mount_name: str | None = None  # folder under the mount root; empty = from the name


class ShareUpdateBody(BaseModel):
    name: str | None = None
    type: str | None = None
    host: str | None = None
    share: str | None = None
    username: str | None = None
    password: str | None = None  # empty/None = keep existing
    domain: str | None = None
    read_only: bool | None = None
    options: str | None = None
    mount_name: str | None = None  # changed: mounted there instead, the paths of its libraries and titles follow


def _share_or_404(share_id: int) -> dict:
    s = shares.get(share_id)
    if not s:
        raise HTTPException(404, "Freigabe nicht gefunden")
    return s


def _share_view(share_id: int) -> dict:
    return next(s for s in shares.list_shares() if s["id"] == share_id)


@router.get("/shares")
def api_shares(user: dict = Depends(auth.admin_user)):
    return {"capability": shares.capability(), "shares": shares.list_shares()}


@router.post("/shares")
def api_add_share(body: ShareBody, user: dict = Depends(auth.admin_user)):
    if body.type not in ("smb", "nfs"):
        raise HTTPException(400, "type muss smb oder nfs sein")
    if not body.name.strip() or not body.host.strip() or not body.share.strip():
        raise HTTPException(400, "Name, Host und Freigabe sind Pflicht")
    try:
        s = shares.create(body.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e))
    err = shares.try_mount(s)
    return {"id": s["id"], "mounted": err is None, "error": err, "share": _share_view(s["id"])}


@router.put("/shares/{share_id}")
def api_update_share(share_id: int, body: ShareUpdateBody, user: dict = Depends(auth.admin_user)):
    """Save a share and mount it again. The share is unmounted meanwhile: a running scan would take everything on it
    for missing, so it is stopped first (and started again afterwards). A new mount folder moves Laterna's paths of
    the libraries and titles on it along. Each step is reported under GET /shares/{id}/progress."""
    s = _share_or_404(share_id)
    if body.type is not None and body.type not in ("smb", "nfs"):
        raise HTTPException(400, "type muss smb oder nfs sein")
    new_name = (body.mount_name or "").strip()
    rename = bool(new_name) and new_name != s["slug"]
    if rename:
        try:
            new_name = shares.check_mount_name(new_name, share_id)
        except ValueError as e:
            raise HTTPException(400, str(e))
    data = body.model_dump(exclude_unset=True)
    mp = shares.mount_point(s)
    if not rename and shares.is_mounted(mp) and shares.needs_remount_only(s, data):
        # only the name or "nur lesen" changed: the share stays mounted (remount), the files never disappear - a
        # running scan can go on
        s = shares.update(s, data)
        flip = shares.mounted_read_only(mp) not in (None, shares._wants_ro(s))
        op = _share_ops[share_id] = {"steps": ["Schreibschutz umschalten" if flip else "Speichern"], "step": 0,
                                     "detail": str(mp), "done": False, "error": None}
        try:
            if flip:
                shares.set_read_only(s)
            op.update(step=1, done=True, detail="")
            shares._set_error(share_id, None)
            return {"mounted": True, "error": None, "moved": None, "rescan": False, "remounted": flip, "share": _share_view(share_id)}
        except RuntimeError as e:  # the kernel won't switch it in place: mount anew below
            log.warning("Freigabe %s: %s – binde neu ein", s["name"], e)
    steps = ["Suchlauf anhalten", "Freigabe trennen", "Einbinden"] + (["Pfade der Mediatheken und Titel umschreiben"] if rename else [])
    op = _share_ops[share_id] = {"steps": steps, "step": 0, "detail": "", "done": False, "error": None}
    from .. import scanner  # noqa: PLC0415
    rescan = scanner.cancel_scan()
    op["detail"] = "Der laufende Suchlauf wird abgebrochen und danach neu gestartet" if rescan else ""
    if not scanner._scan_lock.acquire(timeout=300):
        op.update(done=True, error="Der Suchlauf hält nicht an")
        raise HTTPException(409, "Der Suchlauf hält nicht an – bitte unter „Scannen & Aktualisieren“ abbrechen und erneut speichern")
    moved = None
    try:
        old_mp = shares.mount_point(s)
        op.update(step=1, detail=str(old_mp))
        try:
            shares.unmount(s)
        except RuntimeError as e:
            op.update(done=True, error=str(e))
            raise HTTPException(409, str(e))
        s = shares.update(s, body.model_dump(exclude_unset=True))
        if rename:
            db.ex("UPDATE shares SET slug = ? WHERE id = ?", (new_name, share_id))
            s = shares.get(share_id)
        op.update(step=2, detail=str(shares.mount_point(s)))
        err = shares.try_mount(s)
        if err and rename:  # back to the old folder: Laterna's paths stay valid
            db.ex("UPDATE shares SET slug = ? WHERE id = ?", (old_mp.name, share_id))
            shares.try_mount(shares.get(share_id))
            msg = f"Unter dem neuen Einbindeordner nicht einbindbar, es bleibt bei {old_mp}: {err}"
            op.update(done=True, error=msg)
            raise HTTPException(400, msg)
        if rename:
            op.update(step=3, detail=f"{old_mp} → {shares.mount_point(s)}")
            moved = shares.repath_prefix(str(old_mp), str(shares.mount_point(s)))
            try:
                old_mp.rmdir()
            except OSError:
                pass
    finally:
        scanner._scan_lock.release()
    if rescan:
        scanner.scan_async()
    op.update(step=len(steps), done=True, error=err, detail="")
    return {"mounted": err is None, "error": err, "moved": moved, "rescan": rescan, "share": _share_view(share_id)}


_share_ops: dict[int, dict] = {}  # share id -> the steps of the last save (for the progress window)


@router.get("/shares/{share_id}/progress")
def api_share_progress(share_id: int, user: dict = Depends(auth.admin_user)):
    return _share_ops.get(share_id) or {"steps": [], "step": 0, "detail": "", "done": True, "error": None}


@router.get("/admin/alerts")
def api_admin_alerts(user: dict = Depends(auth.admin_user)):
    """Problems the admin should see on every page: network shares that are not connected, outside services
    (TMDB, Sonarr, Radarr, ...) with a wrong key or not answering."""
    from .. import health
    return {"shares": shares.problems(), "services": health.problems(), "pending": not health.checked.is_set()}


@router.post("/admin/alerts/recheck")
def api_admin_alerts_recheck(user: dict = Depends(auth.admin_user)):
    from .. import health
    return {"shares": shares.problems(), "services": health.check_all()}


@router.post("/shares/{share_id}/mount")
def api_mount_share(share_id: int, user: dict = Depends(auth.admin_user)):
    err = shares.try_mount(_share_or_404(share_id))
    if err:
        raise HTTPException(400, err)
    return {"ok": True, "share": _share_view(share_id)}


@router.post("/shares/{share_id}/unmount")
def api_unmount_share(share_id: int, user: dict = Depends(auth.admin_user)):
    try:
        shares.unmount(_share_or_404(share_id))
    except RuntimeError as e:
        raise HTTPException(409, str(e))
    shares._set_error(share_id, None)  # disconnected on purpose: no notice, and the watchdog leaves it alone
    return {"ok": True, "share": _share_view(share_id)}


@router.delete("/shares/{share_id}")
def api_delete_share(share_id: int, user: dict = Depends(auth.admin_user)):
    s = _share_or_404(share_id)
    used = shares.libraries_using(s)
    if used:
        raise HTTPException(409, "Freigabe wird noch von Mediatheken genutzt (zuerst dort entfernen oder umstellen): " + ", ".join(l["name"] for l in used))
    shares.delete(s)
    return {"ok": True}


# ---------------------------------------------------------------- items

def audiobook_library(lib: dict) -> bool:
    """Music library played as audiobooks (chapters, speed, sleep timer, resume): explicit option, else the book icon."""
    flag = scanner.library_options(lib).get("audiobook")
    return bool(flag) if flag is not None else lib.get("type") == "music" and lib.get("icon") == "book"


def _title_logos(items: list[dict]) -> None:
    """title_logo_url for banner titles (streaming layouts show the title lettering); missing ones load in the background."""
    if not items:
        return
    ids = [i["id"] for i in items]
    rows = {r["id"]: r["tl"] for r in db.q(f"SELECT id, json_extract(extra, '$.title_logo') AS tl FROM items WHERE id IN ({','.join('?' * len(ids))})", tuple(ids))}
    for i in items:
        i["title_logo_url"] = metadata.title_logo_url(rows.get(i["id"]))
    missing = [i["id"] for i in items if rows.get(i["id"]) is None and i.get("tmdb_id")]
    if missing:
        metadata.title_logos_async(missing)


def _with_progress(items: list[dict], user_id: int) -> list[dict]:
    if not items:
        return items
    ids = [i["id"] for i in items]
    rows = db.q(f"SELECT * FROM progress WHERE user_id = ? AND item_id IN ({','.join('?' * len(ids))})", (user_id, *ids))
    prog = {r["item_id"]: r for r in rows}
    episode_ids = [i["id"] for i in items if i.get("type") == "episode"]
    if episode_ids:
        ends = db.q(f"SELECT id, CASE WHEN json_valid(extra) THEN json_extract(extra, '$.episode_end') END AS episode_end FROM items WHERE id IN ({','.join('?' * len(episode_ids))})", tuple(episode_ids))
        episode_ends = {r["id"]: r["episode_end"] for r in ends}
    else:
        episode_ends = {}
    for i in items:
        if i.get("type") == "episode":
            i["episode_end"] = episode_ends.get(i["id"])
        p = prog.get(i["id"])
        i["progress"] = {"position": p["position"], "watched": bool(p["watched"])} if p else None
        i["poster_url"] = f"/api/items/{i['id']}/image/poster?v={i['has_poster']}" if i.get("has_poster") else None
        i["backdrop_url"] = f"/api/items/{i['id']}/image/backdrop?v={i['has_backdrop']}" if i.get("has_backdrop") else None
        i["thumb_url"] = f"/api/items/{i['id']}/image/thumb?v={i.get('updated_at') or 0}"  # frame grab, generated on first request
    _child_counts([i for i in items if i.get("type") in ("show", "season")], user_id)
    _season_ratings([i for i in items if i.get("type") in ("show", "season")])
    if episode_ids:
        try:
            replacements.annotate([i for i in items if i.get("type") == "episode"])  # Classic Doctor Who: Animation / Rekonstruktion
        except Exception:  # noqa: BLE001  (darf nie eine Seite kaputt machen)
            log.exception("Ersatzfassungen nicht ermittelbar")
    try:
        completeness.annotate(items)  # gelbes Dreieck: Sonarr/Lidarr kennen fehlende Folgen bzw. Titel
    except Exception:  # noqa: BLE001  (darf nie eine Seite kaputt machen)
        log.exception("Vollständigkeit nicht ermittelbar")
    return items


def _season_ratings(items: list[dict]) -> None:
    """Seasons may have a rating of their own (e.g. the FSK of that season's release). A show then shows the span of
    its seasons ("12–16"); a season without its own rating shows the show's one."""
    for i in items:
        if i["type"] == "show":
            rows = db.q("SELECT age_rating FROM items WHERE parent_id = ? AND type = 'season' AND missing = 0 AND age_rating IS NOT NULL", (i["id"],))
            ages = sorted({r["age_rating"] for r in rows})
            if len(ages) > 1:
                i["rating_range"] = f"{ages[0]}–{ages[-1]}"
        elif i["type"] == "season" and not i.get("content_rating") and i.get("parent_id"):
            p = db.q1("SELECT content_rating FROM items WHERE id = ?", (i["parent_id"],))
            if p and p["content_rating"]:
                i["content_rating"] = p["content_rating"]
                i["rating_inherited"] = True


def _child_counts(items: list[dict], user_id: int) -> None:
    """Episode/season counts and unwatched episodes for show and season cards (badge like Plex)."""
    for i in items:
        if i["type"] == "show":
            r = db.q1("""SELECT COUNT(DISTINCT s.id) AS seasons, COUNT(e.id) AS episodes,
                         SUM(CASE WHEN p.watched = 1 THEN 1 ELSE 0 END) AS watched
                         FROM items s LEFT JOIN items e ON e.parent_id = s.id AND e.type = 'episode' AND e.missing = 0
                         LEFT JOIN progress p ON p.item_id = e.id AND p.user_id = ?
                         WHERE s.parent_id = ? AND s.type = 'season'""", (user_id, i["id"]))
        else:
            r = db.q1("""SELECT COUNT(e.id) AS episodes, SUM(CASE WHEN p.watched = 1 THEN 1 ELSE 0 END) AS watched
                         FROM items e LEFT JOIN progress p ON p.item_id = e.id AND p.user_id = ?
                         WHERE e.parent_id = ? AND e.type = 'episode' AND e.missing = 0""", (user_id, i["id"]))
        i["season_count"] = r.get("seasons")
        i["episode_count"] = r["episodes"] or 0
        i["unwatched_count"] = (r["episodes"] or 0) - (r["watched"] or 0)


# A-Z: films of a series together under the series name (TMDB/Radarr collection), then by year
TITLE_ORDER = ("COALESCE(json_extract(extra, '$.rel.col_sort'), sort_title) ASC, "
               "COALESCE(json_extract(extra, '$.rel.col_order'), year, 9999) ASC, sort_title ASC")


@router.get("/items")
def api_items(request: Request, library_id: int | None = None, type: str | None = None, parent_id: int | None = None,
              search: str | None = None, sort: str = "title", limit: int = 500, offset: int = 0,
              user: dict = Depends(auth.current_user)):
    where, params = ["missing = 0"], []
    acl, acl_p = _acl(user)
    if acl:
        where.append(acl[5:]); params.extend(acl_p)
    if library_id is not None:
        where.append("library_id = ?"); params.append(library_id)
    if type:
        where.append("type = ?"); params.append(type)
    if parent_id == 0:  # top level of a folder-based library
        where.append("parent_id IS NULL")
    elif parent_id is not None:
        where.append("parent_id = ?"); params.append(parent_id)
    if search:
        where.append("title LIKE ?"); params.append(f"%{search}%")
    order = {"title": TITLE_ORDER, "added": "added_at DESC", "year": "year DESC, sort_title ASC",
             "rating": "rating DESC", "episode": "season_number ASC, episode_number ASC",
             "track": "IFNULL(season_number,1) ASC, IFNULL(episode_number,9999) ASC, sort_title ASC",
             "folder": "CASE type WHEN 'folder' THEN 0 ELSE 1 END, sort_title ASC",
             "date": "mtime DESC"}.get(sort, TITLE_ORDER)
    rows = db.q(f"SELECT {ITEM_COLS} FROM items WHERE {' AND '.join(where)} ORDER BY {order} LIMIT ? OFFSET ?", (*params, limit, offset))
    return _with_progress(rows, user["id"])


@router.get("/seen-state")
def api_seen_state(ids: str = "", user: dict = Depends(auth.current_user)):
    """Watched state of the given items for the current user - the web app updates its ✓/eye symbols with it in
    place instead of reloading the page (other tab/window marked something as watched)."""
    idl = list(dict.fromkeys(int(x) for x in ids.split(",") if x.strip().isdigit()))[:1000]
    if not idl:
        return {}
    marks = ",".join("?" * len(idl))
    items = [dict(r) for r in db.q(f"SELECT id, type, duration FROM items WHERE id IN ({marks})", tuple(idl))]
    prog = {r["item_id"]: r for r in db.q(f"SELECT item_id, position, watched FROM progress WHERE user_id = ? AND item_id IN ({marks})",
                                          (user["id"], *idl))}
    for i in items:
        p = prog.get(i["id"])
        i["progress"] = {"position": p["position"], "watched": bool(p["watched"])} if p else None
    _child_counts([i for i in items if i["type"] in ("show", "season")], user["id"])
    return {str(i["id"]): i for i in items}


@router.get("/items/{item_id}")
def api_item(item_id: int, user: dict = Depends(auth.current_user)):
    item = db.q1(f"SELECT {ITEM_COLS}, path, media_info FROM items WHERE id = ?", (item_id,))
    if not item:
        raise HTTPException(404, "Nicht gefunden")
    _check_access(user, item)
    media = db.item_media_info(item)
    item["streams"] = media.get("streams", [])
    item["chapters"] = media.get("chapters", [])
    item["external_subtitles"] = _external_subtitles(item)
    item["filename"] = os.path.basename(item["path"]) if item["path"] else None
    if not user["is_admin"]:
        item.pop("path", None)
    item.pop("media_info", None)
    _with_progress([item], user["id"])
    item["can_direct_play"] = ffmpeg.can_direct_play(item, media, None)
    item["tags"] = media.get("tags", {})
    if item["type"] in ("movie", "show", "season", "episode"):  # the lettering of the film / of the series
        src = item if item["type"] in ("movie", "show") else db.q1("SELECT id, tmdb_id, extra FROM items WHERE id = (SELECT CASE WHEN type = 'season' THEN parent_id ELSE (SELECT parent_id FROM items WHERE id = p.parent_id) END FROM items p WHERE p.id = ?)", (item_id,)) if item["type"] == "episode" else db.q1("SELECT id, tmdb_id, extra FROM items WHERE id = ?", (item["parent_id"],))
        try:
            tl = json.loads((src or {}).get("extra") or "{}").get("title_logo")
        except (ValueError, TypeError):
            tl = None
        item["title_logo_url"] = metadata.title_logo_url(tl)
        if tl is None and src and src.get("tmdb_id"):
            metadata.title_logos_async([src["id"]])
    if item["type"] == "episode":
        item["segments"] = segments.for_item(item_id)  # intro / credits for "überspringen"
    if item["type"] in ("show", "season"):
        # audio tracks of all episodes, so the detail page can sum up the formats ("Dolby Digital 5.1 · 236 Folgen")
        q = ("SELECT media_info FROM items WHERE type = 'episode' AND missing = 0 AND parent_id = ?" if item["type"] == "season" else
             "SELECT e.media_info FROM items e JOIN items s ON s.id = e.parent_id WHERE e.type = 'episode' AND e.missing = 0 AND s.parent_id = ?")
        keep = ("codec", "profile", "title", "channel_layout", "channels", "language")
        rows = [json.loads(r["media_info"] or "{}").get("streams") or [] for r in db.q(q, (item_id,)) if r["media_info"]]
        item["episode_audio"] = [[{k: s.get(k) for k in keep} for s in st if s.get("type") == "audio"] for st in rows]
        subs = {(s.get("language") or "").lower() for st in rows for s in st if s.get("type") == "subtitle"} - {""}
        item["episode_subs"] = sorted(subs, key=lambda c: ({"ger": 0, "deu": 0, "eng": 1}.get(c, 2), c))  # German, English, then the rest
        vq = ("SELECT width, height, video_codec FROM items WHERE type = 'episode' AND missing = 0 AND parent_id = ?" if item["type"] == "season" else
              "SELECT e.width, e.height, e.video_codec FROM items e JOIN items s ON s.id = e.parent_id WHERE e.type = 'episode' AND e.missing = 0 AND s.parent_id = ?")
        item["episode_video"] = [dict(r) for r in db.q(vq, (item_id,)) if r["height"]]
    if item["type"] in ("show", "season", "artist", "album"):
        try:
            item["incomplete_detail"] = completeness.details(item)
        except Exception:  # noqa: BLE001
            log.exception("Fehlliste nicht ermittelbar")
    if item["type"] in ("show", "season", "artist", "album", "folder"):
        order = {"album": "IFNULL(season_number,1), IFNULL(episode_number,9999), sort_title", "artist": "year DESC, sort_title",
                 "folder": "CASE type WHEN 'folder' THEN 0 ELSE 1 END, sort_title"}.get(item["type"], "season_number, episode_number, sort_title")
        item["children"] = _with_progress(db.q(
            f"SELECT {ITEM_COLS} FROM items WHERE parent_id = ? AND missing = 0 ORDER BY {order}", (item_id,)), user["id"])
        if item["type"] == "album":
            rows = {r["id"]: r for r in db.q("SELECT id, path, media_info FROM items WHERE parent_id = ?", (item_id,))}
            for c in item["children"]:
                r = rows.get(c["id"])
                c["direct_audio"] = bool(r and r["path"]) and _browser_plays_audio({**c, "path": r["path"]})
                c["chapters"] = db.item_media_info(r).get("chapters", []) if r else []  # audiobooks: m4b chapter marks
    if item["parent_id"]:
        parent = db.q1("SELECT id, title, type, parent_id FROM items WHERE id = ?", (item["parent_id"],))
        item["parent"] = parent
        if parent and parent["parent_id"]:
            item["show"] = db.q1("SELECT id, title, type FROM items WHERE id = ?", (parent["parent_id"],))
    lib = db.q1("SELECT id, name, type, options, icon FROM libraries WHERE id = ?", (item["library_id"],))
    if lib:
        lib["audiobook"] = audiobook_library(lib)
        lib.pop("options", None)
    item["library"] = lib
    item["in_watchlist"] = bool(db.q1("SELECT 1 FROM watchlist WHERE user_id = ? AND item_id = ?", (user["id"], item_id)))
    try:
        item["extra"] = json.loads(db.q1("SELECT extra FROM items WHERE id = ?", (item_id,))["extra"] or "{}")
    except ValueError:
        item["extra"] = {}
    r = db.q1("SELECT AVG(stars) AS avg, COUNT(*) AS n FROM ratings WHERE item_id = ? AND stars IS NOT NULL", (item_id,))
    mine = db.q1("SELECT stars, review FROM ratings WHERE item_id = ? AND user_id = ?", (item_id, user["id"]))
    item["user_rating"] = {"avg": round(r["avg"], 1) if r["avg"] else None, "count": r["n"], "mine": mine}
    if item["type"] == "show":  # "Aktuell": next episode to watch (first unwatched, or in progress)
        item["up_next"] = db.q1("""SELECT e.id, e.title, e.season_number, e.episode_number, p.position,
                                   CASE WHEN json_valid(e.extra) THEN json_extract(e.extra, '$.episode_end') END AS episode_end FROM items e JOIN items s ON s.id = e.parent_id
                                   LEFT JOIN progress p ON p.item_id = e.id AND p.user_id = ?
                                   WHERE s.parent_id = ? AND e.missing = 0 AND IFNULL(p.watched, 0) = 0
                                   ORDER BY s.season_number, e.episode_number LIMIT 1""", (user["id"], item_id))
    if item["type"] in ("show", "season"):
        _child_counts([item], user["id"])
    item["watched_by"] = _watched_by(item_id, user)
    return item


def history_uids(user: dict) -> set[int]:
    """User ids whose watch history and ratings this user may see: oneself, plus members of the SAME household
    (Laterna Home, or an outside account's own household) who switched sharing on. Never other households."""
    if user["is_admin"]:  # the server owner sees every account's activity and ratings
        return {u["id"] for u in db.q("SELECT id FROM users")}
    ids = {user["id"]}
    for u in auth.household_members(user):
        if u["id"] != user["id"] and _prefs(u).get("history_visibility") == "users":
            ids.add(u["id"])
    return ids


def _watched_by(item_id: int, user: dict) -> list[dict]:
    """Household members who share their history and watched this item or one of its episodes."""
    allowed = history_uids(user) - {user["id"]}
    if not allowed:
        return []
    rows = db.q(f"""SELECT u.id, u.username, u.full_name, MAX(p.updated_at) AS at FROM progress p JOIN users u ON u.id = p.user_id
                   WHERE p.watched = 1 AND u.id IN ({','.join('?' * len(allowed))}) AND (p.item_id = ? OR p.item_id IN (SELECT id FROM items WHERE parent_id = ?)
                         OR p.item_id IN (SELECT e.id FROM items e JOIN items s ON e.parent_id = s.id WHERE s.parent_id = ?))
                   GROUP BY u.id ORDER BY at DESC LIMIT 12""", (*allowed, item_id, item_id, item_id))
    return [{"username": r["full_name"] or r["username"].split("@")[0], "at": r["at"]} for r in rows]


def _external_subtitles(item: dict) -> list[dict]:
    if not item.get("path"):
        return []
    p = Path(item["path"])
    out = []
    try:
        for f in p.parent.iterdir():
            if f.suffix.lower() in config.SUBTITLE_EXTENSIONS and f.stem.startswith(p.stem):
                lang = f.stem[len(p.stem):].strip(". -_") or "unbekannt"
                out.append({"name": f.name, "language": lang})
    except OSError:
        pass
    return out


_thumb_sem = threading.Semaphore(3)  # at most three ffmpeg frame grabs at once


def _thumb_source(item_id: int) -> dict | None:
    """The file to grab a frame from: the item itself, the first episode of a show/season,
    the first track of an album/artist (embedded cover) or the first photo/video of a folder."""
    item = db.q1("SELECT id, type, path, duration FROM items WHERE id = ?", (item_id,))
    if not item:
        return None
    if item["type"] == "folder":
        return db.q1("""WITH RECURSIVE sub(id) AS (SELECT ? UNION ALL SELECT i.id FROM items i JOIN sub ON i.parent_id = sub.id)
                        SELECT i.id, i.type, i.path, i.duration FROM items i WHERE i.parent_id IN (SELECT id FROM sub)
                        AND i.type IN ('photo','video') AND i.missing = 0 ORDER BY i.sort_title LIMIT 1""", (item_id,))
    if item["type"] in ("album", "artist"):
        return db.q1("""WITH RECURSIVE sub(id) AS (SELECT ? UNION ALL SELECT i.id FROM items i JOIN sub ON i.parent_id = sub.id)
                        SELECT i.id, i.type, i.path, i.duration FROM items i WHERE i.parent_id IN (SELECT id FROM sub)
                        AND i.type = 'track' AND i.missing = 0 ORDER BY i.season_number, i.episode_number LIMIT 1""", (item_id,))
    if item["path"]:
        return item
    if item["type"] == "show":
        return db.q1("""SELECT e.id, e.type, e.path, e.duration FROM items e JOIN items s ON e.parent_id = s.id
                        WHERE s.parent_id = ? AND e.path IS NOT NULL AND e.missing = 0 ORDER BY s.season_number, e.episode_number LIMIT 1""", (item_id,))
    if item["type"] == "season":
        return db.q1("SELECT id, type, path, duration FROM items WHERE parent_id = ? AND path IS NOT NULL AND missing = 0 ORDER BY episode_number LIMIT 1", (item_id,))
    return None


@router.get("/items/{item_id}/image/{kind}")
def api_item_image(item_id: int, kind: str):
    if kind not in ("poster", "backdrop", "thumb"):
        raise HTTPException(404)
    p = metadata.image_path(item_id, kind)
    if kind == "thumb" and not p.exists() and ffmpeg.HW.ffmpeg_found and serverconf.get("thumbnails") != "never":
        src = _thumb_source(item_id)
        if src and not (p.parent / "thumb.failed").exists():
            p.parent.mkdir(parents=True, exist_ok=True)
            at = 0 if src["type"] in ("photo", "track") else min((src["duration"] or 600) * 0.2, 600)
            with _thumb_sem:
                if not p.exists():
                    try:
                        subprocess.run(ffmpeg.thumbnail_command(src["path"], at, str(p), 480 if src["type"] == "photo" else 640),
                                       capture_output=True, timeout=90)
                    except subprocess.TimeoutExpired:
                        pass
            if not p.exists():
                (p.parent / "thumb.failed").touch()  # don't retry on every page view
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(str(p), media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


# ---------------------------------------------------------------- seek previews ("trickplay")
# One small picture every TRICK_STEP seconds, cached on disk, so scrubbing shows pictures at once instead of starting
# an ffmpeg per picture. Generated in the background when playback starts, by jumping to each spot (keyframe only),
# which reads a few MB per picture instead of the whole file from the NAS.
TRICK_DIR = config.TRANSCODE_DIR / "trickplay"
TRICK_STEP = 10
TRICK_WIDTH = 480
TRICK_MAX_BYTES = 3 * 1024 ** 3
TRICK_WORKERS = 2  # pictures generated at the same time per title
_trick_lock = threading.Lock()
_trick_jobs: dict[int, float] = {}  # item id -> last time someone played/scrubbed it (generator stops when idle)


def _grab_frame(path: str, at: float, width: int) -> bytes | None:
    """Fast still: jump to the keyframe at/before `at` and decode only that one (no frame-accurate decoding)."""
    cmd = [config.FFMPEG_PATH, "-hide_banner", "-loglevel", "error", "-nostdin", "-noaccurate_seek", "-skip_frame", "nokey",
           "-ss", f"{max(0.0, at):.1f}", "-i", path, "-map", "0:v:0", "-frames:v", "1",
           "-vf", f"scale='min({width},iw)':-2", "-q:v", "6", "-f", "image2", "-c:v", "mjpeg", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=20)
    except subprocess.TimeoutExpired:
        return None
    return r.stdout if r.returncode == 0 and r.stdout else None


# ---------------------------------------------------------------- choose the picture of an episode/video (admin)
FRAME_N = 8


def _frames_dir(item_id: int) -> Path:
    return metadata.image_path(item_id, "backdrop").parent / "frames"


@router.post("/items/{item_id}/frames")
def api_make_frames(item_id: int, user: dict = Depends(auth.admin_user)):
    """FRAME_N stills spread over the file, the admin picks one as the picture of the episode."""
    item = db.q1("SELECT id, type, path, duration FROM items WHERE id = ?", (item_id,))
    if not item or item["type"] not in ("episode", "movie", "video") or not item["path"]:
        raise HTTPException(400, "Nur bei Folgen, Filmen und Videos möglich")
    if not ffmpeg.HW.ffmpeg_found:
        raise HTTPException(400, "ffmpeg fehlt")
    dur = float(item["duration"] or 0) or 1500.0
    times = [dur * (i + 1) / (FRAME_N + 1) for i in range(FRAME_N)]
    d = _frames_dir(item_id)
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True, exist_ok=True)
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(4) as pool:
        shots = list(pool.map(lambda t: _grab_frame(item["path"], t, 640), times))
    v = int(time.time())
    out = []
    for i, (t, data) in enumerate(zip(times, shots)):
        if data:
            (d / f"{i}.jpg").write_bytes(data)
            out.append({"n": i, "at": round(t), "url": f"/api/items/{item_id}/frames/{i}.jpg?v={v}"})
    if not out:
        raise HTTPException(500, "Aus der Datei ließen sich keine Standbilder lesen")
    return {"frames": out}


@router.get("/items/{item_id}/frames/{n}.jpg")
def api_frame(item_id: int, n: int, user: dict = Depends(auth.admin_user)):
    p = _frames_dir(item_id) / f"{n}.jpg"
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(str(p), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.post("/items/{item_id}/frames/{n}/use")
def api_use_frame(item_id: int, n: int, user: dict = Depends(auth.admin_user)):
    p = _frames_dir(item_id) / f"{n}.jpg"
    if not p.exists():
        raise HTTPException(404, "Standbild nicht mehr vorhanden, bitte neu erzeugen")
    metadata.store_image(item_id, "backdrop", p.read_bytes())
    shutil.rmtree(_frames_dir(item_id), ignore_errors=True)
    return {"ok": True}


@router.delete("/items/{item_id}/backdrop")
def api_reset_backdrop(item_id: int, user: dict = Depends(auth.admin_user)):
    """Back to the automatic picture: own/chosen picture removed (episodes then show the frame grab, unless TMDB has
    a picture that is not blocked - that one comes with the next metadata update)."""
    metadata.image_path(item_id, "backdrop").unlink(missing_ok=True)
    db.ex("UPDATE items SET has_backdrop = 0 WHERE id = ?", (item_id,))
    return {"ok": True}


def _trick_file(item_id: int, idx: int) -> Path:
    return TRICK_DIR / str(item_id) / f"{idx:05d}.jpg"


def _trick_prune() -> None:
    dirs = sorted((d for d in TRICK_DIR.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime) if TRICK_DIR.exists() else []
    sizes = {d: sum(f.stat().st_size for f in d.glob("*.jpg")) for d in dirs}
    total = sum(sizes.values())
    for d in dirs:
        if total <= TRICK_MAX_BYTES or d.name.isdigit() and int(d.name) in _trick_jobs:
            continue
        shutil.rmtree(d, ignore_errors=True)
        total -= sizes[d]


def _trick_generate(item_id: int, path: str, duration: float, start: float) -> None:
    try:
        n = int(duration // TRICK_STEP) + 1
        # around the current position first, then the rest of the file
        first = int(start // TRICK_STEP)
        order = sorted(range(n), key=lambda i: (i < first, abs(i - first)))
        todo = iter(order)
        todo_lock = threading.Lock()

        def worker() -> None:
            while True:
                with _trick_lock:
                    if time.time() - _trick_jobs.get(item_id, 0) > 1800:  # nobody watching for 30 min
                        return
                with todo_lock:
                    i = next(todo, None)
                if i is None:
                    return
                f = _trick_file(item_id, i)
                if f.exists():
                    continue
                data = _grab_frame(path, i * TRICK_STEP, TRICK_WIDTH)
                if data:
                    f.parent.mkdir(parents=True, exist_ok=True)
                    tmp = f.with_name(f"{f.stem}.{threading.get_ident()}.part")
                    tmp.write_bytes(data)
                    tmp.replace(f)

        pool = [threading.Thread(target=worker, daemon=True) for _ in range(TRICK_WORKERS)]
        for th in pool:
            th.start()
        for th in pool:
            th.join()
    except Exception:
        log.exception("Vorschaubilder für %s fehlgeschlagen", item_id)
    finally:
        with _trick_lock:
            _trick_jobs.pop(item_id, None)
        try:
            _trick_prune()
        except Exception:
            pass


def trick_start(item: dict, start: float = 0.0) -> None:
    """Called when playback starts: (re)starts the background generator for this item."""
    if not item or item["type"] not in ("movie", "episode", "video") or not item.get("path") or not ffmpeg.HW.ffmpeg_found:
        return
    with _trick_lock:
        running = item["id"] in _trick_jobs
        _trick_jobs[item["id"]] = time.time()
    if running:
        return
    duration = float(item.get("duration") or 0)
    if duration <= 0 or not os.path.isfile(item["path"]):
        with _trick_lock:
            _trick_jobs.pop(item["id"], None)
        return
    (TRICK_DIR / str(item["id"])).mkdir(parents=True, exist_ok=True)
    os.utime(TRICK_DIR / str(item["id"]))
    threading.Thread(target=_trick_generate, args=(item["id"], item["path"], duration, start), daemon=True,
                     name=f"trickplay-{item['id']}").start()


@router.get("/items/{item_id}/frame")
def api_item_frame(item_id: int, t: float = 0.0, w: int = 640, user: dict = Depends(auth.current_user)):
    """Still frame at a position: shown by the player while a jump loads and in the scrub strip."""
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    _check_access(user, item)
    if not item or not item["path"] or not os.path.isfile(item["path"]) or not ffmpeg.HW.ffmpeg_found:
        raise HTTPException(404)
    if w <= TRICK_WIDTH:  # previews: from the cache if the generator already has this spot
        idx = int(round(max(0.0, t) / TRICK_STEP))
        f = _trick_file(item_id, idx)
        with _trick_lock:
            if item_id in _trick_jobs:
                _trick_jobs[item_id] = time.time()
        if f.exists():
            return FileResponse(str(f), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})
        trick_start(item, t)
        at, width = idx * TRICK_STEP, TRICK_WIDTH
    else:
        at, width = max(0.0, round(t / 2) * 2), max(160, min(960, w))  # 2 s steps: repeated jumps hit the browser cache
    with _thumb_sem:
        data = _grab_frame(item["path"], at, width)
    if not data:
        raise HTTPException(404)
    if w <= TRICK_WIDTH:
        f = _trick_file(item_id, int(round(at / TRICK_STEP)))
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.with_suffix(".part").write_bytes(data)
            f.with_suffix(".part").replace(f)
        except OSError:
            pass
    return Response(data, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=3600"})


def _file_or_404(item_id: int, user: dict | None = None) -> dict:
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item or not item["path"] or item["type"] == "folder" or not os.path.isfile(item["path"]):
        raise HTTPException(404, "Datei nicht gefunden")
    if user:
        _check_access(user, item)
    return item


@router.get("/items/{item_id}/file")
def api_item_file(item_id: int, download: bool = False, user: dict = Depends(auth.current_user)):
    """Original file (photos in full size, audio for direct play). Range requests are supported."""
    item = _file_or_404(item_id, user)
    mime = mimetypes.guess_type(item["path"])[0] or "application/octet-stream"
    headers = {"Cache-Control": "private, max-age=3600"}
    return FileResponse(item["path"], media_type=mime, headers=headers,
                        filename=os.path.basename(item["path"]) if download else None)


def _browser_plays_audio(item: dict) -> bool:
    ext = Path(item["path"]).suffix.lower()
    return item.get("audio_codec") in config.BROWSER_AUDIO_CODECS and ext in (".mp3", ".m4a", ".m4b", ".aac", ".flac", ".ogg", ".oga", ".opus", ".wav")


@router.get("/items/{item_id}/audio")
def api_item_audio(item_id: int, start: float = 0.0, user: dict = Depends(auth.current_user)):
    """Music playback: original file when the browser can play it, otherwise MP3 transcoded on the fly."""
    item = _file_or_404(item_id, user)
    if _browser_plays_audio(item) and start <= 0:
        return api_item_file(item_id, user=user)
    if not ffmpeg.HW.ffmpeg_found:
        raise HTTPException(503, "ffmpeg nicht verfügbar")
    proc = subprocess.Popen(ffmpeg.audio_transcode_command(item["path"], max(0.0, start)), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def gen():
        try:
            while True:
                data = proc.stdout.read(64 * 1024)
                if not data:
                    break
                yield data
        finally:
            if proc.poll() is None:
                proc.kill()
    return StreamingResponse(gen(), media_type="audio/mpeg", headers={"Cache-Control": "no-store", "X-Laterna-Transcode": "1"})


def _trailer_path(item: dict | None):
    """Local trailer file of a film (next to its file) or a show (in its folder, Trailarr puts it into Trailers/)."""
    if not item:
        return None
    if item["type"] == "movie" and item["path"]:
        return scanner.find_trailer(item["path"])
    if item["type"] == "show" and item["folder"]:
        return scanner.find_trailer_in(Path(item["folder"]))
    return None


@router.get("/items/{item_id}/trailer")
def api_item_trailer(item_id: int, remux: bool = False, user: dict = Depends(auth.current_user)):
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item:
        raise HTTPException(404, "Nicht gefunden")
    _check_access(user, item)
    t = _trailer_path(item)
    if not t:
        raise HTTPException(404, "Kein Trailer")
    if remux:  # Samsung TVs (AVPlay): the Trailarr MP4s keep their index at the end, a Matroska stream plays right away
        return streaming.remux_file(str(t))
    return FileResponse(str(t), media_type=mimetypes.guess_type(str(t))[0] or "video/mp4")


@router.post("/hooks/arr")
async def api_hook_arr(request: Request, token: str = ""):
    """Webhook for Sonarr/Radarr/Lidarr (Settings › Connect › Webhook): after an import, upgrade, rename or delete only
    the affected show/movie folder is rescanned, so Laterna is up to date within seconds."""
    import secrets as _secrets
    if not token or not _secrets.compare_digest(token, scanner.hook_token()):
        raise HTTPException(401, "Token ungültig")
    try:
        body = await request.json()
    except ValueError:
        body = {}
    event = body.get("eventType") or ""
    if event == "Test":
        return {"ok": True, "event": event}
    paths = []
    for key, field in (("series", "path"), ("movie", "folderPath"), ("artist", "path")):
        obj = body.get(key) or {}
        if obj.get(field):
            paths.append(obj[field])
    queued = await run_in_threadpool(scanner.queue_paths, paths)
    log.info("Webhook %s von %s: %s", event, body.get("instanceName") or "?", ", ".join(queued) or "kein Mediathek-Ordner")
    return {"ok": True, "event": event, "queued": queued}


@router.get("/items/{item_id}/trailer/thumb")
def api_item_trailer_thumb(item_id: int):
    """Still from the local trailer for the Extras tab (like /image/thumb: no login, cached next to the metadata)."""
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    t = _trailer_path(item)
    if not t or not ffmpeg.HW.ffmpeg_found:
        raise HTTPException(404)
    p = metadata.image_path(item_id, "trailer")
    try:
        fresh = p.exists() and p.stat().st_mtime >= t.stat().st_mtime
    except OSError:
        fresh = False
    if not fresh:
        data = None
        with _thumb_sem:
            for at in (40, 15, 0):  # past the studio logos; short trailers fall back
                data = _grab_frame(str(t), at, 640)
                if data:
                    break
        if not data:
            raise HTTPException(404)
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            p.with_suffix(".part").write_bytes(data)
            p.with_suffix(".part").replace(p)
        except OSError:
            return Response(data, media_type="image/jpeg")
    return FileResponse(str(p), media_type="image/jpeg", headers={"Cache-Control": "public, max-age=86400"})


def _trailer_for(item: dict) -> dict | None:
    if item["type"] not in ("movie", "show"):
        return None
    lib = db.q1("SELECT * FROM libraries WHERE id = ?", (item["library_id"],))
    if not lib or not scanner.library_options(lib)["trailers"]:
        return None
    t = _trailer_path(item)
    if not t:
        return None
    ext = t.suffix.lower()
    try:
        mtime = int(t.stat().st_mtime)
    except OSError:
        mtime = 0
    return {"url": f"/api/items/{item['id']}/trailer", "name": t.name, "playable": ext in (".mp4", ".m4v", ".webm", ".mov"), "mtime": mtime}


@router.get("/items/{item_id}/related")
def api_item_related(item_id: int, user: dict = Depends(auth.current_user)):
    """Detail page tabs: "Empfehlungen" (own library only: same film series first, then TMDB recommendations and similar
    titles, filled up with titles of matching genres) and "Extras" (local trailer + TMDB videos)."""
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item or item["type"] not in ("movie", "show"):
        raise HTTPException(404, "Nicht gefunden")
    _check_access(user, item)
    rel = metadata.related(item)
    acl, acl_p = _acl(user)
    pool = db.q(f"SELECT {ITEM_COLS}, json_extract(extra, '$.rel.kw') AS kw, json_extract(extra, '$.rel.recs') AS recs, "
                f"json_extract(extra, '$.rel.similar') AS sim, json_extract(extra, '$.studio') AS studio "
                f"FROM items WHERE type IN ('movie','show') AND missing = 0{acl}", acl_p)
    studio = json.loads(item["extra"] or "{}").get("studio")
    for r in pool:
        r["kw"], r["recs"], r["sim"] = (set(json.loads(r[k])) if r[k] else set() for k in ("kw", "recs", "sim"))
    me = {"kw": set(rel.get("kw", [])), "recs": set(rel.get("recs", [])), "sim": set(rel.get("similar", []))}
    # keywords shared by many titles ("based on novel") say little, rare ones ("toy comes to life") a lot
    # measured within the same audience: among animated children's films "computer animation" or "anthropomorphism"
    # are everywhere and must not make Minions a match for Toy Story
    segment = [r for r in pool if r["id"] == item_id or _rel_fits(item, r, loose=True)]
    df: dict[int, int] = {}
    for r in segment:
        for k in r["kw"]:
            df[k] = df.get(k, 0) + 1
    n = max(len(segment), 1)
    idf = {k: math.log(n / c) for k, c in df.items() if c >= 2 and c <= max(2, n * 0.12) and k not in RELATED_KW_STOP}
    w_me = sum(idf.get(k, 0) for k in me["kw"]) or 1
    want, horror = _genre_set(item["genres"]), "Horror" in _genres(item["genres"])
    col = set(rel.get("collection", []))
    first, scored, fallback = [], [], []
    for r in pool:
        if r["id"] == item_id:
            continue
        same_kind = r["type"] == item["type"]
        if same_kind and r["tmdb_id"] in col or _same_series(item["title"], r["title"]):
            first.append(r)  # the film series / other versions - also the show of a film series and vice versa - always, by year
            continue
        linked = same_kind and (r["tmdb_id"] in me["recs"] or item["tmdb_id"] in r["recs"])  # TMDB recommends one for the other
        similar = same_kind and (r["tmdb_id"] in me["sim"] or item["tmdb_id"] in r["sim"])
        if not _rel_fits(item, r, loose=linked) or ("Horror" in _genres(r["genres"])) != horror:
            continue
        shared = sum(idf.get(k, 0) for k in me["kw"] & r["kw"])
        kws = shared / math.sqrt(w_me * (sum(idf.get(k, 0) for k in r["kw"]) or 1))
        g = _genre_set(r["genres"])
        jac = len(g & want) / len(g | want) if g | want else 0
        same_studio = bool(studio) and r["studio"] == studio and same_kind  # Pixar next to Pixar
        if not (linked and (kws > 0 or same_studio) or kws >= RELATED_MIN_KW and jac > 0 or jac >= 0.75 and similar and kws > 0 or same_studio and jac >= 0.5):
            if (same_kind or kws > 0) and jac >= RELATED_FALLBACK_JAC and (item["type"] == "show" or kws > 0 or same_studio):  # only to fill up a short list; films need more than a genre
                fallback.append((2 * jac + 2 * same_studio + (r["rating"] or 0) / 40 - abs((r["year"] or 2000) - (item["year"] or 2000)) / 80, r))
            continue  # better a short list than titles that only share "Komödie"
        # TMDB only recommends within the same kind: a show next to a film gets that bonus from its keywords instead
        cross = 0 if same_kind else RELATED_CROSS_BONUS * min(1.0, kws / (2 * RELATED_MIN_KW))
        scored.append((1.5 * linked + similar + cross + 6 * kws + 1.5 * jac + 2 * same_studio + (r["rating"] or 0) / 40
                       - abs((r["year"] or 2000) - (item["year"] or 2000)) / 80, r))
    out, seen_key = [], {_rel_key(item)}

    def take(r: dict) -> None:
        k = _rel_key(r)
        if k not in seen_key:  # the same title twice (two copies/versions) only once
            seen_key.add(k); out.append(r)
    for r in sorted(first, key=lambda r: r["year"] or 0):
        take(r)
    scored.sort(key=lambda x: x[0], reverse=True)
    if scored:  # keep the list tight: nothing that matches far worse than the best ones
        cut = scored[min(2, len(scored) - 1)][0] * RELATED_REL_CUT
        scored = [x for x in scored if x[0] >= cut]
    for _, r in scored:  # films and shows in one list, best match first (user wish 2026-12-27: not films for films only)
        if len(out) >= RELATED_LIMIT:
            break
        take(r)
    for _, r in sorted(fallback, key=lambda x: x[0], reverse=True):
        if len(out) >= RELATED_FILL_TO:
            break
        take(r)
    for r in out:
        for k in ("kw", "recs", "sim", "studio"):
            r.pop(k, None)
    extras = []
    t = _trailer_for(item) if serverconf.get("extras_local") else None
    if t:
        extras.append({"local": True, "url": t["url"], "name": "Trailer (lokal)", "type": "Trailer", "playable": t["playable"],
                       "thumb": f"/api/items/{item['id']}/trailer/thumb?v={t['mtime']}"})
    # official trailers only (TMDB also files teasers, "Special Look", "Comic-Con First Look" as trailers):
    # the German ones, English only when there is no German trailer, at most three
    vids = [v for v in rel.get("videos", []) if v.get("type") == "Trailer" and not RELATED_NOT_TRAILER.search(v.get("name") or "")]
    de = [v for v in vids if v.get("lang") == "de"]
    if serverconf.get("extras_youtube"):
        extras += [{**v, "thumb": f"https://i.ytimg.com/vi/{v['key']}/hqdefault.jpg"} for v in (de or vids)[:3]]
    return {"items": _with_progress(out[:RELATED_LIMIT], user["id"]), "extras": extras}


RELATED_LIMIT = 20
RELATED_MIN_KW = 0.08  # minimum keyword similarity (0..1) for a title TMDB does not recommend itself
RELATED_CROSS_BONUS = 2.0  # films next to shows and vice versa: stand-in for the TMDB recommendation bonus
RELATED_FILL_TO = 8  # shorter lists are filled up with titles of clearly overlapping genres
RELATED_FALLBACK_JAC = 0.5
RELATED_REL_CUT = 0.6  # share of the third-best score a title needs
# TMDB keywords that say nothing about the story: "duringcreditsstinger", "sequel", "3d animation", "love", "rescue mission",
# "based on novel or book", "woman director", "talking animal", city names, ... (Paw Patrol must not match Toy Story via them)
RELATED_KW_STOP = {179431, 179430, 9663, 9675, 278823, 383507, 10159, 10121, 9673, 6054, 18035, 187056, 818, 9717, 15101, 9714,
                   245230, 209220, 11107, 11477, 267848, 263548, 297442, 350689, 208349, 9672, 240119, 240315, 240303, 240237,
                   240485, 242, 12670, 212, 10685, 9748, 9826, 34079, 9713, 3289, 322942, 322268}
RELATED_NOT_TRAILER = re.compile(r"teaser|special look|first look|comic-?con|tv spot|featurette|clip|behind|interview", re.I)
_KIDS = {"Kids", "Familie"}


def _rel_key(r: dict) -> tuple:
    return (r["type"], r["tmdb_id"]) if r.get("tmdb_id") else (r["type"], (r["title"] or "").lower(), r["year"])


def _series_base(title: str) -> str:
    t = re.sub(r"\(.*?\)|[:\-–].*$", "", (title or "").lower())
    return re.sub(r"[^a-z0-9äöüß ]", "", t).strip()


def _same_series(a: str, b: str) -> bool:
    x, y = _series_base(a), _series_base(b)
    return bool(x) and len(x) >= 4 and (x == y or y.startswith(x + " ") or x.startswith(y + " ") and len(y) >= 4)


def _audience(r: dict) -> tuple[bool, bool]:
    """(for children, animated) - recommendations stay within it: no cartoons for Friends, no American Dad for Bluey."""
    g = set(_genres(r["genres"]))
    age = r.get("age_rating")
    kids = bool(g & _KIDS) and (age is None or age <= 6) or ("Animation" in g and age is not None and age <= 6)
    return kids, "Animation" in g


def _rel_fits(item: dict, r: dict, loose: bool = False) -> bool:
    a, b = item.get("age_rating"), r.get("age_rating")
    if a is not None and b is not None and abs(a - b) > (12 if loose else 6):
        return False
    if not loose and b is None and (a or 0) >= 12:  # unknown rating next to a grown-up title: often a children's film
        return False
    if loose:  # TMDB's own recommendations: only keep the audience apart
        return _audience(item)[0] == _audience(r)[0]
    return _audience(item) == _audience(r)


@router.get("/watchlist")
def api_watchlist(user: dict = Depends(auth.current_user)):
    acl, acl_p = _acl(user, "i")
    rows = db.q(f"SELECT {ITEM_COLS_I} FROM watchlist w JOIN items i ON i.id = w.item_id WHERE w.user_id = ? AND i.missing = 0{acl} ORDER BY w.added_at DESC",
                (user["id"], *acl_p))
    return _with_progress(rows, user["id"])


@router.post("/items/{item_id}/watchlist")
def api_watchlist_add(item_id: int, user: dict = Depends(auth.current_user)):
    if not db.q1("SELECT 1 FROM items WHERE id = ?", (item_id,)):
        raise HTTPException(404)
    db.ex("INSERT OR IGNORE INTO watchlist(user_id, item_id, added_at) VALUES(?,?,?)", (user["id"], item_id, db.now()))
    return {"ok": True}


@router.delete("/items/{item_id}/watchlist")
def api_watchlist_remove(item_id: int, user: dict = Depends(auth.current_user)):
    db.ex("DELETE FROM watchlist WHERE user_id = ? AND item_id = ?", (user["id"], item_id))
    return {"ok": True}


@router.post("/items/{item_id}/refresh")
def api_refresh_item(item_id: int, force: bool = False, user: dict = Depends(auth.admin_user)):
    return {"ok": metadata.refresh_item(item_id, force=force)}


@router.get("/items/{item_id}/identify")
def api_identify_candidates(item_id: int, query: str | None = None, user: dict = Depends(auth.admin_user)):
    return metadata.search_candidates(item_id, query)


class IdentifyBody(BaseModel):
    tmdb_id: int


@router.post("/items/{item_id}/identify")
def api_identify(item_id: int, body: IdentifyBody, user: dict = Depends(auth.admin_user)):
    return {"ok": metadata.identify(item_id, body.tmdb_id)}


@router.get("/items/{item_id}/artwork")
def api_artwork_choices(item_id: int, user: dict = Depends(auth.admin_user)):
    try:
        return metadata.artwork_choices(item_id)
    except ValueError as e:
        raise HTTPException(400, str(e))


class ArtworkBody(BaseModel):
    kind: str
    path: str
    default: bool = False  # make it the standard instead of an own choice that can be reset


@router.post("/items/{item_id}/artwork")
def api_set_artwork(item_id: int, body: ArtworkBody, user: dict = Depends(auth.admin_user)):
    try:
        return metadata.set_artwork(item_id, body.kind, body.path, as_default=body.default)
    except ValueError as e:
        raise HTTPException(400, str(e))


class ArtPoolBody(BaseModel):
    kind: str
    paths: list[str] = []


@router.post("/items/{item_id}/artpool")
def api_set_artpool(item_id: int, body: ArtPoolBody, user: dict = Depends(auth.admin_user)):
    """Wechselnde Bilder: the pictures ticked for this title (saved at once - nothing is lost when the view changes)."""
    from .. import artrotate
    try:
        return {"paths": artrotate.set_pool(item_id, body.kind, body.paths)}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/artrotate")
def api_artrotate(user: dict = Depends(auth.admin_user)):
    from .. import artrotate
    libs = db.q("SELECT id, name, type FROM libraries WHERE type IN ('movie','tv') ORDER BY name")
    return {"status": artrotate.status(), "libraries": libs,
            "values": {k: serverconf.get(k) for k in serverconf.DEFAULTS if k.startswith("art_rotate")}}


@router.get("/artrotate/titles")
def api_artrotate_titles(libs: str = "", q: str = "", only: str = "", offset: int = 0, limit: int = 24,
                         user: dict = Depends(auth.admin_user)):
    """Titles of the shown libraries for picking their pictures; only=chosen: just those with a selection."""
    from .. import artrotate
    ids = [int(x) for x in libs.split(",") if x.strip().isdigit()]
    if not ids:
        return {"titles": [], "total": 0}
    where = f"library_id IN ({','.join('?' * len(ids))}) AND type IN ('movie','show') AND missing = 0"
    args: list = list(ids)
    if q.strip():
        where += " AND title LIKE ?"
        args.append(f"%{q.strip()}%")
    if only == "chosen":
        where += " AND extra LIKE '%art_pool%'"
    total = db.q1(f"SELECT COUNT(*) n FROM items WHERE {where}", tuple(args))["n"]
    rows = db.q(f"SELECT id, title, year, type, library_id, has_poster, has_backdrop FROM items WHERE {where} ORDER BY sort_title LIMIT ? OFFSET ?",
                (*args, max(1, min(100, limit)), max(0, offset)))
    out = []
    for r in rows:
        out.append({**r, "pool": artrotate.pools(r["id"]), "manual": metadata.manual_art(r["id"]),
                    "poster_url": f"/api/items/{r['id']}/image/poster?v={r['has_poster']}" if r["has_poster"] else None})
    return {"titles": out, "total": total}


@router.post("/artrotate/run")
def api_artrotate_run(mode: str = "rotate", user: dict = Depends(auth.admin_user)):
    """Change the pictures now (rotate) or bring every title's standard picture back (restore)."""
    from .. import artrotate
    if mode not in ("rotate", "restore"):
        raise HTTPException(400, "Unbekannte Aktion")
    try:
        return artrotate.start(mode)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.delete("/items/{item_id}/artwork")
def api_reset_artwork(item_id: int, kind: str, user: dict = Depends(auth.admin_user)):
    """Own/chosen poster or background removed, the automatic one again (folder, TMDB, Radarr/Sonarr)."""
    try:
        return metadata.reset_artwork(item_id, kind)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.post("/items/{item_id}/still/block")
def api_block_still(item_id: int, user: dict = Depends(auth.admin_user)):
    """Episode picture from TMDB is wrong: delete it, never load it again (frame grab from the file instead)."""
    try:
        return metadata.block_still(item_id)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.delete("/items/{item_id}/still/block")
def api_unblock_still(item_id: int, user: dict = Depends(auth.admin_user)):
    try:
        return metadata.unblock_still(item_id)
    except ValueError as e:
        raise HTTPException(400, str(e))


# ---------------------------------------------------------------- playback

class ProgressBody(BaseModel):
    position: float
    duration: float | None = None
    watched: bool | None = None
    session_id: str | None = None


def _auto_watched(item_id: int, position: float, duration: float) -> bool:
    """Like Netflix/Disney+: a known credits mark (chapter "Abspann"/"Credits" or detected, not just estimated) counts as
    the end - leaving in the credits means "seen". Without one only the real end (threshold, user wants 100 %) counts,
    so leaving shortly before the end keeps "Fortsetzen"."""
    if duration <= 0:
        return False
    cr = segments.for_item(item_id).get("credits")
    if cr and not cr.get("estimated") and cr.get("start") and position >= float(cr["start"]) - 1:
        return True
    return position / duration >= serverconf.get("watched_threshold") / 100


def _reset_later_episodes(user_id: int, item_id: int) -> None:
    """Watching an earlier episode of a show discards the resume position of started later episodes (user request
    2026-11-18): afterwards e.g. S1E4 starts from the beginning, via "Nächste Folge", autoplay or the episode list, and
    "Weiterschauen" shows it without a progress bar. Specials (season 0) neither trigger nor get reset."""
    ep = db.q1("""SELECT e.episode_number AS ep, s.season_number AS season, s.parent_id AS show_id FROM items e
                  JOIN items s ON s.id = e.parent_id WHERE e.id = ? AND e.type = 'episode' AND s.type = 'season'""", (item_id,))
    if not ep or ep["show_id"] is None or not ep["season"] or ep["ep"] is None:
        return
    db.ex("""UPDATE progress SET position = 0 WHERE user_id = ? AND watched = 0 AND position > 0 AND item_id IN (
                      SELECT e.id FROM items e JOIN items s ON s.id = e.parent_id
                      WHERE s.parent_id = ? AND s.type = 'season' AND e.type = 'episode' AND s.season_number > 0
                        AND (s.season_number > ? OR (s.season_number = ? AND e.episode_number > ?)))""",
                 (user_id, ep["show_id"], ep["season"], ep["season"], ep["ep"]))


@router.post("/items/{item_id}/progress")
def api_progress(item_id: int, body: ProgressBody, user: dict = Depends(auth.current_user)):
    item = db.q1("SELECT id, duration FROM items WHERE id = ?", (item_id,))
    if not item:
        raise HTTPException(404)
    duration = body.duration or item["duration"] or 0
    prev = db.q1("SELECT watched FROM progress WHERE user_id = ? AND item_id = ?", (user["id"], item_id))
    watched = body.watched if body.watched is not None else _auto_watched(item_id, body.position, duration)
    position = 0 if watched else body.position
    db.ex("""INSERT INTO progress(user_id, item_id, position, duration, watched, updated_at) VALUES(?,?,?,?,?,?)
             ON CONFLICT(user_id, item_id) DO UPDATE SET position = excluded.position, duration = excluded.duration,
             watched = excluded.watched, updated_at = excluded.updated_at""",
          (user["id"], item_id, position, duration, int(watched), db.now()))
    streaming.touch(body.session_id, body.position)
    if watched or body.position >= 30:  # really watched (not just opened for a moment) -> later started episodes from 0
        _reset_later_episodes(user["id"], item_id)
    if watched and not (prev and prev["watched"]):
        from .. import webhooks
        webhooks.dispatch("media.scrobble", {"user": user["username"], **webhooks.item_payload(item_id)})
    return {"ok": True, "watched": bool(watched)}


@router.delete("/items/{item_id}/progress")
def api_reset_progress(item_id: int, user: dict = Depends(auth.current_user)):
    db.ex("DELETE FROM progress WHERE user_id = ? AND item_id = ?", (user["id"], item_id))
    return {"ok": True}


@router.get("/items/{item_id}/stream")
def api_stream(item_id: int, request: Request, method: str = "auto", quality: str = "720p", start: float = 0.0,
               audio: int | None = None, subtitle: int | None = None, burn: bool = False, session: str | None = None,
               version: str | None = None, copy: bool = True, normalize: bool = False,
               user: dict = Depends(auth.current_user)):
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item or not item["path"]:
        raise HTTPException(404, "Kein abspielbares Element")
    _check_access(user, item)
    if version == "optimized":  # pre-converted MP4 (Optimierte Versionen), always direct play
        from .. import optimize
        opt = optimize.best_for(item_id)
        if not opt:
            raise HTTPException(404, "Keine optimierte Version vorhanden")
        return streaming.direct_play({**item, "path": opt["path"]}, request.headers.get("range"), user, session)
    media = db.item_media_info(item)
    if quality not in config.QUALITY_PROFILES:
        quality = "720p"
    direct = method == "direct" or (method == "auto" and quality == "original" and not burn and ffmpeg.can_direct_play(item, media, audio))
    if direct:
        return streaming.direct_play(item, request.headers.get("range"), user, session)
    if method == "remux":  # TV jump without re-encoding (the TV proved it plays these codecs directly)
        return streaming.remux(item, user, max(0.0, start), audio, subtitle, session)
    return streaming.transcode(item, user, max(0.0, start), quality, audio, subtitle, burn, session, allow_copy=copy, normalize_downmix=normalize)


# HLS for TVs whose player cannot seek in the file itself (Samsung): a jump = a new run from the new position
@router.get("/items/{item_id}/hls.m3u8", include_in_schema=False)
def api_hls_playlist(item_id: int, request: Request, start: float = 0.0, quality: str = "1080p", audio: int | None = None,
                     subtitle: int | None = None, burn: bool = False, session: str | None = None, copy: bool = True,
                     tv: bool = False, stereo: bool = False, user: dict = Depends(auth.current_user)):
    """stereo=1: the TV player found no sound track in the copied Dolby audio (TV app checks every start) -> AAC stereo."""
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item or not item["path"]:
        raise HTTPException(404, "Kein abspielbares Element")
    _check_access(user, item)
    if not session:
        raise HTTPException(400, "session fehlt")
    run = hls.start(item, user, max(0.0, start), quality if quality in config.QUALITY_PROFILES else "1080p", audio, subtitle, burn, session,
                    allow_copy=copy, tv=tv, tv_stereo=tv and stereo)
    token = request.query_params.get("token") or request.headers.get("x-laterna-token")
    return Response(hls.playlist(run, str(request.base_url).rstrip("/"), token), media_type="application/vnd.apple.mpegurl",
                    headers={"Cache-Control": "no-store"})


@router.get("/items/{item_id}/hls/{session}/{gen}/seg{n}.ts", include_in_schema=False)
def api_hls_segment(item_id: int, session: str, gen: str, n: int, user: dict = Depends(auth.current_user)):
    f = hls.segment(session, gen, n)
    return FileResponse(str(f), media_type="video/mp2t", headers={"Cache-Control": "no-store"})


@router.get("/items/{item_id}/playback-info")
def api_playback_info(item_id: int, request: Request, user: dict = Depends(auth.current_user)):
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item:
        raise HTTPException(404)
    _check_access(user, item)
    resume = db.q1("SELECT position FROM progress WHERE user_id = ? AND item_id = ?", (user["id"], item_id))
    trick_start(item, float(resume["position"]) if resume and resume["position"] else 0.0)  # seek previews in the background
    media = db.item_media_info(item)
    from .. import optimize
    from ..main import is_local_address
    from .me import preroll
    prefs = _prefs(user)
    opt = optimize.best_for(item_id)
    return {
        "bitrate": item["bitrate"],
        "client_local": is_local_address(request.client.host if request.client else ""),
        "optimized": {"profile": opt["profile"], "url": f"/api/items/{item_id}/stream?version=optimized"} if opt else None,
        "preroll": [{k: v for k, v in x.items() if not k.startswith("_")} for x in preroll(item)],
        "server_lang": {"auto_select": serverconf.get("auto_select_tracks"), "audio": serverconf.get("default_audio_lang"),
                        "sub_mode": serverconf.get("default_sub_mode"), "sub_lang": serverconf.get("default_sub_lang")},
        "can_direct_play": ffmpeg.can_direct_play(item, media, None),
        "duration": item["duration"],
        "hw": ffmpeg.HW.selected,
        "qualities": list(config.QUALITY_PROFILES),
        "video": next(({"height": s.get("height"), "width": s.get("width"), "codec": s.get("codec")} for s in media.get("streams", []) if s["type"] == "video"), None),
        "audio": [s for s in media.get("streams", []) if s["type"] == "audio"],
        "subtitles": [{**s, "burn_only": s.get("codec") not in ffmpeg.TEXT_SUB_CODECS} for s in media.get("streams", []) if s["type"] == "subtitle"],
        "external_subtitles": _external_subtitles(item),
        "chapters": media.get("chapters", []),
        "trailer": _trailer_for(item),
    }


def _next_episode_row(item: dict) -> dict | None:
    if item.get("type") != "episode":
        return None
    nxt = db.q1("SELECT * FROM items WHERE parent_id = ? AND type = 'episode' AND episode_number > ? AND missing = 0 ORDER BY episode_number LIMIT 1",
                (item["parent_id"], item["episode_number"]))
    if nxt:
        return nxt
    season = db.q1("SELECT * FROM items WHERE id = ?", (item["parent_id"],))
    if not season:
        return None
    ns = db.q1("SELECT id FROM items WHERE parent_id = ? AND type = 'season' AND season_number > ? ORDER BY season_number LIMIT 1",
               (season["parent_id"], season["season_number"]))
    return db.q1("SELECT * FROM items WHERE parent_id = ? AND type = 'episode' AND missing = 0 ORDER BY episode_number LIMIT 1", (ns["id"],)) if ns else None


@router.get("/items/{item_id}/subtitles/{index}.vtt")
def api_subtitles(item_id: int, index: int, start: float = 0.0, partial: bool = False, user: dict = Depends(auth.current_user)):
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item:
        raise HTTPException(404)
    if partial and start <= 0:  # TV app: what is there now, it asks again until the track is complete
        data, complete = streaming.subtitles_progress(item, index)
        nxt = _next_episode_row(item)
        if nxt:  # whoever watches with subtitles mostly goes on with the next episode: have its text ready by then
            streaming._extract_bg(nxt, after=None if complete else item)
        return Response(data, media_type="text/vtt", headers={"Cache-Control": "no-store"})
    return Response(streaming.subtitles_vtt(item, index, start), media_type="text/vtt")


@router.get("/items/{item_id}/subtitles/external/{name}")
def api_external_subtitle(item_id: int, name: str, user: dict = Depends(auth.current_user)):
    item = db.q1("SELECT path FROM items WHERE id = ?", (item_id,))
    if not item or not item["path"] or "/" in name or name.startswith("."):
        raise HTTPException(404)
    p = Path(item["path"]).parent / name
    if not p.exists() or p.suffix.lower() not in config.SUBTITLE_EXTENSIONS:
        raise HTTPException(404)
    return Response(streaming.external_subtitle_vtt(str(p)), media_type="text/vtt")


@router.get("/items/{item_id}/next")
def api_next_episode(item_id: int, user: dict = Depends(auth.current_user)):
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item or item["type"] != "episode":
        return None
    season = db.q1("SELECT * FROM items WHERE id = ?", (item["parent_id"],))
    nxt = db.q1("SELECT id, title, season_number, episode_number FROM items WHERE parent_id = ? AND episode_number > ? AND missing = 0 ORDER BY episode_number LIMIT 1",
                (item["parent_id"], item["episode_number"]))
    if not nxt and season:
        next_season = db.q1("SELECT id FROM items WHERE parent_id = ? AND type = 'season' AND season_number > ? ORDER BY season_number LIMIT 1",
                            (season["parent_id"], season["season_number"]))
        if next_season:
            nxt = db.q1("SELECT id, title, season_number, episode_number FROM items WHERE parent_id = ? AND missing = 0 ORDER BY episode_number LIMIT 1", (next_season["id"],))
    if not nxt:
        return None
    full = db.q1(f"SELECT {ITEM_COLS} FROM items WHERE id = ?", (nxt["id"],))  # with pictures, rating and duration for the "Als Nächstes" card
    out = _with_progress([full], user["id"])[0]
    if full["parent_id"] == item["parent_id"]:  # "Noch 2 Folgen" / "Letzte Folge" above the card: episodes after this one in its season
        out["season_left"] = db.q1("SELECT COUNT(*) AS n FROM items WHERE parent_id = ? AND type = 'episode' AND episode_number > ? AND missing = 0",
                                   (item["parent_id"], item["episode_number"]))["n"]
    return out


@router.post("/items/{item_id}/segments/detect")
def api_detect_segments(item_id: int, force: bool = True, user: dict = Depends(auth.admin_user)):
    """(Re)run the intro/credits detection for a show, season or episode in the background."""
    it = db.q1("SELECT id, type, parent_id FROM items WHERE id = ?", (item_id,))
    if not it:
        raise HTTPException(404, "Nicht gefunden")
    show = it["id"]
    if it["type"] == "season":
        show = it["parent_id"]
    elif it["type"] == "episode":
        season = db.q1("SELECT parent_id FROM items WHERE id = ?", (it["parent_id"],))
        show = season["parent_id"] if season else None
    if not show:
        raise HTTPException(400, "Nur für Serien")
    name = segments.blocked(show)
    if name:
        raise HTTPException(409, shares.blocked_message(name))
    if force:
        return {"started": True, "show_id": show, "ticket": segments.ask(show), **segments.state}
    return {"started": segments.detect_async(show_id=show), **segments.state}


@router.get("/items/{show_id}/segments/result")
def api_segments_result(show_id: int, ticket: int, user: dict = Depends(auth.admin_user)):
    """Outcome of "Neu erkennen"."""
    r = segments.result(show_id, ticket)
    return {"done": r is not None, **(r or {})}


@router.get("/segments/status")
def api_segments_status(user: dict = Depends(auth.admin_user)):
    return segments.state


@router.get("/admin/segments")
def api_admin_segments(user: dict = Depends(auth.admin_user)):
    """Page "Intro & Abspann": status of the detection and per show what was found."""
    return segments.overview()


@router.post("/admin/segments/run")
def api_admin_segments_run(user: dict = Depends(auth.admin_user)):
    """Analyse every episode that was never analysed, now instead of after the next scan."""
    return {"started": segments.detect_async()}


# Shown once per profile on every app (web, TV): what Laterna stores and why. Raise the version to show it again.
POLICY = {
    "version": 1,
    "title": "Datenschutz & Nutzung",
    "intro": "Laterna ist dein eigener Medienserver. Es gibt keine Werbung, kein Tracking und keine Weitergabe deiner Daten an Dritte. "
             "Damit alles funktioniert, speichert der Server einige Daten über dich – hier steht, welche.",
    "points": [
        ["Wiedergabe", "Welche Filme und Folgen du wie weit gesehen hast, deine Merkliste und Bewertungen – dafür gibt es Weiterschauen, Empfehlungen und „Nächste Folge“."],
        ["Geräte", "Deine angemeldeten Geräte mit App-Version, letzter Nutzung und IP-Adresse (intern/extern) – damit der Administrator Geräte abmelden und Probleme erkennen kann."],
        ["Haushalt", "Andere Mitglieder von Laterna Home sehen deine Aktivität nur, wenn du das unter Einstellungen › Konto freigibst."],
        ["Externe Dienste", "Der Server fragt nur Titelinformationen und Bilder bei TMDB ab (Titel und Jahr, nichts über dich). Beim Anmelden ermittelt die App deine öffentliche IP-Adresse über api.ipify.org, um interne von externen Geräten zu unterscheiden."],
        ["Uploads", "Von dir hochgeladene Dateien liegen in einem Ordner mit deinem Namen auf dem Server."],
        ["Löschen", "Verlauf und Konto kann der Administrator jederzeit entfernen; eigene Einstellungen dazu findest du unter Einstellungen › Datenschutz."],
    ],
    "footer": "Mit „Zustimmen“ bestätigst du, dass du diese Hinweise gelesen hast. Sie erscheinen nur einmal pro Profil.",
    "accept": "Zustimmen", "decline": "Ablehnen",
}


@router.get("/policy")
def api_policy(user: dict = Depends(auth.current_user)):
    return POLICY


@router.get("/items/{item_id}/previous")
def api_previous_episode(item_id: int, user: dict = Depends(auth.current_user)):
    """Episode before this one, across season boundaries (last episode of the previous season)."""
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item or item["type"] != "episode":
        return None
    season = db.q1("SELECT * FROM items WHERE id = ?", (item["parent_id"],))
    prev = db.q1("SELECT id, title, season_number, episode_number FROM items WHERE parent_id = ? AND episode_number < ? AND missing = 0 ORDER BY episode_number DESC LIMIT 1",
                 (item["parent_id"], item["episode_number"]))
    if not prev and season:
        prev_season = db.q1("SELECT id FROM items WHERE parent_id = ? AND type = 'season' AND season_number < ? ORDER BY season_number DESC LIMIT 1",
                            (season["parent_id"], season["season_number"]))
        if prev_season:
            prev = db.q1("SELECT id, title, season_number, episode_number FROM items WHERE parent_id = ? AND missing = 0 ORDER BY episode_number DESC LIMIT 1", (prev_season["id"],))
    return prev


# ---------------------------------------------------------------- home / discovery

ITEM_COLS_I = ", ".join("i." + c.strip() for c in ITEM_COLS.split(","))


def _genres(s: str | None) -> list[str]:
    return [g.strip() for g in (s or "").split(",") if g.strip()]


def _taste(uid: int) -> tuple[dict[str, float], set[int]]:
    """Genre weights from what the user watched and rated (episodes count for their show), plus the ids of the
    titles already seen. Likes weigh more than plain views, dislikes push a genre down."""
    seen = {r["tid"] for r in db.q("""SELECT DISTINCT CASE WHEN i.type = 'episode' THEN s.parent_id ELSE i.id END AS tid
        FROM progress p JOIN items i ON i.id = p.item_id LEFT JOIN items s ON s.id = i.parent_id
        WHERE p.user_id = ? AND (p.watched = 1 OR p.position > 30)""", (uid,)) if r["tid"]}
    stars: dict[int, float] = {}
    for r in db.q("""SELECT CASE WHEN i.type = 'episode' THEN s.parent_id ELSE i.id END AS tid, r.stars
        FROM ratings r JOIN items i ON i.id = r.item_id LEFT JOIN items s ON s.id = i.parent_id
        WHERE r.user_id = ? AND r.stars IS NOT NULL""", (uid,)):
        if r["tid"]:
            stars[r["tid"]] = max(stars.get(r["tid"], 0), r["stars"])
    ids = seen | set(stars)
    weight: dict[str, float] = {}
    if ids:
        for row in db.q(f"SELECT id, genres FROM items WHERE id IN ({','.join('?' * len(ids))})", tuple(ids)):
            st = stars.get(row["id"], 0)
            w = 1.0 + (1.5 if st >= 4 else -2.0 if 0 < st <= 2 else 0.0)
            for g in _genres(row["genres"]):
                weight[g] = weight.get(g, 0.0) + w
    return weight, seen


REC_PRIOR_VOTES = 400  # TMDB votes a rating needs before it counts fully (9.7 from 350 votes must not beat 8.5 from 37000)
REC_PRIOR_MEAN = 6.8
REC_NEW_DAYS = 21  # recently added titles get a small push
REC_JITTER = 0.12  # daily per-user shuffle among similarly good titles, so the row is not frozen


def _rec_json(s: str | None) -> list:
    try:
        return json.loads(s) if s else []
    except ValueError:
        return []


def _recommended(user: dict, uid: int, limit: int = 20) -> list[dict]:
    """'Empfehlungen für dich': unseen films and shows of the libraries the profile may see.
    Score = vote-weighted TMDB rating + genre taste (film and TV genres folded together) + TMDB's own "recommended"/
    "similar" links to what the user watched or liked + "continue the film series" + a small push for new titles.
    One title per film series / show (the first unseen part), no copies, no titles of hidden libraries, the audience
    (children's / grown-up) follows the history, and a few picks per genre at most so the row stays varied.
    Without any history: the best titles by vote-weighted rating, varied the same way."""
    weight, seen = _taste(uid)
    stars = {r["tid"]: r["stars"] for r in db.q("""SELECT CASE WHEN i.type = 'episode' THEN s.parent_id ELSE i.id END AS tid, MAX(r.stars) AS stars
        FROM ratings r JOIN items i ON i.id = r.item_id LEFT JOIN items s ON s.id = i.parent_id
        WHERE r.user_id = ? AND r.stars IS NOT NULL GROUP BY tid""", (uid,)) if r["tid"]}
    acl, acl_p = _acl(user)
    excl, hidden = _hidden_excl()
    cols = (f"{ITEM_COLS}, json_extract(extra, '$.vote_count') AS votes, json_extract(extra, '$.rel.recs') AS recs, "
            f"json_extract(extra, '$.rel.similar') AS sim, json_extract(extra, '$.rel.collection') AS col")
    pool = _pooled(f"SELECT {cols} FROM items WHERE type IN ('movie','show') AND missing = 0{excl}{acl}", (*hidden, *acl_p))
    for r in pool:
        r["recs"], r["sim"], r["col"] = set(_rec_json(r["recs"])), set(_rec_json(r["sim"])), _rec_json(r["col"])
    # what the user watched/rated: their TMDB links, film series and audience
    ids = seen | set(stars)
    seeds = db.q(f"SELECT {cols} FROM items WHERE id IN ({','.join('?' * len(ids))})", tuple(ids)) if ids else []
    like: dict[tuple, float] = {}  # (type, tmdb_id) -> how much the user's history points at it
    started, disliked_series = set(), set()
    kids_seen = 0
    for s in seeds:
        st = stars.get(s["id"], 0)
        w = 1.5 if st >= 4 else -1.5 if 0 < st <= 2 else 1.0
        kids_seen += _audience(s)[0]
        for t in _rec_json(s["recs"]):
            like[(s["type"], t)] = like.get((s["type"], t), 0.0) + 0.5 * w
        for t in _rec_json(s["sim"]):
            like[(s["type"], t)] = like.get((s["type"], t), 0.0) + 0.25 * w
        (disliked_series if w < 0 else started).add(s["id"])
    kids_share = kids_seen / len(seeds) if seeds else None
    # genre taste on the folded genre set, scaled 0..1
    taste: dict[str, float] = {}
    for g, w in weight.items():
        for t in GENRE_ALIASES.get(g, (g,)):
            taste[t] = taste.get(t, 0.0) + w
    tmax = max((w for w in taste.values() if w > 0), default=0) or 1
    now, day = time.time(), int(time.time() // 86400)
    rnd = random.Random(f"rec:{uid}:{day}")
    seen_tmdb = {(s["type"], s["tmdb_id"]) for s in seeds if s["tmdb_id"] and s["id"] in seen}

    def score(it: dict) -> float:
        v = it["votes"] or 0
        q = (v * (it["rating"] or 0) + REC_PRIOR_VOTES * REC_PRIOR_MEAN) / (v + REC_PRIOR_VOTES) / 10  # 0..1
        gs = _genre_set(it["genres"])
        t = sum(taste.get(g, 0.0) for g in gs) / tmax / math.sqrt(len(gs) or 1) if gs else 0.0
        linked = like.get((it["type"], it["tmdb_id"]), 0.0) if it["tmdb_id"] else 0.0
        linked += sum(0.3 for s in seeds if s["type"] == it["type"] and s["tmdb_id"] in it["recs"] and s["id"] in seen)
        sc = 2.0 * q + 0.8 * max(min(t, 1.0), -1.0) + min(linked, 1.5)
        if it["_key"] in started:
            sc += 0.8  # next part of a series the user already began
        if kids_share is not None:  # stay with the audience of the history: Saw fans don't need Paw Patrol at the top
            share = kids_share if _audience(it)[0] else 1 - kids_share
            sc -= 0.6 * (1 - share)
        if it["added_at"] and now - it["added_at"] < REC_NEW_DAYS * 86400:
            sc += 0.15
        return sc + rnd.random() * REC_JITTER

    # one entry per film series / show: the first part the user has not seen yet, scored with the best part's score
    groups: dict[tuple, list[dict]] = {}
    seen_keys = {_rel_key(s) for s in seeds if s["id"] in seen}
    keymap = _rec_groups(list({r["id"]: r for r in pool + seeds}.values()))
    started = {keymap[i] for i in started}
    disliked_series = {keymap[i] for i in disliked_series}
    for it in pool:
        if it["id"] in seen or _rel_key(it) in seen_keys or (it["type"], it["tmdb_id"]) in seen_tmdb:
            continue
        key = keymap[it["id"]]
        if key in disliked_series:
            continue
        it["_key"] = key
        groups.setdefault(key, []).append(it)
    cands = []
    for key, parts in groups.items():
        uniq: dict[tuple, dict] = {}
        for p in parts:  # the same title twice (two copies/versions) only once
            uniq.setdefault(_rel_key(p), p)
        parts = list(uniq.values())
        best = max(score(p) for p in parts)
        # the first unseen part - a feature film rather than a short ("Olaf taut auf" is not where Frozen starts)
        first = min(parts, key=lambda p: (p["type"] == "movie" and 0 < (p["duration"] or 0) < REC_SHORT_SECONDS,
                                          p["year"] or 9999, p["id"]))
        cands.append((best, first))
    cands.sort(key=lambda x: x[0], reverse=True)
    # keep it varied: at most REC_PER_GENRE titles per main genre, and the grown-up/children's mix of the history
    out, per_genre = [], {}
    for sc, it in cands:
        raw = _genres(it["genres"])  # TMDB lists the defining genre first
        main = next(iter(sorted(_genre_set(raw[0])))) if raw and _genre_set(raw[0]) else ""
        if main and per_genre.get(main, 0) >= REC_PER_GENRE and len(cands) > limit * 2:
            continue
        per_genre[main] = per_genre.get(main, 0) + 1
        out.append(it)
        if len(out) >= limit:
            break
    for it in out:
        for k in ("votes", "recs", "sim", "col", "_key"):
            it.pop(k, None)
    return out


REC_PER_GENRE = 5
REC_SHORT_SECONDS = 50 * 60  # films shorter than this (shorts, specials) are not picked as "the first part"


def _rec_groups(rows: list[dict]) -> dict[int, tuple]:
    """Item id -> film series / show family. Two titles belong together when they share a TMDB collection or their
    titles do ("Bluey" + "Bluey Kurzgeschichten", "Paw Patrol: Der Kinofilm" + "Paw Patrol - Die Super-Hunde",
    "Dragonball Super" + "Dragon Ball Super: Beerus"); both links are combined (union-find)."""
    parent: dict[tuple, tuple] = {}

    def find(k: tuple) -> tuple:
        parent.setdefault(k, k)
        while parent[k] != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    def union(a: tuple, b: tuple) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb, key=repr)] = min(ra, rb, key=repr)  # keys mix ints and strings
    bases = sorted({b for b in (_series_base(r["title"]) for r in rows) if len(b) >= 4}, key=len)

    def root_base(x: str) -> str:  # whole-word prefix, or the same without blanks for longer titles
        cx = x.replace(" ", "")
        for b in bases:
            cb = b.replace(" ", "")
            if x == b or x.startswith(b + " ") or len(cb) >= 8 and cx.startswith(cb):
                return b
        return x
    keys: dict[int, tuple] = {}
    for r in rows:
        own = ("id",) + _rel_key(r)
        find(own)
        col = r.get("col") if isinstance(r.get("col"), list) else _rec_json(r.get("col"))
        if r["type"] == "movie" and col:
            union(own, ("col", min(col)))
        base = _series_base(r["title"])
        if len(base) >= 4:
            union(own, ("ser", root_base(base)))
        keys[r["id"]] = own
    return {i: find(k) for i, k in keys.items()}


# TMDB names TV genres differently ("Action & Adventure"); fold them into the film genres so films and shows share a row
GENRE_ALIASES = {"Action & Adventure": ("Action", "Abenteuer"), "Sci-Fi & Fantasy": ("Science Fiction", "Fantasy"),
                 "Kids": ("Familie",), "War & Politics": ("Kriegsfilm",), "Krieg & Politik": ("Kriegsfilm",)}
GENRE_SKIP = {"TV-Film", "Reality", "News", "Talk", "Soap", "Dokumentarfilm"}  # no sensible browsing rows
GENRE_MIN_TITLES = 6
GENRE_MAX_ROWS = 12


def _genre_set(s: str | None) -> set[str]:
    out: set[str] = set()
    for g in _genres(s):
        out.update(GENRE_ALIASES.get(g, (g,)))
    return out - GENRE_SKIP


_POOL_CACHE: dict[tuple, tuple[float, list[dict]]] = {}
_POOL_TTL = 120  # seconds; new titles reach the genre/studio/network rows at most 2 minutes later


def _pooled(sql: str, params: tuple) -> list[dict]:
    """Big catalogue reads of the start page (all films/shows with genres or labels) are shared for _POOL_TTL seconds
    between requests and users with the same filter (2026-11-21: they were read up to five times per start page).
    Every caller gets its own copies, since the rows get progress/badges added."""
    key, now = (sql, tuple(params)), time.time()
    hit = _POOL_CACHE.get(key)
    if not hit or now - hit[0] > _POOL_TTL:
        if len(_POOL_CACHE) > 64:
            _POOL_CACHE.clear()
        hit = _POOL_CACHE[key] = (now, db.q(sql, params))
    return [dict(r) for r in hit[1]]


def _title_key():
    """Python counterpart of TITLE_ORDER for lists sorted in memory."""
    cs = {r["id"]: (r["cs"], r["co"]) for r in _pooled(
        "SELECT id, json_extract(extra, '$.rel.col_sort') AS cs, json_extract(extra, '$.rel.col_order') AS co FROM items "
        "WHERE type IN ('movie', 'show') AND missing = 0 AND json_extract(extra, '$.rel.col_sort') IS NOT NULL", ())}

    def key(it):
        st = (it["sort_title"] or it["title"] or "").lower()
        c, o = cs.get(it["id"], (None, None))
        return (c or st, o if o is not None else it.get("year") or 9999, st)
    return key


def _genre_pool(user: dict) -> list[dict]:
    acl, acl_p = _acl(user)
    hidden = [lib["id"] for lib in db.q("SELECT * FROM libraries") if scanner.library_options(lib)["visibility"] == "hidden"]
    excl = f" AND library_id NOT IN ({','.join('?' * len(hidden))})" if hidden else ""
    return _pooled(f"SELECT {ITEM_COLS} FROM items WHERE type IN ('movie','show') AND missing = 0 AND genres IS NOT NULL{excl}{acl}",
                   (*hidden, *acl_p))


def _genre_rows(user: dict, uid: int) -> list[dict]:
    """Automatic rows per genre ("Horror", "Komödie", ...): unseen titles first, shuffled once per day and user,
    the user's favourite genres on top, otherwise the biggest genres."""
    pool = _genre_pool(user)
    by_genre: dict[str, list[dict]] = {}
    for it in pool:
        for g in _genre_set(it["genres"]):
            by_genre.setdefault(g, []).append(it)
    weight, seen = _taste(uid)
    taste = {}
    for g, w in weight.items():
        for t in GENRE_ALIASES.get(g, (g,)):
            taste[t] = taste.get(t, 0.0) + w
    names = sorted((g for g, items in by_genre.items() if len(items) >= GENRE_MIN_TITLES),
                   key=lambda g: (-taste.get(g, 0.0), -len(by_genre[g]), g))[:GENRE_MAX_ROWS]
    day = int(time.time() // 86400)
    rows = []
    for g in names:
        rnd = random.Random(f"{uid}:{day}:{g}")
        items = list(by_genre[g])
        rnd.shuffle(items)
        items.sort(key=lambda it: it["id"] in seen)  # stable: keeps the shuffle, unseen first
        rows.append({"genre": g, "count": len(by_genre[g]), "items": _with_progress(items[:20], uid)})
    return rows


def _genre_counts(user: dict) -> list[tuple[str, int]]:
    count: dict[str, int] = {}
    for it in _genre_pool(user):
        for g in _genre_set(it["genres"]):
            count[g] = count.get(g, 0) + 1
    return [(g, n) for g, n in sorted(count.items(), key=lambda x: (-x[1], x[0])) if n >= 2]


@router.get("/genres")
def api_genres(user: dict = Depends(auth.current_user)):
    """All genres with titles (menu "Kategorien" of the streaming layouts), the biggest first."""
    return [{"name": g, "count": n} for g, n in _genre_counts(user)]


def _easter(year: int) -> date:
    """Easter Sunday (Gregorian calendar, anonymous algorithm)."""
    a, (b, c) = year % 19, divmod(year, 100)
    d, e = divmod(b, 4)
    g = (b - (b + 8) // 25 + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l_ = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l_) // 451
    month, day = divmod(h + l_ - 7 * m + 114, 31)
    return date(year, month, day + 1)


# seasonal "genres" (user request 2026-11-16, Ostern/Halloween 2026-11-22): shown only in their window, which may move
# (Easter). window(year) -> (first day, last day); "when" is the text for the settings.
# Since 2026-11-29 only the fixed lists below plus what the admin adds - no TMDB keywords any more (they brought in
# films like "Batmans Rückkehr", which merely plays at Christmas).
SEASONS = {
    "Weihnachten": {"when": "1. November bis 6. Jänner", "window": lambda y: (date(y, 11, 1), date(y + 1, 1, 6))},
    "Ostern": {"when": "zwei Wochen vor Ostern bis Ostermontag",
               "window": lambda y: (_easter(y) - timedelta(days=14), _easter(y) + timedelta(days=1))},
    "Halloween": {"when": "15. Oktober bis 5. November", "window": lambda y: (date(y, 10, 15), date(y, 11, 5))},
}
# what is on TV every year at that time - fixed TMDB film IDs (user request 2026-11-18). The name is shown in
# Einstellungen › Saison-Genres also when the film is not in the library.
SEASON_EXTRA = {"Weihnachten": {
    8703: "Drei Haselnüsse für Aschenbrödel (1973)",
    38602: "Der kleine Lord (1980)",
    771: "Kevin – Allein zu Haus (1990)",
    772: "Kevin – Allein in New York (1992)",
    457: "Sissi (1955)",
    458: "Sissi – Die junge Kaiserin (1956)",
    459: "Sissi – Schicksalsjahre einer Kaiserin (1957)",
    928472: "Weihnachten bei Hoppenstedts (Loriot)",
    878: "Die Feuerzangenbowle (1944)",
    508: "Tatsächlich… Liebe (2003)",
    5825: "Schöne Bescherung (1989)",
    8871: "Der Grinch (2000)",
    360920: "Der Grinch (2018)",
    10150: "Das letzte Einhorn (1982)",
    54769: "Drei Männer im Schnee (1955)",
    9647: "Die Geister, die ich rief (1988)",
    562: "Stirb langsam (1988)",
    109445: "Die Eiskönigin (2013)",
    508965: "Klaus (2019)",
    5255: "Der Polarexpress (2004)",
    10719: "Buddy – Der Weihnachtself (2003)",
    34584: "Die unendliche Geschichte (1984)",
    # 2026-11-29, Sat.1/RTL/VOX/Kabel eins/ORF zur Weihnachtszeit (Recherche TV-Programme 2023-2026)
    11395: "Santa Clause – Eine schöne Bescherung (1994)",
    9021: "Santa Clause 2 – Eine noch schönere Bescherung (2002)",
    13767: "Santa Clause 3 – Eine frostige Bescherung (2006)",
    10510: "Das Wunder von Manhattan (1994)",
    11881: "Das Wunder von Manhattan (1947)",
    1585: "Ist das Leben nicht schön? (1946)",
    10437: "Die Muppets Weihnachtsgeschichte (1992)",
    9279: "Versprochen ist versprochen (1996)",
    13673: "Verrückte Weihnachten (2004)",
    17979: "Disneys Eine Weihnachtsgeschichte (2009)",
    9714: "Wieder allein zu Haus (1997)",
    15121: "Meine Lieder, meine Träume – The Sound of Music (1965)",
    3685: "Winnetou 1. Teil (1963)",
    3686: "Winnetou 2. Teil (1964)",
    7085: "Winnetou 3. Teil (1965)",
    6166: "Dinner for One (1963)",
}, "Ostern": {
    457: "Sissi (1955)",  # VOX/RTL zu Ostern
    458: "Sissi – Die junge Kaiserin (1956)",
    459: "Sissi – Schicksalsjahre einer Kaiserin (1957)",  # 2026-11-29: was zu Ostern im Fernsehen laeuft (Bibel-/Monumentalfilme, Karl May, Familie, Filmreihen)
    6844: "Die Zehn Gebote (1956)",
    665: "Ben Hur (1959)",
    11620: "Quo Vadis (1951)",
    29912: "Das Gewand (1953)",
    36362: "König der Könige (1961)",
    2428: "Die größte Geschichte aller Zeiten (1965)",
    24248: "Barabbas (1961)",
    615: "Die Passion Christi (2004)",
    9837: "Der Prinz von Ägypten (1998)",
    967: "Spartacus (1960)",
    8095: "Cleopatra (1963)",
    583: "Das Leben des Brian (1979)",
    3685: "Winnetou 1. Teil (1963)",
    3686: "Winnetou 2. Teil (1964)",
    7085: "Winnetou 3. Teil (1965)",
    5636: "Der Schatz im Silbersee (1962)",
    9547: "Old Shatterhand (1964)",
    381719: "Peter Hase (2018)",
    522478: "Peter Hase 2 – Ein Hase macht sich vom Acker (2021)",
    50359: "Hop – Osterhase oder Superstar (2011)",
    81188: "Die Hüter des Lichts (2012)",
    118: "Charlie und die Schokoladenfabrik (2005)",
    252: "Charlie und die Schokoladenfabrik (1971)",
    630: "Der Zauberer von Oz (1939)",
    11945: "Michel in der Suppenschüssel (1971)",
    12097: "Pippi Langstrumpf (1969)",
    271: "Ronja Räubertochter (1984)",
    120: "Der Herr der Ringe – Die Gefährten (2001)",
    121: "Der Herr der Ringe – Die zwei Türme (2002)",
    122: "Der Herr der Ringe – Die Rückkehr des Königs (2003)",
    671: "Harry Potter und der Stein der Weisen (2001)",
    672: "Harry Potter und die Kammer des Schreckens (2002)",
    673: "Harry Potter und der Gefangene von Askaban (2004)",
    674: "Harry Potter und der Feuerkelch (2005)",
    675: "Harry Potter und der Orden des Phönix (2007)",
    767: "Harry Potter und der Halbblutprinz (2009)",
    12444: "Harry Potter und die Heiligtümer des Todes – Teil 1 (2010)",
    12445: "Harry Potter und die Heiligtümer des Todes – Teil 2 (2011)",
}, "Halloween": {  # 2026-11-29: Grusel fuer die Familie, Animation, Horror-Klassiker
    10439: "Hocus Pocus (1993)",
    642885: "Hocus Pocus 2 (2022)",
    9479: "Nightmare Before Christmas (1993)",
    4011: "Beetlejuice (1988)",
    917496: "Beetlejuice Beetlejuice (2024)",
    2907: "Die Addams Family (1991)",
    2758: "Die Addams Family in verrückter Tradition (1993)",
    8839: "Casper (1995)",
    620: "Ghostbusters – Die Geisterjäger (1984)",
    2978: "Ghostbusters II (1989)",
    927: "Gremlins – Kleine Monster (1984)",
    10756: "Die Geistervilla (2003)",
    48358: "Das Gespenst von Canterville (1996)",
    24100: "Der kleine Vampir (2000)",
    76492: "Hotel Transsilvanien (2012)",
    159824: "Hotel Transsilvanien 2 (2015)",
    400155: "Hotel Transsilvanien 3 – Ein Monster Urlaub (2018)",
    585083: "Hotel Transsilvanien 4 – Eine Monster Verwandlung (2022)",
    481084: "Die Addams Family (2019)",
    354912: "Coco – Lebendiger als das Leben! (2017)",
    424139: "Halloween (2018)",
    610253: "Halloween Kills (2021)",
    616820: "Halloween Ends (2022)",
    14836: "Coraline (2009)",
    3933: "Corpse Bride – Hochzeit mit einer Leiche (2005)",
    62214: "Frankenweenie (2012)",
    77174: "ParaNorman (2012)",
    9297: "Monster House (2006)",
    585: "Die Monster AG (2001)",
    948: "Halloween – Die Nacht des Grauens (1978)",
    4232: "Scream – Schrei! (1996)",
    346364: "Es (2017)",
    694: "Shining (1980)",
    9552: "Der Exorzist (1973)",
    609: "Poltergeist (1982)",
    2668: "Sleepy Hollow (1999)",
}}
# the same for series (TMDB-TV-IDs)
SEASON_EXTRA_TV = {"Halloween": {
    119051: "Wednesday (2022)",
    5835: "Gänsehaut – Die Stunde der Geister (1995)",
    66732: "Stranger Things (2016)",
}}


def _season_custom() -> dict:
    """What the admin changed per season (Einstellungen › Saison-Genres, user request 2026-11-28):
    {"Weihnachten": {"add": [item ids], "remove": [item ids]}} - "add" puts any film or series in, "remove" takes out
    a title of the fixed list."""
    try:
        c = json.loads(db.get_setting("season_custom") or "{}")
    except ValueError:
        return {}
    return c if isinstance(c, dict) else {}


def _season_fixed(it: dict, name: str) -> bool:
    """On the fixed list of the season (films and series by their TMDB ID)."""
    return it.get("tmdb_id") in (SEASON_EXTRA if it["type"] == "movie" else SEASON_EXTRA_TV).get(name, {})


def _season_window(name: str, today: date | None = None) -> tuple[date, date, bool]:
    """The current window of a season (active=True) or else its next one."""
    today = today or date.today()
    for y in (today.year - 1, today.year, today.year + 1):
        first, last = SEASONS[name]["window"](y)
        if last >= today:
            return first, last, first <= today
    raise ValueError(name)


def _season_info(name: str) -> dict:
    first, last, active = _season_window(name)
    return {"season": True, "when": SEASONS[name]["when"], "active": active, "start": first.isoformat(), "end": last.isoformat()}


def _season_items(user: dict, name: str) -> list[dict]:
    cust = _season_custom().get(name) or {}
    add, remove = [int(i) for i in cust.get("add") or []], {int(i) for i in cust.get("remove") or []}
    movies, shows = list(SEASON_EXTRA.get(name, {})), list(SEASON_EXTRA_TV.get(name, {}))
    ph = lambda xs: ",".join("?" * len(xs)) or "NULL"  # noqa: E731
    acl, acl_p = _acl(user)
    excl, hidden = _hidden_excl()
    rows = db.q(f"""SELECT {ITEM_COLS} FROM items WHERE type IN ('movie','show') AND missing = 0
                    AND ((type = 'movie' AND tmdb_id IN ({ph(movies)})) OR (type = 'show' AND tmdb_id IN ({ph(shows)}))
                         OR id IN ({ph(add)})){excl}{acl}""", (*movies, *shows, *add, *hidden, *acl_p))
    added = set(add)
    return [it for it in rows if it["id"] in added or it["id"] not in remove]


def _seasons_now(user: dict) -> list[tuple[str, list[dict]]]:
    return [(n, items) for n in SEASONS if _season_window(n)[2] and (items := _season_items(user, n))]


def _seasons_all(user: dict) -> list[tuple[str, list[dict]]]:
    """Every season, also outside its window and without titles: the settings list lets the profile choose in advance."""
    return [(n, _season_items(user, n)) for n in SEASONS]


def _genre_tiles(user: dict, seasons: list | None = None, auto: bool = False) -> list[dict]:
    """Home row "Genre" below "Sender"/"Studios" (user request 2026-11-16): one name tile per genre, the biggest first;
    a seasonal one ("Weihnachten") in front while it is its time."""
    seasons = _seasons_now(user) if seasons is None else seasons
    t = ([{"name": n, "logo": None, "count": len(items), **_season_info(n)} for n, items in seasons]
         + [{"name": g, "logo": None, "count": n} for g, n in _genre_counts(user)])
    return t if auto else _ordered(user, t, "genre_order")


@router.get("/genre")
def api_genre(name: str, user: dict = Depends(auth.current_user)):
    items = _season_items(user, name) if name in SEASONS else [it for it in _genre_pool(user) if name in _genre_set(it["genres"])]
    items.sort(key=_title_key())
    return _with_progress(items, user["id"])


def _season_row(it: dict, remove: set[int] | None = None) -> dict:
    return {"id": it["id"], "type": it["type"], "title": it["title"], "year": it.get("year"),
            "has_poster": it.get("has_poster"), "removed": it["id"] in (remove or ())}


@router.get("/admin/seasons")
def api_admin_seasons(user: dict = Depends(auth.admin_user)):
    """Einstellungen › Saison-Genres: per season the fixed list (in the library or not) and what the admin added or
    took out. Reads every library, also hidden ones."""
    rows = db.q("SELECT id, type, title, year, tmdb_id, has_poster FROM items WHERE type IN ('movie','show') AND missing = 0")
    by_id, by_tmdb = {r["id"]: r for r in rows}, {}
    for r in rows:
        if r["tmdb_id"]:
            by_tmdb.setdefault((r["type"], r["tmdb_id"]), []).append(r)
    custom, out = _season_custom(), []
    for name in SEASONS:
        cust = custom.get(name) or {}
        add, remove = [int(i) for i in cust.get("add") or []], {int(i) for i in cust.get("remove") or []}
        fixed = [{"tmdb_id": tid, "type": typ, "label": label,
                  "items": [_season_row(it, remove) for it in by_tmdb.get((typ, tid), [])]}
                 for typ, src in (("movie", SEASON_EXTRA), ("show", SEASON_EXTRA_TV)) for tid, label in src.get(name, {}).items()]
        fixed.sort(key=lambda f: (not f["items"], f["label"].lower()))
        out.append({"name": name, **_season_info(name), "fixed": fixed, "added": [_season_row(by_id[i]) for i in add if i in by_id]})
    return out


class SeasonCustomBody(BaseModel):
    add: list[int] = []
    remove: list[int] = []


@router.put("/admin/seasons/{name}")
def api_admin_season_set(name: str, body: SeasonCustomBody, user: dict = Depends(auth.admin_user)):
    if name not in SEASONS:
        raise HTTPException(404, "Unbekanntes Saison-Genre")
    c = _season_custom()
    c[name] = {"add": list(dict.fromkeys(body.add)), "remove": sorted(set(body.remove) - set(body.add))}
    db.set_setting("season_custom", json.dumps(c))
    _POOL_CACHE.clear()
    return {"ok": True}


def _hidden_excl() -> tuple[str, list[int]]:
    """Libraries with visibility "hidden" as an SQL fragment (" AND library_id NOT IN (...)", ids)."""
    hidden = [lib["id"] for lib in db.q("SELECT * FROM libraries") if scanner.library_options(lib)["visibility"] == "hidden"]
    return (f" AND library_id NOT IN ({','.join('?' * len(hidden))})" if hidden else ""), hidden


TILE_MIN_TITLES = 2  # home row "Studios": studios with fewer titles would make the row endless
LABEL_GROUPS = {  # home tiles: one tile for a company family. Key = tile name, values = TMDB company/network names it combines
    # (first entry = logo source). The detail pages keep the exact TMDB name. Asked for by the user on 2026-10-29.
    "Warner Bros.": ["Warner Bros. Pictures", "Warner Bros. Television", "Warner Bros. Animation", "Warner Bros. Entertainment"],
    "Nickelodeon": ["Nickelodeon Movies", "Nickelodeon Productions", "Nickelodeon Animation Studio", "Nickelodeon"],
    "HBO": ["HBO", "HBO Max", "Max", "HBO Films", "HBO Entertainment"],
    "Disney": ["Disney+", "Disney Junior", "Disney Channel", "Disney XD"],
    "MGM": ["Metro-Goldwyn-Mayer", "MGM Television", "United Artists", "Orion Pictures", "Amazon MGM Studios", "United Artists Releasing"],
}
_GROUP_OF = {m: g for g, ms in LABEL_GROUPS.items() for m in ms}
_GROUP_RANK = {m: i for ms in LABEL_GROUPS.values() for i, m in enumerate(ms)}


def _group(name: str) -> str:
    return _GROUP_OF.get(name, name)


def _label_rows(user: dict, types: tuple[str, ...]) -> list[dict]:
    acl, acl_p = _acl(user)
    excl, hidden = _hidden_excl()
    ph = ",".join("?" * len(types))
    return _pooled(f"SELECT {ITEM_COLS}, extra FROM items WHERE type IN ({ph}) AND missing = 0 AND extra IS NOT NULL{excl}{acl}",
                   (*types, *hidden, *acl_p))


def _tiles(rows: list[dict], key: str, min_titles: int = 1) -> list[dict]:
    """One tile per label (network or studio) with count and TMDB logo, biggest first."""
    tiles: dict[str, dict] = {}
    for r in rows:
        ex = json.loads(r["extra"] or "{}")
        raw = (ex.get(key) or "").strip()
        if not raw:
            continue
        name = _group(raw)
        t = tiles.setdefault(name, {"name": name, "logo": None, "count": 0, "_rank": 99})
        t["count"] += 1
        rank = _GROUP_RANK.get(raw, 99)  # grouped tiles take the logo of the first-listed company
        if ex.get(key + "_logo") and (not t["logo"] or rank < t["_rank"]):
            t["logo"], t["_rank"] = f"https://image.tmdb.org/t/p/w300{ex[key + '_logo']}", rank
    for t in tiles.values():
        t.pop("_rank")
    return sorted((t for t in tiles.values() if t["count"] >= min_titles), key=lambda t: (-t["count"], t["name"].lower()))


def _ordered(user: dict, tiles: list[dict], key: str) -> list[dict]:
    """The profile's own order (Einstellungen › Sender & Studios); new names follow in the automatic order."""
    p = _prefs(user)
    if p.get("tile_order") != "manual" or not p.get(key):
        return tiles
    pos = {n: i for i, n in enumerate(p[key])}
    return sorted(tiles, key=lambda t: (0, pos[t["name"]]) if t["name"] in pos else (1, 0))  # stable: rest keeps auto order


def _network_tiles(user: dict, auto: bool = False) -> list[dict]:
    """Home row "Sender": broadcaster/streaming service (TMDB network) of the shows the user may see."""
    t = _tiles(_label_rows(user, ("show",)), "network")
    return t if auto else _ordered(user, t, "network_order")


def _studio_tiles(user: dict, auto: bool = False) -> list[dict]:
    """Home row "Studios": first production company of films and shows."""
    t = _tiles(_label_rows(user, ("movie", "show")), "studio", TILE_MIN_TITLES)
    return t if auto else _ordered(user, t, "studio_order")


TILE_ROWS = ("net", "stud", "genre")  # home rows Sender / Studios / Genre - keys of hidden_rows and hidden_tiles ("net:<name>")


def _shown(user: dict, tiles: list[dict], row: str) -> list[dict]:
    """What the profile wants to see of a tile row (Einstellungen › Sender, Studios & Genre, user request 2026-11-17):
    nothing when the whole row is switched off, otherwise without the single tiles it switched off."""
    p = _prefs(user)
    if row in p["hidden_rows"]:
        return []
    off = {k.split(":", 1)[1] for k in p["hidden_tiles"] if k.startswith(row + ":")}
    return [t for t in tiles if t["name"] not in off] if off else tiles


@router.get("/me/tile-order")
def api_tile_order(user: dict = Depends(auth.current_user)):
    """Einstellungen › Sender, Studios & Genre: all tiles in the profile's order (also the hidden ones),
    the automatic order and what the profile switched off."""
    p = _prefs(user)
    seasons = _seasons_all(user)
    return {"mode": p["tile_order"], "networks": _network_tiles(user), "studios": _studio_tiles(user), "genres": _genre_tiles(user, seasons),
            "networks_auto": [t["name"] for t in _network_tiles(user, True)], "studios_auto": [t["name"] for t in _studio_tiles(user, True)],
            "genres_auto": [t["name"] for t in _genre_tiles(user, seasons, auto=True)],
            "hidden_rows": p["hidden_rows"], "hidden_tiles": p["hidden_tiles"]}


def _label_items(user: dict, name: str, movie_key: str, show_key: str) -> list[dict]:
    items = []
    for it in _label_rows(user, ("movie", "show")):
        ex = json.loads(it.pop("extra") or "{}")
        if _group((ex.get(show_key if it["type"] == "show" else movie_key) or "").strip()) == name:
            items.append(it)
    key = _title_key()
    items.sort(key=lambda it: (it["type"] != "show", *key(it)))  # shows first
    return _with_progress(items, user["id"])


@router.get("/sender")
def api_sender(name: str, user: dict = Depends(auth.current_user)):
    """All shows of a broadcaster/streaming service, plus films whose studio carries the same name (Netflix, Disney+ ...)."""
    return _label_items(user, name, "studio", "network")


@router.get("/studio")
def api_studio(name: str, user: dict = Depends(auth.current_user)):
    """All films and shows of a production company."""
    return _label_items(user, name, "studio", "studio")


def _continue_listening(user: dict, limit: int = 20) -> list[dict]:
    """Startseite "Weiterhören" (User-Wunsch 2026-11-18): angefangene, nicht fertig gehörte Hörbücher (Alben einer
    Hörbuch-Mediathek), zuletzt gehörte zuerst; Fortschritt = gehörte Zeit / Gesamtdauer aller Teile."""
    uid = user["id"]
    libs = [l["id"] for l in db.q("SELECT * FROM libraries WHERE type = 'music'") if audiobook_library(l)]
    allowed = allowed_library_ids(user)
    if allowed is not None:
        libs = [x for x in libs if x in allowed]
    if not libs:
        return []
    ph = ",".join("?" * len(libs))
    rows = db.q(f"""SELECT a.id AS album_id, MAX(p.updated_at) AS last_seen FROM progress p JOIN items t ON t.id = p.item_id
                    JOIN items a ON a.id = t.parent_id WHERE p.user_id = ? AND t.type = 'track' AND a.type = 'album'
                    AND t.missing = 0 AND t.library_id IN ({ph}) AND (p.position > 0 OR p.watched = 1)
                    GROUP BY a.id ORDER BY last_seen DESC LIMIT 40""", (uid, *libs))
    out = []
    for r in rows:
        tracks = db.q("""SELECT t.duration, p.position, p.watched FROM items t LEFT JOIN progress p ON p.item_id = t.id AND p.user_id = ?
                         WHERE t.parent_id = ? AND t.type = 'track' AND t.missing = 0""", (uid, r["album_id"]))
        total = sum(t["duration"] or 0 for t in tracks)
        if not tracks or all(t["watched"] for t in tracks):
            continue  # fertig gehoert
        done = sum((t["duration"] or 0) if t["watched"] else (t["position"] or 0) for t in tracks)
        if done <= 0:
            continue
        album = db.q1(f"SELECT {ITEM_COLS} FROM items WHERE id = ?", (r["album_id"],))
        if not album or not age_allowed(user, album):
            continue
        album["artist"] = db.q1("SELECT id, title FROM items WHERE id = ?", (album["parent_id"],))
        album["duration"] = total
        album["progress"] = {"position": done, "duration": total, "watched": False}
        album["last_seen"] = r["last_seen"]
        out.append(album)
        if len(out) >= limit:
            break
    return out


_HOME_CACHE: dict[int, tuple[float, str, str, dict]] = {}  # user id -> (built at, own stamp, shared stamp, data)
_HOME_TTL = 300
_HOME_MIN_REBUILD = 60  # background rebuilds per user at most this often (a running scan changes the library constantly)
_HOME_WAIT = 0.8  # a request waits this long for a background rebuild before it gets the previous start page
_HOME_BUSY: set[int] = set()


def _home_stamp(user: dict) -> tuple[str, str]:
    """Everything the start page of this user depends on, in a few cheap queries, as two parts:
    own = their progress, watch list, ratings and settings (prefs, libraries, age) - a change shows at once;
    shared = the library content, the libraries, the day (daily shuffles) - served from the cache meanwhile."""
    uid = user["id"]
    p = db.q1("SELECT COUNT(*) c, COALESCE(MAX(updated_at), 0) m, COALESCE(SUM(watched), 0) w FROM progress WHERE user_id = ?", (uid,)) or {}
    w = db.q1("SELECT COUNT(*) c, COALESCE(MAX(added_at), 0) m FROM watchlist WHERE user_id = ?", (uid,)) or {}
    r = db.q1("SELECT COUNT(*) c, COALESCE(MAX(updated_at), 0) m FROM ratings WHERE user_id = ?", (uid,)) or {}
    # not MAX(updated_at): background jobs (metadata, logos, analysis) touch some title every few seconds - such
    # changes arrive with _HOME_TTL; new, removed and missing titles count right away
    it = db.q1("SELECT COUNT(*) c, COALESCE(SUM(missing), 0) s, COALESCE(MAX(added_at), 0) a FROM items") or {}
    lib = db.q1("SELECT COUNT(*) n, COALESCE(MAX(created_at), 0) t, GROUP_CONCAT(name || COALESCE(icon, '') || COALESCE(options, '') || COALESCE(position, ''), '|') o FROM libraries") or {}
    own = (user.get("prefs"), user.get("allowed_libraries"), user.get("max_age"), user.get("block_unrated"), user.get("is_admin"))
    return repr((p, w, r, own)), repr((it, lib, int(time.time() // 86400), serverconf.get("combine_recent")))


def _home_rebuild(user: dict, own: str, shared: str) -> None:
    try:
        _HOME_CACHE[user["id"]] = (time.time(), own, shared, _home_build(user))
    except Exception:  # noqa: BLE001
        log.exception("Startseite im Hintergrund nicht aufgebaut")
    finally:
        _HOME_BUSY.discard(user["id"])


@router.get("/home")
def api_home(user: dict = Depends(auth.current_user)):
    """The start page is put together from many rows (~650 queries); it is kept per user (2026-11-21: start page has
    to load fast). Nobody waits for a rebuild any more (2026-11-23: during a scan every request rebuilt it): only a
    change of the user's own (progress, watch list, settings) builds it right away; a changed library or an expired
    _HOME_TTL serves the cached page and rebuilds it in the background, waiting at most _HOME_WAIT for the result."""
    uid = user["id"]
    try:
        own, shared = _home_stamp(user)
    except Exception:  # noqa: BLE001  (e.g. a column missing on an old database: just build it)
        own = shared = None
    hit = _HOME_CACHE.get(uid)
    if own and hit and hit[1] == own:
        age = time.time() - hit[0]
        if (hit[2] == shared and age < _HOME_TTL) or age < _HOME_MIN_REBUILD or uid in _HOME_BUSY:
            return hit[3]
        _HOME_BUSY.add(uid)
        t = threading.Thread(target=_home_rebuild, args=(user, own, shared), daemon=True, name="home")
        t.start()
        t.join(_HOME_WAIT)
        return _HOME_CACHE.get(uid, hit)[3]
    data = _home_build(user)
    if own:
        _HOME_CACHE[uid] = (time.time(), own, shared, data)
    return data


def _home_build(user: dict) -> dict:
    uid = user["id"]
    continue_watching = db.q(f"""SELECT {ITEM_COLS_I}, p.updated_at AS last_seen FROM items i JOIN progress p ON p.item_id = i.id
        WHERE p.user_id = ? AND p.watched = 0 AND p.position > 30 AND i.missing = 0 AND i.type != 'track' AND p.updated_at > ?{_acl(user, "i")[0]}
        ORDER BY p.updated_at DESC LIMIT ?""", (uid, db.now() - serverconf.get("continue_weeks") * 7 * 86400, *_acl(user, "i")[1], serverconf.get("continue_max")))
    for c in continue_watching:
        if c["type"] == "episode":
            season = db.q1("SELECT parent_id, season_number FROM items WHERE id = ?", (c["parent_id"],))
            show = db.q1("SELECT id, title, has_poster FROM items WHERE id = ?", (season["parent_id"],)) if season else None
            c["show"] = show
    # next up: shows where last watched episode has a successor
    next_up = []
    for row in db.q("""SELECT i.id, p.updated_at FROM progress p JOIN items i ON i.id = p.item_id WHERE p.user_id = ? AND i.type = 'episode' AND p.watched = 1
                       ORDER BY p.updated_at DESC LIMIT 30""", (uid,)):
        nxt = api_next_episode(row["id"], user)
        if nxt and not db.q1("SELECT 1 FROM progress WHERE user_id = ? AND item_id = ? AND watched = 1", (uid, nxt["id"])):
            full = db.q1(f"SELECT {ITEM_COLS} FROM items WHERE id = ?", (nxt["id"],))
            if not age_allowed(user, full) or (allowed_library_ids(user) is not None and full["library_id"] not in allowed_library_ids(user)):
                continue
            season = db.q1("SELECT parent_id FROM items WHERE id = ?", (full["parent_id"],))
            full["show"] = db.q1("SELECT id, title, has_poster FROM items WHERE id = ?", (season["parent_id"],))
            if full["show"]["id"] not in {n["show"]["id"] for n in next_up}:
                full["last_seen"] = row["updated_at"]  # when the previous episode was finished: places it in "Weiterschauen"
                next_up.append(full)
    recent_movies = db.q(f"SELECT {ITEM_COLS} FROM items WHERE type = 'movie' AND missing = 0 ORDER BY added_at DESC LIMIT 20")
    recent_episodes = db.q(f"SELECT {ITEM_COLS} FROM items WHERE type = 'episode' AND missing = 0 ORDER BY added_at DESC LIMIT 20")
    for e in recent_episodes:
        season = db.q1("SELECT parent_id FROM items WHERE id = ?", (e["parent_id"],))
        e["show"] = db.q1("SELECT id, title, has_poster FROM items WHERE id = ?", (season["parent_id"],)) if season else None
    libraries = api_libraries(user=user)
    hidden = set((_prefs(user).get("hidden_nav") or []))  # libraries the user switched off for themselves
    per_library = []
    for lib in libraries:
        if lib["options"]["visibility"] != "all" or f"lib:{lib['id']}" in hidden:
            continue
        tops = ("album",) if lib["type"] == "music" else TOP_TYPES[lib["type"]]
        ph = ",".join("?" * len(tops))
        acl, acl_p = _acl(user)
        rows = db.q(f"SELECT {ITEM_COLS} FROM items WHERE library_id = ? AND type IN ({ph}) AND missing = 0{acl} ORDER BY added_at DESC LIMIT 20", (lib["id"], *tops, *acl_p))
        if rows:
            per_library.append({"library": lib, "items": _with_progress(rows, uid)})
    if serverconf.get("combine_recent"):  # "Kürzlich hinzugefügt zusammenfassen": one row per library type
        merged: dict[str, dict] = {}
        for pl in per_library:
            m = merged.setdefault(pl["library"]["type"], {"library": {**pl["library"], "name": TYPE_LABELS[pl["library"]["type"]]}, "items": []})
            m["items"].extend(pl["items"])
        for m in merged.values():
            m["items"] = sorted(m["items"], key=lambda x: -x["added_at"])[:20]
        per_library = list(merged.values())
    for a in (x for pl in per_library if pl["library"]["type"] == "music" for x in pl["items"]):
        a["artist"] = db.q1("SELECT id, title FROM items WHERE id = ?", (a["parent_id"],))
    watchlist = api_watchlist(user)[:20]
    # hero: prefer items with a backdrop, otherwise recent ones (the UI falls back to a frame grab)
    # only what this user has not seen yet: no film they watched or started, no show with even one watched/started episode
    # (user request 2026-12-23); only when everything is seen does it fall back to all titles
    acl, acl_p = _acl(user)
    seen = {r["id"] for r in db.q("""SELECT p.item_id AS id FROM progress p WHERE p.user_id = ? AND (p.watched = 1 OR p.position > 30)
                                     UNION SELECT se.parent_id FROM progress p JOIN items e ON e.id = p.item_id AND e.type = 'episode'
                                     JOIN items se ON se.id = e.parent_id WHERE p.user_id = ? AND (p.watched = 1 OR p.position > 30)""", (uid, uid))}
    pool = []
    for backdrop in (" AND has_backdrop > 0", ""):
        rows = db.q(f"SELECT {ITEM_COLS} FROM items WHERE type IN ('movie','show') AND missing = 0{backdrop}{acl} ORDER BY added_at DESC LIMIT 300", acl_p)
        pool = [r for r in rows if r["id"] not in seen][:30]
        if pool:
            break
    if not pool:  # everything seen: as before
        pool = db.q(f"SELECT {ITEM_COLS} FROM items WHERE type IN ('movie','show') AND missing = 0 AND has_backdrop > 0{acl} ORDER BY added_at DESC LIMIT 30", acl_p) \
            or db.q(f"SELECT {ITEM_COLS} FROM items WHERE type IN ('movie','show') AND missing = 0{acl} ORDER BY added_at DESC LIMIT 30", acl_p)
    hero = _with_progress(random.sample(pool, min(5, len(pool))), uid) if pool else []
    _title_logos(hero)
    # "Weiterschauen" = everything that was started and is not finished: films/episodes with a position, plus the next episode
    # of every show whose last watched episode was finished (next_up) - until the show itself is through (user request 2026-10-30)
    cw_shows = {(c.get("show") or {}).get("id") for c in continue_watching if c.get("show")}
    cw_ids = {c["id"] for c in continue_watching}
    merged = list(continue_watching) + [n for n in next_up[:20] if n["id"] not in cw_ids and (n.get("show") or {}).get("id") not in cw_shows]
    # the most recently watched first - also a show whose last episode was just finished (user request 2026-11-15)
    merged.sort(key=lambda x: x.get("last_seen") or 0, reverse=True)
    seasons = _seasons_now(user)  # "Weihnachten": its own row in front of the genre rows, unseen first, shuffled per day
    season_rows = []
    for n, items in seasons:
        items = list(items)
        random.Random(f"{uid}:{int(time.time() // 86400)}:{n}").shuffle(items)
        season_rows.append({"genre": n, "count": len(items), "items": _with_progress(items[:20], uid)})
    return {
        "hero": hero,
        "continue_listening": _continue_listening(user),
        "recommended": _with_progress(_recommended(user, uid), uid),
        "continue_watching": _with_progress(merged, uid),
        "next_up": _with_progress(next_up[:20], uid),
        "recent_movies": _with_progress(recent_movies, uid),
        "recent_episodes": _with_progress(recent_episodes, uid),
        "per_library": per_library,
        "genre_rows": season_rows + _genre_rows(user, uid),
        "networks": _shown(user, _network_tiles(user), "net"),
        "studios": _shown(user, _studio_tiles(user), "stud"),
        "genres": _shown(user, _genre_tiles(user, seasons), "genre"),
        "libraries": libraries,
        "watchlist": watchlist,
    }


@router.get("/search")
def api_search(q: str, shows: bool = False, user: dict = Depends(auth.current_user)):
    """shows=1 (the drop-down while typing): series instead of their single episodes - a matching episode brings its
    series, every series once, series and films first."""
    if len(q.strip()) < 2:
        return []
    hidden = [lib["id"] for lib in db.q("SELECT * FROM libraries") if scanner.library_options(lib)["visibility"] == "hidden"]
    excl = f" AND library_id NOT IN ({','.join('?' * len(hidden))})" if hidden else ""
    like = f"%{q.strip()}%"
    rows = db.q(f"""SELECT {ITEM_COLS} FROM items WHERE type IN ('movie','show','episode','artist','album','track','video')
                    AND missing = 0 AND (title LIKE ? OR (type IN ('movie','show') AND (genres LIKE ?
                        OR (extra LIKE ? AND EXISTS (SELECT 1 FROM json_each(json_extract(items.extra, '$.cast')) WHERE json_extract(value, '$.name') LIKE ?))))){excl}{_acl(user)[0]}
                    ORDER BY type, sort_title LIMIT 120""", (like, like, like, like, *hidden, *_acl(user)[1]))
    if shows:
        have = {r["id"] for r in rows if r["type"] == "show"}
        ep_ids = [r["id"] for r in rows if r["type"] == "episode"]
        extra = []
        if ep_ids:
            sids = [r["sid"] for r in db.q(f"""SELECT DISTINCT se.parent_id AS sid FROM items e JOIN items se ON se.id = e.parent_id
                                               WHERE e.id IN ({','.join('?' * len(ep_ids))})""", ep_ids) if r["sid"] and r["sid"] not in have]
            if sids:
                extra = db.q(f"SELECT {ITEM_COLS} FROM items WHERE id IN ({','.join('?' * len(sids))}) AND missing = 0{_acl(user)[0]} ORDER BY sort_title",
                             (*sids, *_acl(user)[1]))
        order = {"show": 0, "movie": 1}
        title_hit = q.strip().lower()
        rows = sorted([r for r in rows if r["type"] != "episode"] + extra,
                      key=lambda r: (order.get(r["type"], 2), title_hit not in (r["title"] or "").lower(), r.get("sort_title") or ""))
    return _with_progress(rows, user["id"])


@router.get("/search/typeahead")
def api_search_typeahead(q: str, user: dict = Depends(auth.current_user)):
    """While typing: a few titles and people (cast) to tap on, on every device."""
    q = q.strip()
    if len(q) < 2:
        return {"titles": [], "people": []}
    hidden = [lib["id"] for lib in db.q("SELECT * FROM libraries") if scanner.library_options(lib)["visibility"] == "hidden"]
    excl = f" AND library_id NOT IN ({','.join('?' * len(hidden))})" if hidden else ""
    acl, acl_p = _acl(user)
    like, ql = f"%{q}%", q.lower()
    titles = db.q(f"""SELECT id, title, type, year FROM items WHERE type IN ('movie','show') AND missing = 0 AND title LIKE ?{excl}{acl}
                      ORDER BY CASE WHEN LOWER(title) LIKE ? THEN 0 ELSE 1 END, sort_title LIMIT 6""", (like, *hidden, *acl_p, f"{ql}%"))
    people: dict[str, dict] = {}
    for row in db.q(f"SELECT extra FROM items WHERE type IN ('movie','show') AND missing = 0 AND extra LIKE ?{excl}{acl} LIMIT 400", (like, *hidden, *acl_p)):
        try:
            cast = json.loads(row["extra"] or "{}").get("cast") or []
        except ValueError:
            continue
        for c in cast:
            name = (c.get("name") or "").strip()
            if name and ql in name.lower():
                p = people.setdefault(name, {"id": c.get("id"), "name": name, "count": 0})
                p["count"] += 1
    ranked = sorted(people.values(), key=lambda p: (not p["name"].lower().startswith(ql), -p["count"], p["name"]))[:5]
    return {"titles": titles, "people": ranked}


@router.get("/search/suggest")
def api_search_suggest(user: dict = Depends(auth.current_user)):
    """The TV search screen before anything is typed: genres to pick from and 'Suchempfehlungen für dich'."""
    acl, acl_p = _acl(user)
    counts: dict[str, int] = {}
    for row in db.q(f"SELECT genres FROM items WHERE type IN ('movie','show') AND missing = 0 AND genres IS NOT NULL AND genres != ''{acl}", acl_p):
        for g in _genres(row["genres"]):
            counts[g] = counts.get(g, 0) + 1
    genres = [g for g, _ in sorted(counts.items(), key=lambda x: (-x[1], x[0]))[:12]]
    return {"genres": genres, "items": _with_progress(_recommended(user, user["id"], 24), user["id"])}


# ---------------------------------------------------------------- admin: users, settings, system

@router.get("/users")
def api_users(user: dict = Depends(auth.admin_user)):
    return [auth.public_user(u) for u in db.q("SELECT * FROM users ORDER BY username")]


class UserBody(BaseModel):
    username: str
    password: str | None = None  # empty = generate one
    email: str | None = None
    is_admin: bool = False
    send_mail: bool = False


class UserUpdateBody(BaseModel):
    email: str | None = None
    is_admin: bool | None = None
    username: str | None = None  # rename (admin); for household profiles this changes the shown name


def _public_url(request: Request) -> str:
    return (db.get_setting("public_url") or str(request.base_url)).rstrip("/")


def _send_invitation(request: Request, username: str, email: str, password: str, new_user: bool) -> None:
    subject, body = mail.invitation(username, password, _public_url(request), db.get_setting("server_name") or "Laterna", new_user)
    mail.send(email, subject, body)


@router.get("/users/affected-names")
def api_affected_names(user: dict = Depends(auth.admin_user)):
    """Existing users and profiles whose name is blocked by the filter (they must pick a new one before going on)."""
    out = []
    for u in db.q("SELECT * FROM users"):
        bad = names.offending(u)
        if bad:
            out.append({"id": u["id"], "name": bad})
    return out


@router.post("/users")
def api_add_user(body: UserBody, request: Request, user: dict = Depends(auth.admin_user)):
    """Create a user. Without a password one is generated; with send_mail the credentials go to the user's e-mail.
    The user has to pick a new password at first login."""
    password = body.password or auth.generate_password()
    email = (body.email or "").strip() or None
    if body.send_mail and not email:
        raise HTTPException(400, "Zum Versenden ist eine E-Mail-Adresse nötig")
    if body.send_mail and not mail.configured():
        raise HTTPException(400, "SMTP ist nicht konfiguriert (Einstellungen › E-Mail)")
    names.ensure(body.username)
    try:
        uid = auth.create_user(body.username, password, body.is_admin, email, must_change=True)
    except ValueError as e:
        raise HTTPException(400, str(e))
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "Benutzername bereits vergeben")
    mailed, error = False, None
    if body.send_mail:
        try:
            _send_invitation(request, body.username.strip(), email, password, new_user=True)
            mailed = True
        except RuntimeError as e:
            error = str(e)
    return {"id": uid, "password": None if mailed else password, "mailed": mailed, "error": error}


@router.put("/users/{user_id}")
def api_update_user(user_id: int, body: UserUpdateBody, user: dict = Depends(auth.admin_user)):
    if body.username is not None:
        target = db.q1("SELECT * FROM users WHERE id = ?", (user_id,))
        if not target:
            raise HTTPException(404, "Benutzer nicht gefunden")
        name = body.username.strip()[:80]
        if not name:
            raise HTTPException(400, "Der Name darf nicht leer sein")
        names.ensure(name)
        if target.get("is_managed"):
            db.ex("UPDATE users SET full_name = ? WHERE id = ?", (name, user_id))
        else:
            if db.q1("SELECT 1 FROM users WHERE LOWER(username) = LOWER(?) AND id != ?", (name, user_id)):
                raise HTTPException(400, "Benutzername ist schon vergeben")
            db.ex("UPDATE users SET username = ? WHERE id = ?", (name, user_id))
    if body.email is not None:
        db.ex("UPDATE users SET email = ? WHERE id = ?", (body.email.strip() or None, user_id))
    if body.is_admin is not None:
        if user_id == user["id"] and not body.is_admin:
            raise HTTPException(400, "Eigene Admin-Rechte nicht entziehbar")
        if user_id in auth.owner_ids() and not body.is_admin:
            raise HTTPException(400, "Ein Hauptadmin bleibt Admin. Entziehe zuerst die Rolle Hauptadmin.")
        if not auth.is_owner(user):
            raise HTTPException(403, "Admin-Rechte vergibt und entzieht nur der Hauptadmin")
        db.ex("UPDATE users SET is_admin = ? WHERE id = ?", (int(body.is_admin), user_id))
    return {"ok": True}


@router.post("/users/{user_id}/invite")
def api_invite_user(user_id: int, request: Request, user: dict = Depends(auth.admin_user)):
    """Set a fresh password, mail it to the user and require a change at next login."""
    target = db.q1("SELECT * FROM users WHERE id = ?", (user_id,))
    if not target:
        raise HTTPException(404, "Benutzer nicht gefunden")
    if not target["email"]:
        raise HTTPException(400, "Benutzer hat keine E-Mail-Adresse")
    if not mail.configured():
        raise HTTPException(400, "SMTP ist nicht konfiguriert (Einstellungen › E-Mail)")
    password = auth.generate_password()
    try:
        _send_invitation(request, target["username"], target["email"], password, new_user=False)
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    auth.set_password(user_id, password, must_change=True)  # only after the mail went out
    return {"ok": True}


class OwnerBody(BaseModel):
    user_id: int


def _uname(u) -> str:
    return u["full_name"] or u["username"]


@router.get("/owner")
def api_owner(user: dict = Depends(auth.current_user)):
    ids = auth.owner_ids()
    rows = {r["id"]: r for r in db.q("SELECT id, username, full_name FROM users WHERE id IN (%s)" % ",".join("?" * len(ids)), tuple(ids))} if ids else {}
    owners = [{"id": i, "name": _uname(rows[i])} for i in ids if i in rows]
    return {"owners": owners, "owner_ids": ids, "owner_id": ids[0] if ids else None,
            "owner_name": ", ".join(o["name"] for o in owners) or None, "you": auth.is_owner(user)}


@router.post("/owner")
def api_owner_grant(body: OwnerBody, user: dict = Depends(auth.owner_user)):
    """A Hauptadmin grants the role to another account as well (it becomes admin of Laterna Home); nobody loses it."""
    t = db.q1("SELECT * FROM users WHERE id = ?", (body.user_id,))
    if not t or t["is_managed"] or t["is_guest"] or t["password_hash"] == "!managed":
        raise HTTPException(400, "Nur ein Konto mit eigener Anmeldung kann Hauptadmin werden")
    ids = auth.owner_ids()
    if t["id"] in ids:
        return {"ok": True}
    db.ex("UPDATE users SET is_admin = 1 WHERE id = ?", (t["id"],))  # stays in its own household (user wish 2026-11-21)
    auth.set_owner_ids(ids + [t["id"]])
    events.record("user", f"{user['username']} hat {_uname(t)} zusätzlich die Rolle Hauptadmin erteilt")
    return {"ok": True}


class HhAdminBody(BaseModel):
    on: bool


@router.put("/users/{user_id}/hh-admin")
def api_hh_admin(user_id: int, body: HhAdminBody, user: dict = Depends(auth.household_admin)):
    """Makes a member admin of its household (several per household possible); whoever runs it always is one."""
    t = db.q1("SELECT * FROM users WHERE id = ?", (user_id,))
    if not t or t["is_guest"] or auth.household(t) == "main":
        raise HTTPException(400, "Haushalts-Admins gibt es nur in Haushalten außerhalb von Laterna Home")
    if not user["is_admin"] and auth.household(t) != auth.household(user):
        raise HTTPException(403, "Nur für Mitglieder deines Haushalts")
    if auth.household_owner(t):
        raise HTTPException(400, "Wer den Haushalt führt, ist immer Haushalts-Admin")
    if t["id"] == user["id"]:
        raise HTTPException(400, "Eigene Rechte nicht änderbar")
    db.ex("UPDATE users SET hh_admin = ? WHERE id = ?", (int(body.on), user_id))
    events.record("user", f"{user['username']} hat {_uname(t)} {'zum Haushalts-Admin gemacht' if body.on else 'die Rechte als Haushalts-Admin entzogen'}")
    return {"ok": True}


@router.delete("/owner/{user_id}")
def api_owner_revoke(user_id: int, user: dict = Depends(auth.owner_user)):
    """Takes the role away again (the account stays admin); at least one Hauptadmin always remains."""
    ids = auth.owner_ids()
    if user_id not in ids:
        return {"ok": True}
    if len(ids) == 1:
        raise HTTPException(400, "Es muss immer mindestens einen Hauptadmin geben")
    auth.set_owner_ids([i for i in ids if i != user_id])
    t = db.q1("SELECT username, full_name FROM users WHERE id = ?", (user_id,))
    events.record("user", f"{user['username']} hat {_uname(t) if t else user_id} die Rolle Hauptadmin entzogen")
    return {"ok": True}


@router.delete("/users/{user_id}")
def api_delete_user(user_id: int, user: dict = Depends(auth.admin_user)):
    if user_id in auth.owner_ids():
        raise HTTPException(400, "Ein Hauptadmin kann nicht gelöscht werden. Entziehe zuerst die Rolle Hauptadmin.")
    if user_id == user["id"]:
        raise HTTPException(400, "Eigenen Benutzer nicht löschbar")
    db.ex("DELETE FROM users WHERE home_owner = ?", (user_id,))  # the profiles of that account's household
    db.ex("DELETE FROM users WHERE id = ?", (user_id,))
    db.ex("DELETE FROM households WHERE key = ?", (f"u{user_id}",))
    return {"ok": True}


# ---------------------------------------------------------------- households: names and moving users between them
# A household is "main" (Laterna Home, run by the admins) or "u<id>" (an account outside it plus its profiles).
# Moving keeps the user row (same id): history, progress, ratings, watchlist, picture, PIN, downloads all stay.

def _display(u: dict) -> str:
    return u.get("full_name") or u["username"]


def _household_list() -> list[dict]:
    rows = db.q("SELECT * FROM users ORDER BY is_admin DESC, is_managed, username")
    by_id = {u["id"]: u for u in rows}
    out: dict[str, dict] = {}
    for u in rows:
        key = auth.household(u)
        if key not in out:
            owner = None if key == "main" else by_id.get(int(key[1:]))
            out[key] = {"key": key, "owner_id": owner["id"] if owner else None, "owner_name": _display(owner) if owner else None,
                        "name": auth.household_name(key, _display(owner) if owner else None),
                        "custom_name": bool(db.q1("SELECT 1 FROM households WHERE key = ?", (key,))), "members": []}
        out[key]["members"].append(u["id"])
    return sorted(out.values(), key=lambda h: (h["key"] != "main", h["name"].lower()))


@router.get("/households")
def api_households(user: dict = Depends(auth.admin_user)):
    return _household_list()


@router.get("/households/mine")
def api_my_household(user: dict = Depends(auth.current_user)):
    key = auth.household(user)
    return {"key": key, "name": auth.household_name(key), "can_rename": _may_rename_household(user, key)}


def _may_rename_household(user: dict, key: str) -> bool:
    return bool(user.get("is_admin")) or (key != "main" and key == auth.household(user) and auth.is_household_admin(user))


class HouseholdNameBody(BaseModel):
    name: str = ""  # empty = back to the standard name


@router.put("/households/{key}")
def api_rename_household(key: str, body: HouseholdNameBody, user: dict = Depends(auth.current_user)):
    if not re.fullmatch(r"main|u\d+", key):
        raise HTTPException(404, "Haushalt nicht gefunden")
    if key != "main" and not db.q1("SELECT 1 FROM users WHERE id = ?", (int(key[1:]),)):
        raise HTTPException(404, "Haushalt nicht gefunden")
    if not _may_rename_household(user, key):
        raise HTTPException(403, "Umbenennen kann nur ein Admin oder wer den Haushalt führt")
    name = body.name.strip()[:60]
    if not name:
        db.ex("DELETE FROM households WHERE key = ?", (key,))
    else:
        names.ensure(name)
        if any(h["name"].lower() == name.lower() and h["key"] != key for h in _household_list()):
            raise HTTPException(400, "Einen Haushalt mit diesem Namen gibt es schon")
        db.ex("INSERT INTO households(key, name) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET name = excluded.name", (key, name))
    return {"ok": True, "name": auth.household_name(key)}


class MoveBody(BaseModel):
    target: str                      # "main", "u<id>" (an existing household) or "new" (own new household)
    email: str | None = None         # needed for a new household (the user then signs in on their own)
    login: str | None = None         # login name when a profile becomes an account (default: its shown name)
    name: str | None = None          # name of the new household (optional)
    send_mail: bool = True           # mail the sign-in details (new household)


@router.post("/users/{user_id}/household")
def api_move_user(user_id: int, body: MoveBody, request: Request, user: dict = Depends(auth.admin_user)):
    u = db.q1("SELECT * FROM users WHERE id = ?", (user_id,))
    if not u:
        raise HTTPException(404, "Benutzer nicht gefunden")
    if u["is_admin"]:
        raise HTTPException(400, "Administratoren gehören immer zu Laterna Home – zuerst die Admin-Rechte entziehen")
    if u.get("is_guest"):
        raise HTTPException(400, "Der Gast gehört immer zu Laterna Home")
    src, target = auth.household(u), body.target.strip()
    if target == src or (target == "new" and auth.household_owner(u)):
        raise HTTPException(400, "Der Benutzer ist schon in diesem Haushalt")
    # an account that runs a household takes its profiles along
    members = [m for m in db.q("SELECT * FROM users WHERE home_owner = ?", (user_id,))] if auth.household_owner(u) else []
    moving_ids = {user_id} | {m["id"] for m in members}

    if target == "new":
        email = (body.email or u.get("email") or "").strip()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise HTTPException(400, "Für einen eigenen Haushalt braucht der Benutzer eine gültige E-Mail-Adresse")
        if db.q1("SELECT 1 FROM users WHERE lower(email) = lower(?) AND id != ?", (email, user_id)):
            raise HTTPException(400, "Diese E-Mail-Adresse gehört schon einem anderen Benutzer")
        if body.send_mail and not mail.configured():
            raise HTTPException(400, "SMTP ist nicht konfiguriert (Einstellungen › E-Mail) – ohne Mail-Versand verschieben")
        login = u["username"]
        if u["is_managed"]:
            login = (body.login or _display(u)).strip()[:80]
            if not login:
                raise HTTPException(400, "Bitte einen Anmeldenamen angeben")
            names.ensure(login)
            if db.q1("SELECT 1 FROM users WHERE lower(username) = lower(?) AND id != ?", (login, user_id)):
                raise HTTPException(400, f"Der Anmeldename „{login}“ ist schon vergeben")
        hh_name = (body.name or "").strip()[:60]
        if hh_name:
            names.ensure(hh_name)
            if any(h["name"].lower() == hh_name.lower() for h in _household_list()):
                raise HTTPException(400, "Einen Haushalt mit diesem Namen gibt es schon")
        password = auth.generate_password() if u["is_managed"] else None
        db.ex("UPDATE users SET home = 0, home_owner = NULL, is_managed = 0, email = ?, username = ?, full_name = ? WHERE id = ?",
              (email, login, u.get("full_name") or (_display(u) if u["is_managed"] else None), user_id))
        if password:  # a profile becomes an account: it signs in with its own password from now on
            auth.set_password(user_id, password, must_change=True)
        db.ex("DELETE FROM sessions WHERE user_id = ?", (user_id,))  # off the devices of the old household
        if hh_name:
            db.ex("INSERT INTO households(key, name) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET name = excluded.name", (f"u{user_id}", hh_name))
        mailed, error = False, None
        if password and body.send_mail:
            try:
                _send_invitation(request, login, email, password, new_user=True)
                mailed = True
            except RuntimeError as e:
                error = str(e)
        events.record("user", f"{user['username']} hat {_display(u)} in einen eigenen Haushalt verschoben")
        return {"ok": True, "household": f"u{user_id}", "login": login, "password": None if (mailed or not password) else password,
                "mailed": mailed, "error": error}

    if target == "main":
        new_home, new_owner = 1, None
    elif re.fullmatch(r"u\d+", target):
        owner = db.q1("SELECT * FROM users WHERE id = ?", (int(target[1:]),))
        if not owner or not auth.household_owner(owner):
            raise HTTPException(404, "Diesen Haushalt gibt es nicht")
        if owner["id"] in moving_ids:
            raise HTTPException(400, "Ein Haushalt kann nicht in sich selbst verschoben werden")
        new_home, new_owner = 0, owner["id"]
    else:
        raise HTTPException(400, "Unbekanntes Ziel")
    # profile names must stay unique inside the target household
    stay = [m for m in (auth.household_members({"home": 1}) if target == "main" else auth.household_members(owner)) if m["id"] not in moving_ids]
    taken = {_display(m).lower() for m in stay}
    clash = [_display(m) for m in [u, *members] if _display(m).lower() in taken]
    if clash:
        raise HTTPException(400, f"Im Ziel-Haushalt gibt es schon ein Profil namens „{clash[0]}“ – bitte vorher umbenennen")
    for m in [u, *members]:
        db.ex("UPDATE users SET home = ?, home_owner = ? WHERE id = ?", (new_home, new_owner, m["id"]))
    if members or not u["is_managed"]:
        pass  # the account keeps signing in with its own password; its profiles stay on its devices
    else:
        db.ex("DELETE FROM sessions WHERE user_id = ?", (user_id,))  # a profile leaves the devices of the old household
    if src.startswith("u") and src == f"u{user_id}":
        db.ex("DELETE FROM households WHERE key = ?", (src,))  # that household no longer exists
    events.record("user", f"{user['username']} hat {_display(u)}" + (f" (mit {len(members)} Profil(en))" if members else "") +
                  f" nach „{auth.household_name(target)}“ verschoben")
    return {"ok": True, "household": target, "moved": len(moving_ids)}


class AppPasswordBody(BaseModel):
    password: str = ""  # empty = remove


@router.post("/users/{user_id}/app-password")
def api_set_user_app_password(user_id: int, body: AppPasswordBody, user: dict = Depends(auth.admin_user)):
    """Admin: password a household profile uses to sign in to external apps (Seerr)."""
    target = db.q1("SELECT * FROM users WHERE id = ?", (user_id,))
    if not target or not target.get("is_managed") or target.get("is_guest"):
        raise HTTPException(400, "Nur für Profile im Haushalt")
    try:
        auth.set_app_password(user_id, body.password)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.post("/me/app-password")
def api_set_my_app_password(body: AppPasswordBody, user: dict = Depends(auth.current_user)):
    """A household profile changes its own app password (Seerr)."""
    if not user.get("is_managed") or user.get("is_guest"):
        raise HTTPException(400, "Nur für Profile im Haushalt – Konten melden sich mit ihrem normalen Passwort an")
    try:
        auth.set_app_password(user["id"], body.password)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@router.post("/users/{user_id}/password")
def api_set_user_password(user_id: int, body: PasswordBody, must_change: bool = True, user: dict = Depends(auth.admin_user)):
    try:
        auth.set_password(user_id, body.password, must_change=must_change and user_id != user["id"])
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


SETTING_KEYS = ("tmdb_api_key", "metadata_language", "server_name", "remote_access") + mail.KEYS + oauth.ALL_KEYS
WRITE_ONLY = ("smtp_password",) + oauth.SECRET_KEYS


@router.get("/settings")
def api_settings(request: Request, user: dict = Depends(auth.admin_user)):
    out = {k: db.get_setting(k) for k in SETTING_KEYS}
    for k in WRITE_ONLY:
        out[k] = None
    out["smtp_has_password"] = bool(db.get_setting("smtp_password"))
    for k in oauth.SECRET_KEYS:
        out[f"{k}_set"] = bool(oauth.value(k))
    from ..main import base_url, remote_access_enabled  # noqa: PLC0415  (avoid import cycle at module load)
    out["remote_access"] = remote_access_enabled()
    out["oauth"] = {name: {"configured": oauth.configured(name), "redirect_uri": oauth.redirect_uri(base_url(request), name),
                           "env": {k: bool(os.environ.get("LATERNA_" + k.upper())) for k in p["keys"]}}
                    for name, p in oauth.PROVIDERS.items()}
    out["mail_configured"] = mail.configured()
    out["mail_mode"] = out["mail_mode"] or "smtp"
    out["dkim_key"] = mail.dkim_ready()
    out["tmdb_api_key_env"] = bool(config.TMDB_API_KEY)
    out["tmdb_active"] = bool(metadata.api_key())
    out["lidarr_api_key_set"] = bool(db.get_setting("lidarr_api_key"))
    out["lidarr_active"] = lidarr.configured()
    out["sonarr_api_key_set"] = bool(db.get_setting("sonarr_api_key"))
    out["sonarr_active"] = completeness.sonarr_configured()
    out["radarr_active"] = arr.radarr_configured()
    out["services"] = services.public()
    out["service_types"] = {k: {"label": v["label"], "port": v["port"]} for k, v in services.TYPES.items()}
    out["config"] = {
        "hwaccel": ffmpeg.configured_hwaccel(), "vaapi_device": config.VAAPI_DEVICE, "transcode_dir": str(config.TRANSCODE_DIR),
        "config_dir": str(config.CONFIG_DIR), "scan_interval_hours": serverconf.get("scan_interval_hours"),
        "max_transcode_sessions": serverconf.get("max_transcodes"), "metadata_language": config.METADATA_LANGUAGE,
    }
    return out


class SettingsBody(BaseModel):
    tmdb_api_key: str | None = None
    lidarr_url: str | None = None
    lidarr_api_key: str | None = None  # empty = keep
    sonarr_url: str | None = None
    sonarr_api_key: str | None = None  # empty = keep
    radarr_url: str | None = None
    radarr_api_key: str | None = None  # empty = keep
    metadata_language: str | None = None
    server_name: str | None = None
    mail_mode: str | None = None  # smtp | direct
    mail_hostname: str | None = None
    dkim_enabled: str | None = None  # "1" | "0"
    dkim_selector: str | None = None
    smtp_host: str | None = None
    smtp_port: str | None = None
    smtp_user: str | None = None
    smtp_password: str | None = None  # empty = keep
    smtp_from: str | None = None
    smtp_security: str | None = None
    public_url: str | None = None
    remote_access: str | None = None  # "1" | "0"
    google_client_id: str | None = None
    google_client_secret: str | None = None  # empty = keep
    apple_client_id: str | None = None
    apple_team_id: str | None = None
    apple_key_id: str | None = None
    apple_private_key: str | None = None  # empty = keep


@router.post("/settings")
def api_set_settings(body: SettingsBody, user: dict = Depends(auth.admin_user)):
    if body.mail_mode is not None and body.mail_mode not in ("smtp", "direct"):
        raise HTTPException(400, "mail_mode muss smtp oder direct sein")
    if body.remote_access is not None and body.remote_access not in ("0", "1"):
        raise HTTPException(400, "remote_access muss 0 oder 1 sein")
    if body.public_url and not body.public_url.strip().startswith(("http://", "https://")):
        raise HTTPException(400, "Öffentliche Adresse muss mit http:// oder https:// beginnen")
    if body.lidarr_url and not body.lidarr_url.strip().startswith(("http://", "https://")):
        raise HTTPException(400, "Lidarr-Adresse muss mit http:// oder https:// beginnen")
    if body.sonarr_url and not body.sonarr_url.strip().startswith(("http://", "https://")):
        raise HTTPException(400, "Sonarr-Adresse muss mit http:// oder https:// beginnen")
    if body.radarr_url and not body.radarr_url.strip().startswith(("http://", "https://")):
        raise HTTPException(400, "Radarr-Adresse muss mit http:// oder https:// beginnen")
    if body.apple_private_key and "PRIVATE KEY" not in body.apple_private_key:
        raise HTTPException(400, "Apple-Schlüssel: Inhalt der .p8-Datei einfügen (-----BEGIN PRIVATE KEY----- …)")
    for k in SETTING_KEYS:
        v = getattr(body, k)
        if v is None or (k in WRITE_ONLY and not v):
            continue
        db.set_setting(k, v.strip() or None)
        if k == "tmdb_api_key":
            for f in config.METADATA_DIR.glob("providers-*.json"):
                f.unlink(missing_ok=True)
        if k.startswith("lidarr_"):
            lidarr._cache["artists"] = None
        if k.startswith(("lidarr_", "sonarr_")):
            completeness.invalidate()
        if k.startswith(("sonarr_", "radarr_")):
            arr.invalidate()
    if body.tmdb_api_key:
        from .. import health
        health.recheck_soon()  # a notice about the old key goes away at once
        metadata.retry_unmatched_async()  # titles that stayed unmatched with the old key
    return {"ok": True}


class LidarrTestBody(BaseModel):
    lidarr_url: str | None = None
    lidarr_api_key: str | None = None  # empty = the saved key


@router.post("/settings/lidarr-test")
def api_lidarr_test(body: LidarrTestBody | None = None, user: dict = Depends(auth.admin_user)):
    body = body or LidarrTestBody()
    return lidarr.test(body.lidarr_url, body.lidarr_api_key)


class SonarrTestBody(BaseModel):
    sonarr_url: str | None = None
    sonarr_api_key: str | None = None  # empty = the saved key


@router.post("/settings/sonarr-test")
def api_sonarr_test(body: SonarrTestBody | None = None, user: dict = Depends(auth.admin_user)):
    body = body or SonarrTestBody()
    return completeness.test(body.sonarr_url, body.sonarr_api_key)


class ServiceBody(BaseModel):
    id: str | None = None
    type: str
    name: str | None = None
    url: str | None = None
    api_key: str | None = None  # empty = keep the saved one
    web_url: str | None = None  # None = keep the saved one, "" = none


@router.get("/services")
def api_services(user: dict = Depends(auth.admin_user)):
    return {"services": services.public(), "types": {k: {"label": v["label"], "port": v["port"]} for k, v in services.TYPES.items()}}


@router.post("/services")
def api_service_save(body: ServiceBody, user: dict = Depends(auth.admin_user)):
    try:
        out = services.upsert(body.model_dump())
    except ValueError as e:
        raise HTTPException(400, str(e))
    from .. import health
    arr.invalidate()
    health.recheck_soon()  # new key: the notice goes away (or comes) right away
    return out


@router.delete("/services/{sid}")
def api_service_delete(sid: str, user: dict = Depends(auth.admin_user)):
    if not services.delete(sid):
        raise HTTPException(404, "Dienst nicht gefunden")
    from .. import health
    health.recheck_soon()
    return {"ok": True}


@router.post("/services/test")
def api_service_test(body: ServiceBody, user: dict = Depends(auth.admin_user)):
    return services.test(body.model_dump())


@router.get("/services/discover")
async def api_service_discover(request: Request, type: str | None = None, subnet: str | None = None,
                               user: dict = Depends(auth.admin_user)):
    """Search the LAN for Sonarr, Radarr & co. (given subnet, or the networks of shares, browser and known services)."""
    if type and type not in services.TYPES:
        raise HTTPException(400, "Unbekannter Dienst-Typ")
    subnets = [subnet] if subnet else services.scan_subnets(request.client.host if request.client else None)
    found = await services.discover(subnets, type) if subnets else []
    return {"subnets": subnets, "found": found}


# ---------------------------------------------------------------- setup wizard

class ServerSetupBody(BaseModel):
    server_name: str
    remote_access: bool = True
    public_url: str | None = None


@router.post("/setup/server")
def api_setup_server(body: ServerSetupBody, user: dict = Depends(auth.admin_user)):
    name = body.server_name.strip()
    if not name:
        raise HTTPException(400, "Bitte einen Namen eingeben")
    url = (body.public_url or "").strip().rstrip("/")
    if url and not url.startswith(("http://", "https://")):
        raise HTTPException(400, "Öffentliche Adresse muss mit http:// oder https:// beginnen")
    db.set_setting("server_name", name[:60])
    db.set_setting("remote_access", "1" if body.remote_access else "0")
    if body.public_url is not None:
        db.set_setting("public_url", url or None)
    return {"ok": True}


class TmdbTestBody(BaseModel):
    api_key: str | None = None


@router.post("/settings/tmdb-test")
def api_tmdb_test(body: TmdbTestBody, user: dict = Depends(auth.admin_user)):
    """Checks a TMDB key (typed in or, when empty, the saved one) against TMDB itself."""
    import httpx  # noqa: PLC0415
    key = (body.api_key or "").strip() or metadata.api_key()
    if not key:
        return {"ok": False, "error": "Kein Key eingetragen"}
    bearer = metadata._is_bearer(key)
    try:
        r = httpx.get("https://api.themoviedb.org/3/configuration", timeout=10,
                      params=None if bearer else {"api_key": key},
                      headers={"Accept": "application/json", **({"Authorization": "Bearer " + key} if bearer else {})})
    except httpx.HTTPError as e:
        return {"ok": False, "error": f"TMDB nicht erreichbar ({e.__class__.__name__})"}
    if r.status_code == 401:
        return {"ok": False, "error": "Key ungültig"}
    return {"ok": r.status_code == 200, "error": None if r.status_code == 200 else f"HTTP {r.status_code}"}


@router.get("/setup/checklist")
def api_setup_checklist(user: dict = Depends(auth.admin_user)):
    from .. import setupcheck  # noqa: PLC0415
    items = setupcheck.checklist()
    return {"items": items, "open": sum(1 for i in items if not i["ok"] and i["level"] != "optional")}


@router.get("/system/update")
def api_system_update(force: bool = False, user: dict = Depends(auth.admin_user)):
    from .. import setupcheck  # noqa: PLC0415
    return setupcheck.update_info(force)


@router.post("/setup/done")
def api_setup_done(user: dict = Depends(auth.admin_user)):
    db.set_setting("setup_done", "1")
    return {"ok": True}


class TestMailBody(BaseModel):
    to: str


@router.post("/settings/test-mail")
def api_test_mail(body: TestMailBody, request: Request, user: dict = Depends(auth.admin_user)):
    try:
        via = mail.send(body.to.strip(), f"Testmail von {db.get_setting('server_name') or 'Laterna'}",
                        f"Der Mailversand funktioniert.\n\nServer: {_public_url(request)}\n")
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    return {"ok": True, "via": via}


@router.get("/settings/mail-check")
def api_mail_check(domain: str | None = None, user: dict = Depends(auth.admin_user)):
    """Diagnostics for the built-in mail server: port 25 reachability, DNS records to publish."""
    return mail.diagnose(domain)


@router.post("/settings/dkim-key")
def api_dkim_key(user: dict = Depends(auth.admin_user)):
    try:
        mail.dkim_generate()
    except RuntimeError as e:
        raise HTTPException(500, str(e))
    return {"ok": True, "record": mail.dkim_dns_record()}


@router.get("/system")
def api_system(user: dict = Depends(auth.current_user)):
    from .. import __version__
    import platform
    return {
        "version": __version__, "platform": platform.machine(), "python": platform.python_version(),
        "hardware": ffmpeg.HW.to_dict(), "scan": scanner.scan_state,
        "sessions": streaming.active_sessions() if user["is_admin"] else [],
        "counts": {t: db.q1("SELECT COUNT(*) AS c FROM items WHERE type = ? AND missing = 0", (t,))["c"] for t in ("movie", "show", "episode", "track", "photo", "video")},
        "shares": shares.capability() if user["is_admin"] else None,
    }


@router.post("/system/detect-hardware")
def api_detect_hw(user: dict = Depends(auth.admin_user)):
    return ffmpeg.detect_hardware(force=True).to_dict()


@router.get("/sessions")
def api_sessions(user: dict = Depends(auth.admin_user)):
    return streaming.active_sessions()


@router.delete("/sessions/{session_id}")
def api_stop_session(session_id: str, user: dict = Depends(auth.household_admin)):
    s = streaming.SESSIONS.get(session_id)
    if s and not auth.in_scope(user, s.user_id):
        raise HTTPException(403, "Diese Wiedergabe gehört nicht zu deinem Haushalt")
    streaming.stop_session(session_id)
    return {"ok": True}


@router.get("/health", include_in_schema=False)
def api_health(response: Response):
    response.headers["Access-Control-Allow-Origin"] = "*"  # TV apps check reachability cross-origin
    from .. import __version__, dlna
    return {"ok": True, "app": "laterna", "version": __version__, "name": db.get_setting("server_name") or "Laterna", "id": dlna.device_uuid(),
            "ffmpeg": ffmpeg.HW.ffmpeg_found}


# ------------------------------------------------------------------ page "Erkannte Sprachen" (app/langverify.py)
@router.get("/admin/langdetect")
def api_admin_langdetect(user: dict = Depends(auth.admin_user)):
    """Status of the language check and per show/film what was found."""
    return langverify.overview()


@router.get("/admin/langdetect/unclear/{item_id}")
def api_admin_lang_unclear(item_id: int, user: dict = Depends(auth.admin_user)):
    """Tracks of a show/film without a clear result, one by one with the reason."""
    return langverify.unclear(item_id)


class LangKeepIn(BaseModel):
    keep: bool


@router.post("/admin/langdetect/wrong/{row_id}")
def api_admin_lang_keep(row_id: int, body: LangKeepIn, user: dict = Depends(auth.admin_user)):
    """"Angabe der Datei behalten" (never overruled again) / use the heard language after all."""
    if not langverify.set_keep(row_id, body.keep):
        raise HTTPException(404, "Nicht gefunden")
    return {"ok": True}


@router.get("/admin/langdetect/fix/{row_id}")
def api_admin_lang_fix_plan(row_id: int, undo: bool = False, user: dict = Depends(auth.admin_user)):
    """"In der Datei korrigieren" / "Rückgängig": what would be written, for the question before."""
    try:
        p = langfix.plan(row_id, undo)
    except langfix.Refused as e:
        raise HTTPException(409, str(e)) from e
    return {k: p[k] for k in ("track", "now", "want", "links")}


class LangFixIn(BaseModel):
    undo: bool = False
    links: bool = False  # the admin has seen that the file has more hard links


@router.post("/admin/langdetect/fix/{row_id}")
def api_admin_lang_fix(row_id: int, body: LangFixIn, user: dict = Depends(auth.admin_user)):
    """Write the heard language into the MKV file, or the old values again."""
    try:
        return langfix.write(row_id, body.undo, body.links)
    except langfix.Refused as e:
        raise HTTPException(409, str(e)) from e


@router.post("/items/{item_id}/check-audio-language")
def api_check_audio_language(item_id: int, user: dict = Depends(auth.admin_user)):
    """Listen to the audio tracks of this film/episode/season/show now and compare with the tags of the files."""
    item = db.q1(f"SELECT {ITEM_COLS} FROM items WHERE id = ?", (item_id,))
    if not item or item["type"] not in ("movie", "episode", "video", "season", "show"):
        raise HTTPException(404, "Nicht gefunden")
    _check_access(user, item)
    if not langdetect.available():
        raise HTTPException(400, "Das Sprachmodell fehlt in diesem Image")
    sample = db.q1("""SELECT MIN(e.path) AS p FROM items e LEFT JOIN items s ON s.id = e.parent_id
                      WHERE (e.id = ? OR e.parent_id = ? OR s.parent_id = ?) AND e.path IS NOT NULL AND e.missing = 0""", (item_id,) * 3)
    name = shares.blocked_by(sample["p"])
    if name:
        raise HTTPException(409, shares.blocked_message(name))
    return {"files": langverify.request(item), "paused": langverify.must_pause()}


class LangWatchIn(BaseModel):
    on: bool


@router.post("/admin/langdetect/while-watching")
def api_admin_lang_while_watching(body: LangWatchIn, user: dict = Depends(auth.admin_user)):
    """Switch "Auch prüfen, während jemand schaut"."""
    langverify.set_while_watching(body.on)
    return {"ok": True}


@router.post("/admin/langdetect/run")
def api_admin_langdetect_run(user: dict = Depends(auth.admin_user)):
    """"Jetzt prüfen": all open tracks, also outside the maintenance window."""
    langverify.start_all()
    return {"ok": True}


@router.delete("/admin/langdetect/run")
def api_admin_langdetect_stop(user: dict = Depends(auth.admin_user)):
    """"Anhalten": results stay, the next start goes on from there."""
    langverify.stop_all()
    return {"ok": True}
