"""Account, profile, home users, activity, notifications, reports, streaming services, webhooks, dashboard,
conversions and server settings (the pages behind the settings sidebar)."""
import ipaddress
import json
import os
import random
import re
import secrets
import shutil
import subprocess
import time
from pathlib import Path

import httpx
from fastapi import APIRouter, Depends, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

from .. import __version__, auth, config, db, events, ffmpeg, logbuffer, metadata, names, optimize, scanner, serverconf, streaming, webhooks
from .routes import ITEM_COLS, _acl, _prefs, _with_progress, allowed_library_ids

router = APIRouter(prefix="/api", tags=["konto"])
AVATARS = config.CONFIG_DIR / "avatars"


def _public(u: dict) -> dict:
    return {**auth.public_user(u), "is_managed": bool(u.get("is_managed")), "is_guest": bool(u.get("is_guest")),
            "home": bool(u.get("home")), "has_pin": bool(u.get("pin_hash")), "has_app_password": bool(u.get("app_password_hash")), "created_at": u.get("created_at"),
            "max_age": u.get("max_age"), "block_unrated": bool(u.get("block_unrated"))}


# ---------------------------------------------------------------- profile

class ProfileBody(BaseModel):
    username: str | None = None
    full_name: str | None = None
    email: str | None = None


class RenameBody(BaseModel):
    name: str


@router.post("/me/rename")
def api_me_rename(body: RenameBody, user: dict = Depends(auth.current_user)):
    """Forced rename (the own name is on the block list), used by the TV and the apps."""
    bad = names.offending(user)
    if not bad:
        return {"ok": True}
    err = names.apply_rename(user, body.name)
    if err:
        raise HTTPException(400, err)
    events.record("user", f"„{bad}“ hat sich in „{body.name.strip()}“ umbenannt (Name war gesperrt)")
    return {"ok": True}


@router.get("/me/profile")
def api_profile(user: dict = Depends(auth.current_user)):
    return {**_public(user), "identities": auth.identities(user["id"]), "prefs": _prefs(user)}


@router.put("/me/profile")
def api_update_profile(body: ProfileBody, user: dict = Depends(auth.current_user)):
    if body.username is not None:
        name = body.username.strip()
        if not name:
            raise HTTPException(400, "Benutzername darf nicht leer sein")
        names.ensure(name)
        if db.q1("SELECT 1 FROM users WHERE username = ? AND id != ?", (name, user["id"])):
            raise HTTPException(400, "Benutzername ist schon vergeben")
        db.ex("UPDATE users SET username = ? WHERE id = ?", (name, user["id"]))
    if body.full_name is not None:
        names.ensure(body.full_name)
        db.ex("UPDATE users SET full_name = ? WHERE id = ?", (body.full_name.strip()[:80] or None, user["id"]))
    if body.email is not None:
        email = body.email.strip().lower()
        if email and not auth.valid_email(email):
            raise HTTPException(400, "Ungültige E-Mail-Adresse")
        if email and db.q1("SELECT 1 FROM users WHERE lower(email) = ? AND id != ?", (email, user["id"])):
            raise HTTPException(400, "Diese E-Mail-Adresse gehört schon zu einem anderen Benutzer")
        db.ex("UPDATE users SET email = ? WHERE id = ?", (email or None, user["id"]))
    return _public(db.q1("SELECT * FROM users WHERE id = ?", (user["id"],)))


def _store_avatar(user_id: int, data: bytes) -> None:
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(400, "Bild zu groß (max. 15 MB)")
    AVATARS.mkdir(parents=True, exist_ok=True)
    src, dst = AVATARS / f"{user_id}.upload", AVATARS / f"{user_id}.jpg"
    src.write_bytes(data)
    # square crop + 256 px with ffmpeg (no imaging library needed)
    r = subprocess.run([config.FFMPEG_PATH, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-frames:v", "1",
                        "-vf", "crop='min(iw,ih)':'min(iw,ih)',scale=256:256", "-pix_fmt", "yuvj420p", "-q:v", "3", str(dst)], capture_output=True, timeout=60)
    src.unlink(missing_ok=True)
    if r.returncode != 0 or not dst.exists():
        raise HTTPException(400, "Bild konnte nicht gelesen werden (JPG, PNG oder WebP verwenden)")
    db.ex("UPDATE users SET has_avatar = ? WHERE id = ?", (int(time.time()) % 100000 or 1, user_id))


def _drop_avatar(user_id: int, everything: bool = False) -> None:
    (AVATARS / f"{user_id}.jpg").unlink(missing_ok=True)
    if everything:  # profile deleted: also its saved uploads
        shutil.rmtree(AVATARS / "uploads" / str(user_id), ignore_errors=True)
        (AVATARS / f"{user_id}.picked").unlink(missing_ok=True)
    db.ex("UPDATE users SET has_avatar = 0 WHERE id = ?", (user_id,))


@router.post("/me/avatar")
async def api_avatar_upload(file: UploadFile = File(...), user: dict = Depends(auth.current_user)):
    _store_avatar(user["id"], await file.read())
    _remember_upload(user["id"])
    (AVATARS / f"{user['id']}.picked").unlink(missing_ok=True)
    return {"ok": True}


@router.delete("/me/avatar")
def api_avatar_delete(user: dict = Depends(auth.current_user)):
    _drop_avatar(user["id"])
    return {"ok": True}


# Profile pictures to pick from (also on TVs, where nothing can be uploaded):
#   Klassiker   web/static/avatars/*.png            animals and symbols
#   Figuren     web/static/avatars/figuren/*.png    own flat characters (generator: tools/avatar_figures.py)
#   Sci-Fi      web/static/avatars/scifi/*.png      own genre figures, no existing characters (tools/avatar_scifi.py)
#   Eigene      <config>/avatar-library/*.jpg       pictures the admin adds for everyone
#   Deine Fotos <config>/avatars/uploads/<id>/      the last own uploads, so an upload is never lost by picking a preset
PRESETS = Path(__file__).resolve().parent.parent / "web" / "static" / "avatars"
LIBRARY = config.CONFIG_DIR / "avatar-library"
UPLOADS_KEEP = 5


class PresetBody(BaseModel):
    preset: str


def _uploads_dir(user_id: int) -> Path:
    return AVATARS / "uploads" / str(user_id)


def _remember_upload(user_id: int) -> None:
    d = _uploads_dir(user_id)
    d.mkdir(parents=True, exist_ok=True)
    cur = AVATARS / f"{user_id}.jpg"
    if cur.exists():
        (d / f"{int(time.time() * 1000)}.jpg").write_bytes(cur.read_bytes())
    for old in sorted(d.glob("*.jpg"))[:-UPLOADS_KEEP]:
        old.unlink(missing_ok=True)


def _migrate_upload(user_id: int) -> None:
    """Pictures from before the history existed: keep the current one if it was uploaded (not picked)."""
    cur, d = AVATARS / f"{user_id}.jpg", _uploads_dir(user_id)
    if cur.exists() and not d.exists() and not (AVATARS / f"{user_id}.picked").exists():
        _remember_upload(user_id)


def _preset_file(preset: str, who: dict) -> Path:
    kind, _, name = preset.partition(":")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", name or ""):
        raise HTTPException(400, "Unbekanntes Bild")
    p = {"preset": PRESETS / f"{name}.png", "figur": PRESETS / "figuren" / f"{name}.png", "scifi": PRESETS / "scifi" / f"{name}.png", "eigen": LIBRARY / f"{name}.jpg",
         "upload": _uploads_dir(who["id"]) / f"{name}.jpg"}.get(kind)
    if not p or not p.is_file():
        raise HTTPException(400, "Unbekanntes Bild")
    return p


@router.get("/avatars/presets")
def api_avatar_presets(for_id: int | None = None, user: dict = Depends(auth.current_user)):
    who = _who(user, for_id)
    _migrate_upload(who["id"])
    groups = []
    ups = sorted(_uploads_dir(who["id"]).glob("*.jpg"), reverse=True) if _uploads_dir(who["id"]).exists() else []
    if ups:
        base = "/api/me/avatar/uploads/" if who["id"] == user["id"] else f"/api/home/managed/{who['id']}/avatar/uploads/"
        groups.append({"group": "Deine Fotos", "items": [{"id": f"upload:{p.stem}", "url": base + p.name, "label": None} for p in ups]})
    if LIBRARY.exists() and any(LIBRARY.glob("*.jpg")):
        groups.append({"group": "Von Laterna bereitgestellt", "items": [{"id": f"eigen:{p.stem}", "url": f"/api/avatars/library/{p.name}", "label": None}
                                                     for p in sorted(LIBRARY.glob("*.jpg"))]})
    groups.append({"group": "Figuren", "items": [{"id": f"figur:{p.stem}", "url": f"/static/avatars/figuren/{p.name}", "label": None}
                                                  for p in sorted((PRESETS / "figuren").glob("*.png"))]})
    groups.append({"group": "Sci-Fi", "items": [{"id": f"scifi:{p.stem}", "url": f"/static/avatars/scifi/{p.name}", "label": None}
                                                 for p in sorted((PRESETS / "scifi").glob("*.png"))]})
    groups.append({"group": "Klassiker", "items": [{"id": f"preset:{p.stem}", "url": f"/static/avatars/{p.name}", "label": None}
                                                    for p in sorted(PRESETS.glob("*.png"))]})
    return groups


def _upload_file(user_id: int, name: str) -> FileResponse:
    p = _uploads_dir(user_id) / name
    if not re.fullmatch(r"\d{1,16}\.jpg", name) or not p.is_file():
        raise HTTPException(404)
    return FileResponse(str(p), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


@router.get("/me/avatar/uploads/{name}")
def api_my_uploads(name: str, user: dict = Depends(auth.current_user)):
    return _upload_file(user["id"], name)


@router.get("/home/managed/{user_id}/avatar/uploads/{name}")
def api_profile_uploads(user_id: int, name: str, user: dict = Depends(auth.current_user)):
    _who(user, user_id)
    return _upload_file(user_id, name)


def _delete_upload(user_id: int, name: str) -> None:
    p = _uploads_dir(user_id) / name
    if not re.fullmatch(r"\d{1,16}\.jpg", name) or not p.is_file():
        raise HTTPException(404, "Foto nicht gefunden")
    p.unlink()


@router.delete("/me/avatar/uploads/{name}")
def api_my_upload_delete(name: str, user: dict = Depends(auth.current_user)):
    _delete_upload(user["id"], name)
    return {"ok": True}


@router.delete("/home/managed/{user_id}/avatar/uploads/{name}")
def api_profile_upload_delete(user_id: int, name: str, user: dict = Depends(auth.current_user)):
    _who(user, user_id)
    _delete_upload(user_id, name)
    return {"ok": True}


# ---- admin overview: every account's current picture and saved photos (keeps the avatar folder tidy)
@router.get("/admin/avatars")
def api_admin_avatars(user: dict = Depends(auth.admin_user)):
    rows = db.q("SELECT * FROM users ORDER BY is_admin DESC, username")
    names = {u["id"]: u["full_name"] or u["username"] for u in rows}
    out = []
    for u in rows:
        _migrate_upload(u["id"])
        d, cur = _uploads_dir(u["id"]), AVATARS / f"{u['id']}.jpg"
        ups = sorted(d.glob("*.jpg"), reverse=True) if d.exists() else []
        hh = auth.household(u)
        out.append({"id": u["id"], "name": u["full_name"] or u["username"], "is_managed": bool(u["is_managed"]),
                    "household": auth.household_name(hh, None if hh == "main" else names.get(int(hh[1:]), "?")),
                    "current": f"/api/users/{u['id']}/avatar?v={u['has_avatar']}" if cur.exists() else None,
                    "current_size": cur.stat().st_size if cur.exists() else 0,
                    "uploads": [{"name": p.name, "url": f"/api/admin/avatars/{u['id']}/uploads/{p.name}", "size": p.stat().st_size} for p in ups]})
    return out


@router.get("/admin/avatars/{user_id}/uploads/{name}")
def api_admin_upload(user_id: int, name: str, user: dict = Depends(auth.admin_user)):
    return _upload_file(user_id, name)


@router.delete("/admin/avatars/{user_id}/uploads/{name}")
def api_admin_upload_delete(user_id: int, name: str, user: dict = Depends(auth.admin_user)):
    _delete_upload(user_id, name)
    return {"ok": True}


@router.delete("/admin/avatars/{user_id}/current")
def api_admin_current_delete(user_id: int, user: dict = Depends(auth.admin_user)):
    _drop_avatar(user_id)
    return {"ok": True}


@router.get("/avatars/library/{name}")
def api_library_picture(name: str, user: dict = Depends(auth.current_user)):
    p = LIBRARY / name
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}\.jpg", name) or not p.is_file():
        raise HTTPException(404)
    return FileResponse(str(p), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


# admins add pictures for everyone ("Eigene")
@router.post("/avatars/library")
async def api_library_add(file: UploadFile = File(...), user: dict = Depends(auth.admin_user)):
    LIBRARY.mkdir(parents=True, exist_ok=True)
    data = await file.read()
    if len(data) > 15 * 1024 * 1024:
        raise HTTPException(400, "Bild zu groß (max. 15 MB)")
    name = re.sub(r"[^A-Za-z0-9_-]+", "-", Path(file.filename or "bild").stem)[:30].strip("-") or "bild"
    while (LIBRARY / f"{name}.jpg").exists():
        name = f"{name[:24]}-{secrets.token_hex(2)}"
    src = LIBRARY / f".{name}.upload"
    src.write_bytes(data)
    r = subprocess.run([config.FFMPEG_PATH, "-hide_banner", "-loglevel", "error", "-y", "-i", str(src), "-frames:v", "1",
                        "-vf", "crop='min(iw,ih)':'min(iw,ih)',scale=256:256", "-q:v", "3", str(LIBRARY / f"{name}.jpg")], capture_output=True, timeout=60)
    src.unlink(missing_ok=True)
    if r.returncode != 0:
        raise HTTPException(400, "Bild konnte nicht gelesen werden (JPG, PNG oder WebP verwenden)")
    return {"name": name}


@router.delete("/avatars/library/{name}")
def api_library_delete(name: str, user: dict = Depends(auth.admin_user)):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", name):
        raise HTTPException(400)
    (LIBRARY / f"{name}.jpg").unlink(missing_ok=True)
    return {"ok": True}


def _who(user: dict, for_id: int | None) -> dict:
    """The profile the picture is for: oneself, or a profile one manages."""
    if not for_id or for_id == user["id"]:
        return user
    target = db.q1("SELECT * FROM users WHERE id = ?", (for_id,))
    if not target or not _can_set_picture(user, target):
        raise HTTPException(404, "Profil nicht gefunden")
    return target


def _can_set_picture(user: dict, target: dict) -> bool:
    """Profile pictures: whoever manages the profile - and the admin for every account and profile, any household."""
    return bool(user["is_admin"]) or _can_manage(user, target)


def _pick(who: dict, preset: str) -> None:
    _migrate_upload(who["id"])
    _store_avatar(who["id"], _preset_file(preset, who).read_bytes())
    (AVATARS / f"{who['id']}.picked").write_text(preset)  # not an upload: no need to keep it in "Deine Fotos"


@router.post("/me/avatar/preset")
def api_avatar_preset(body: PresetBody, user: dict = Depends(auth.current_user)):
    _pick(user, body.preset)
    return {"ok": True}


@router.post("/home/managed/{user_id}/avatar/preset")
def api_profile_avatar_preset(user_id: int, body: PresetBody, user: dict = Depends(auth.current_user)):
    target = db.q1("SELECT * FROM users WHERE id = ?", (user_id,))
    if not target or not _can_set_picture(user, target):
        raise HTTPException(404, "Profil nicht gefunden")
    _pick(target, body.preset)
    return {"ok": True}


# Profile pictures of the profiles in one's own household (Laterna Home: admins, own household: its owner)
@router.post("/home/managed/{user_id}/avatar")
async def api_profile_avatar_upload(user_id: int, file: UploadFile = File(...), user: dict = Depends(auth.current_user)):
    target = db.q1("SELECT * FROM users WHERE id = ?", (user_id,))
    if not target or not _can_set_picture(user, target):
        raise HTTPException(404, "Profil nicht gefunden")
    _store_avatar(user_id, await file.read())
    _remember_upload(user_id)
    (AVATARS / f"{user_id}.picked").unlink(missing_ok=True)
    return {"ok": True}


@router.delete("/home/managed/{user_id}/avatar")
def api_profile_avatar_delete(user_id: int, user: dict = Depends(auth.current_user)):
    target = db.q1("SELECT * FROM users WHERE id = ?", (user_id,))
    if not target or not _can_set_picture(user, target):
        raise HTTPException(404, "Profil nicht gefunden")
    _drop_avatar(user_id)
    return {"ok": True}


@router.get("/users/{user_id}/avatar")
def api_avatar(user_id: int, user: dict = Depends(auth.current_user)):
    p = AVATARS / f"{user_id}.jpg"
    if not p.exists():
        raise HTTPException(404)
    return FileResponse(str(p), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400"})


# ---------------------------------------------------------------- two-factor authentication

class CodeBody(BaseModel):
    code: str


@router.post("/me/2fa/setup")
def api_2fa_setup(user: dict = Depends(auth.current_user)):
    if user["totp_enabled"]:
        raise HTTPException(400, "Zwei-Faktor-Authentifizierung ist bereits aktiv")
    secret = auth.totp_new_secret()
    db.ex("UPDATE users SET totp_secret = ? WHERE id = ?", (secret, user["id"]))
    uri = auth.totp_uri(secret, user.get("email") or user["username"], db.get_setting("server_name") or "Laterna")
    import segno
    qr = segno.make(uri, error="m").svg_data_uri(scale=5, dark="#111", light="#fff")
    return {"secret": secret, "uri": uri, "qr": qr}


@router.post("/me/2fa/enable")
def api_2fa_enable(body: CodeBody, user: dict = Depends(auth.current_user)):
    if not user["totp_secret"] or not auth.totp_verify(user["totp_secret"], body.code):
        raise HTTPException(400, "Code ungültig. Uhrzeit des Handys prüfen und den aktuellen Code eingeben.")
    db.ex("UPDATE users SET totp_enabled = 1 WHERE id = ?", (user["id"],))
    events.record("user", f"{user['username']} hat die Zwei-Faktor-Authentifizierung aktiviert")
    return {"ok": True}


@router.post("/me/2fa/disable")
def api_2fa_disable(body: CodeBody, user: dict = Depends(auth.current_user)):
    if user["totp_enabled"] and not auth.totp_verify(user["totp_secret"], body.code):
        raise HTTPException(400, "Code ungültig")
    db.ex("UPDATE users SET totp_enabled = 0, totp_secret = NULL WHERE id = ?", (user["id"],))
    return {"ok": True}


# ---------------------------------------------------------------- devices (sessions) and account deletion

def _device_name(ua: str | None) -> str:
    ua = ua or ""
    if ua.startswith("Laterna TV-App ("):  # set when a TV is paired: "Laterna TV-App (Samsung UE55KU6170)"
        return "Fernseher: " + ua[len("Laterna TV-App ("):].rstrip(")")
    if "LaternaAndroid/" in ua:
        return "Laterna-App auf " + ("Android TV / Fire TV" if "LaternaTV" in ua else "Android")
    if "LaternaDesktop/" in ua:
        osname = next((o for k, o in (("Windows", "Windows"), ("Mac OS X", "macOS"), ("Linux", "Linux")) if k in ua), "")
        return "Laterna Desktop" + (" auf " + osname if osname else "")
    if ua.startswith("Seerr/"):  # "Mit Jellyfin anmelden" on the request page
        return "Seerr (Anmeldung)"
    if "Tizen" in ua or "SMART-TV" in ua:
        return "Samsung-Fernseher"
    browser = next((b for k, b in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chrome/", "Chrome"), ("Safari/", "Safari"))
                    if k in ua), "Unbekannter Client")
    osname = next((o for k, o in (("Windows", "Windows"), ("Android", "Android"), ("iPhone", "iPhone"), ("iPad", "iPad"),
                                  ("Mac OS X", "macOS"), ("CrOS", "ChromeOS"), ("Linux", "Linux")) if k in ua), "")
    if "python" in ua.lower() or "curl" in ua.lower():
        return "Skript / API"
    return f"{browser} auf {osname}" if osname else browser


def _sessions(user_ids: list[int]) -> list[dict]:
    if not user_ids:
        return []
    return db.q(f"""SELECT s.token, s.user_id, s.created_at, s.last_seen, s.user_agent, s.ip, s.label, s.client_ip, s.client_internal_ip, u.username, u.full_name, u.is_managed
                    FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.user_id IN ({','.join('?' * len(user_ids))}) AND s.expires_at > ?
                    ORDER BY s.last_seen DESC""", (*user_ids, db.now()))


def _tv_labels() -> dict:
    """Names given to Samsung TVs (Einstellungen › Samsung TV), by address: the same TV must carry the same name everywhere."""
    from .. import tizen
    return {t["ip"]: t["label"] for t in tizen.tvs() if t.get("label") and t.get("ip")}


def _ip_scope(ip: str | None) -> str | None:
    """"intern" for a private/LAN address, "extern" for a public one, None if unknown."""
    try:
        a = ipaddress.ip_address((ip or "").strip())
    except ValueError:
        return None
    return "intern" if (a.is_private or a.is_loopback or a.is_link_local) else "extern"


def _vkey(v: str | None) -> tuple:
    """Version string -> comparable tuple of ints, so 1.10.8 sorts above 1.9.0."""
    return tuple(int(x) for x in re.findall(r"\d+", v or "")) or (0,)


def _app_info(ua: str | None) -> tuple[str | None, str | None]:
    """(platform, installed app version) read from the user agent. Browsers have no app version (the web UI is
    always the current one), so they return (None, None). The Samsung TV carries no version in its agent - the
    installed version is looked up from the TV store by address instead."""
    ua = ua or ""
    m = re.search(r"LaternaDesktop/([0-9.]+)", ua)
    if m:
        return "desktop", m.group(1)
    m = re.search(r"LaternaAndroid/([0-9.]+)", ua)
    if m:
        return ("androidtv" if "LaternaTV" in ua else "android"), m.group(1)
    if ua.startswith("Laterna TV-App ("):
        return "tv", None
    return None, None


def _tv_versions() -> dict:
    """Installed TV-app version per Samsung TV address, from the TV store (highest version if several apps are recorded)."""
    from .. import tizen
    out = {}
    for t in tizen.tvs():
        ip = t.get("ip")
        vers = [a.get("version") for a in (t.get("apps") or {}).values() if a.get("version")]
        if ip and vers:
            out[ip] = max(vers, key=_vkey)
    return out


def _latest_versions() -> dict:
    """Newest available version per platform - the same numbers the apps use for their own update check."""
    from .. import tizen
    from . import desktop
    m = desktop._manifest()
    return {"desktop": m.get("version"), "android": m.get("android_version"),
            "androidtv": m.get("android_version"), "tv": tizen.TVAPP_VERSION}


def _watch_info(it: dict | None, base: dict) -> dict:
    """Readable "now playing" info: for an episode the show, the S../F.. and the episode title; otherwise the title."""
    out = {"method": base.get("method"), "position": base.get("position")}
    if not it:
        out.update(kind="movie", name=base.get("title") or "", show=None, episode=None)
        return out
    if it.get("type") == "episode":
        season = db.q1("SELECT parent_id FROM items WHERE id = ?", (it["parent_id"],)) if it.get("parent_id") else None
        show = db.q1("SELECT title FROM items WHERE id = ?", (season["parent_id"],)) if season and season.get("parent_id") else None
        se = None
        if it.get("season_number") is not None and it.get("episode_number") is not None:
            se = f"S{it['season_number']:02d} F{it['episode_number']:02d}"
        out.update(kind="episode", show=show["title"] if show else None, episode=se, name=it["title"])
    else:
        out.update(kind=it.get("type") or "movie", name=it["title"], show=None, episode=None)
    return out


def _watching_map() -> dict:
    out = {}
    for w in streaming.active_sessions():
        if not w.get("login_session"):
            continue
        it = db.q1("SELECT * FROM items WHERE id = ?", (w["item_id"],))
        out[w["login_session"]] = _watch_info(it, w)
    return out


def _device(r: dict, current: str | None, tv_labels: dict | None = None,
            latest: dict | None = None, tv_versions: dict | None = None, watching: dict | None = None) -> dict:
    label = r.get("label")
    if not label and (r.get("user_agent") or "").startswith("Laterna TV-App"):
        label = (tv_labels if tv_labels is not None else _tv_labels()).get(r["ip"])
    platform, version = _app_info(r.get("user_agent"))
    if platform == "tv" and not version:
        version = (tv_versions if tv_versions is not None else _tv_versions()).get(r["ip"])
    newest = (latest if latest is not None else _latest_versions()).get(platform) if platform else None
    status = None  # None = browser / unknown: no version badge at all
    if version and newest:
        status = "current" if _vkey(version) >= _vkey(newest) else "outdated"
    return {"id": auth.session_id(r["token"]), "name": _device_name(r["user_agent"]), "label": label, "ip": r["ip"], "created_at": r["created_at"],
            "last_seen": r["last_seen"], "current": auth.session_id(r["token"]) == current, "user_id": r["user_id"],
            "user": r["full_name"] or r["username"], "profile": bool(r["is_managed"]),
            "app_version": version, "latest_version": newest, "update_status": status, "ip_scope": _ip_scope(r["ip"]), "client_ip": r.get("client_ip"), "client_ip_scope": _ip_scope(r.get("client_ip")), "client_internal_ip": r.get("client_internal_ip"), "watching": (watching or {}).get(auth.session_id(r["token"]))}


def _my_device_users(user: dict) -> list[int]:
    """Own account plus the profiles one manages (their devices are the family's devices too)."""
    return [user["id"]] + [u["id"] for u in auth.household_members(user) if u["id"] != user["id"] and _can_manage(user, u)]


class ClientIpBody(BaseModel):
    ip: str | None = None       # external (public) IP, looked up by the device
    internal: str | None = None  # internal/LAN IP, only available to native apps (not browsers)


@router.post("/me/client-ip")
def api_client_ip(body: ClientIpBody, request: Request, user: dict = Depends(auth.current_user)):
    """The client reports its own public IP (looked up at an external "what is my IP" service), so a device behind
    a reverse proxy still shows its real external address. Self-reported, for display only - never for auth."""
    token = request.headers.get("x-laterna-token") or request.cookies.get(auth.COOKIE_NAME) or request.query_params.get("token")
    if not token:
        return {"ok": False}
    if body.ip:
        try:
            a = ipaddress.ip_address(body.ip.strip())
            if not (a.is_private or a.is_loopback or a.is_link_local):
                db.ex("UPDATE sessions SET client_ip = ? WHERE token = ?", (str(a), token))
        except ValueError:
            pass
    if body.internal:
        try:
            b = ipaddress.ip_address(body.internal.strip())
            if b.is_private:
                db.ex("UPDATE sessions SET client_internal_ip = ? WHERE token = ?", (str(b), token))
        except ValueError:
            pass
    return {"ok": True}


@router.get("/me/devices")
def api_devices(user: dict = Depends(auth.current_user)):
    tvl, latest, tvv = _tv_labels(), _latest_versions(), _tv_versions()
    watching = _watching_map()
    order = {m["id"]: i for i, m in enumerate(auth.household_members(user))}
    return [dict(_device(r, user.get("_session"), tvl, latest, tvv, watching), order=order.get(r["user_id"], 999)) for r in _sessions(_my_device_users(user))]


def _sign_out(device_id: str, user_ids: list[int]) -> None:
    for r in _sessions(user_ids):
        if auth.session_id(r["token"]) == device_id:
            db.ex("DELETE FROM sessions WHERE token = ?", (r["token"],))
            return
    raise HTTPException(404, "Gerät nicht gefunden")


class DeviceLabel(BaseModel):
    label: str


def _rename(device_id: str, user_ids: list[int], label: str) -> None:
    for r in _sessions(user_ids):
        if auth.session_id(r["token"]) == device_id:
            db.ex("UPDATE sessions SET label = ? WHERE token = ?", (label.strip()[:60] or None, r["token"]))
            if (r.get("user_agent") or "").startswith("Laterna TV-App"):  # a Samsung TV: rename it on the Samsung TV page too
                from .. import tizen
                items = tizen.tvs()
                for t in items:
                    if t.get("ip") == r["ip"]:
                        t["label"] = label.strip()[:60] or None
                tizen.save_tvs(items)
            return
    raise HTTPException(404, "Gerät nicht gefunden")


@router.patch("/me/devices/{device_id}")
def api_device_rename(device_id: str, body: DeviceLabel, user: dict = Depends(auth.current_user)):
    """Own name for a device, e.g. "Handy Natascha", so everyone knows who uses it."""
    _rename(device_id, _my_device_users(user), body.label)
    return {"ok": True}


@router.patch("/admin/devices/{device_id}")
def api_admin_device_rename(device_id: str, body: DeviceLabel, user: dict = Depends(auth.household_admin)):
    _rename(device_id, _scoped_user_ids(user), body.label)
    return {"ok": True}



@router.delete("/me/devices/{device_id}")
def api_device_remove(device_id: str, user: dict = Depends(auth.household_admin)):
    """Sign a device out - only the admin (signing out the own browser goes through /auth/logout)."""
    _sign_out(device_id, _my_device_users(user))
    return {"ok": True}


def _profile_order(users: list[dict]) -> dict:
    """Position of every account in its household, exactly as on the profile choice (Startmenü)."""
    order, seen = {}, set()
    for u in users:
        h = auth.household(u)
        if h in seen:
            continue
        seen.add(h)
        for i, m in enumerate(auth.household_members(u)):
            order[m["id"]] = i
    return order


def _scoped_user_ids(user: dict) -> list[int]:
    """Accounts whose devices this admin manages: all (server admin) or the own household's (household admin)."""
    ids = auth.scope_ids(user)
    return [u["id"] for u in db.q("SELECT id FROM users") if ids is None or u["id"] in ids]


# ---- admin: every device of every account (household admin: of the own household)
@router.get("/admin/devices")
def api_admin_devices(user: dict = Depends(auth.household_admin)):
    ids = auth.scope_ids(user)
    users = [u for u in db.q("SELECT * FROM users") if ids is None or u["id"] in ids]
    names = {u["id"]: u["full_name"] or u["username"] for u in users}
    hh = {u["id"]: auth.household(u) for u in users}
    auth.prune_seerr()  # older Seerr sign-ins from before the clean-up existed
    out, tvl, latest, tvv = [], _tv_labels(), _latest_versions(), _tv_versions()
    watching = _watching_map()
    order = _profile_order(users)
    for r in _sessions([u["id"] for u in users]):
        d = _device(r, user.get("_session"), tvl, latest, tvv, watching)
        d["order"] = order.get(r["user_id"], 999)
        h = hh.get(r["user_id"], "main")
        d["household"] = auth.household_name(h, None if h == "main" else names.get(int(h[1:]), "?"))
        out.append(d)
    return out


@router.get("/admin/devices-idle")
def api_admin_devices_idle(user: dict = Depends(auth.household_admin)):
    """Accounts and profiles without any signed-in device - so they don't vanish from the list (with their last activity)."""
    ids = auth.scope_ids(user)
    users = [u for u in db.q("SELECT * FROM users WHERE is_guest = 0 OR is_guest IS NULL") if ids is None or u["id"] in ids]
    names = {u["id"]: u["full_name"] or u["username"] for u in users}
    active = {r["user_id"] for r in db.q("SELECT DISTINCT user_id FROM sessions WHERE expires_at > ?", (db.now(),))}
    last = {r["user_id"]: r["m"] for r in db.q("SELECT user_id, MAX(last_seen) m FROM sessions GROUP BY user_id")}
    out, order = [], _profile_order(users)
    for u in users:
        if u["id"] in active:
            continue
        h = auth.household(u)
        out.append({"user_id": u["id"], "user": names[u["id"]], "profile": bool(u["is_managed"]), "last_seen": last.get(u["id"]), "order": order.get(u["id"], 999),
                    "household": auth.household_name(h, None if h == "main" else names.get(int(h[1:]), "?"))})
    return out


@router.delete("/admin/devices/{device_id}")
def api_admin_device_remove(device_id: str, user: dict = Depends(auth.household_admin)):
    _sign_out(device_id, _scoped_user_ids(user))
    return {"ok": True}


class DeleteAccountBody(BaseModel):
    password: str | None = None


@router.post("/me/delete")
def api_delete_account(body: DeleteAccountBody, response: Response, user: dict = Depends(auth.current_user)):
    if user["is_admin"] and db.q1("SELECT COUNT(*) AS c FROM users WHERE is_admin = 1")["c"] <= 1:
        raise HTTPException(400, "Der letzte Administrator kann sein Konto nicht löschen")
    if user["password_hash"] not in ("!external", "!managed") and not auth.verify_password(body.password or "", user["password_hash"]):
        raise HTTPException(400, "Passwort falsch")
    (AVATARS / f"{user['id']}.jpg").unlink(missing_ok=True)
    db.ex("DELETE FROM users WHERE id = ?", (user["id"],))
    response.delete_cookie(auth.COOKIE_NAME)
    return {"ok": True}


# ---------------------------------------------------------------- home tabs: profile, activity, trending

def _decorate(rows: list[dict], uid: int) -> list[dict]:
    rows = _with_progress(rows, uid)
    for r in rows:
        if r["type"] == "episode" and r["parent_id"]:
            season = db.q1("SELECT parent_id FROM items WHERE id = ?", (r["parent_id"],))
            r["show"] = db.q1("SELECT id, title, has_poster FROM items WHERE id = ?", (season["parent_id"],)) if season else None
    return rows


def _lib_clause(user: dict, alias: str = "i") -> tuple[str, tuple]:
    return _acl(user, alias)


@router.get("/me/overview")
def api_overview(user: dict = Depends(auth.current_user)):
    uid = user["id"]
    clause, params = _lib_clause(user)
    cols = ", ".join("i." + c.strip() for c in ITEM_COLS.split(","))
    recent = db.q(f"""SELECT {cols}, p.updated_at AS watched_at FROM progress p JOIN items i ON i.id = p.item_id
                      WHERE p.user_id = ? AND p.watched = 1 AND i.missing = 0{clause} ORDER BY p.updated_at DESC LIMIT 30""", (uid, *params))
    stats = db.q1("""SELECT COUNT(*) AS watched, COALESCE(SUM(i.duration), 0) AS seconds,
                     SUM(i.type = 'movie') AS movies, SUM(i.type = 'episode') AS episodes
                     FROM progress p JOIN items i ON i.id = p.item_id WHERE p.user_id = ? AND p.watched = 1""", (uid,))
    plays = db.q1("SELECT COUNT(*) AS c FROM plays WHERE user_id = ? AND started_at > ?", (uid, db.now() - 30 * 86400))["c"]
    wl = db.q1("SELECT COUNT(*) AS c FROM watchlist WHERE user_id = ?", (uid,))["c"]
    return {"user": _public(user), "stats": {**stats, "plays_30d": plays, "watchlist": wl}, "recent": _decorate(recent, uid)}


@router.get("/activity")
def api_activity(user: dict = Depends(auth.current_user)):
    """Recently watched by you and by users who share their history."""
    clause, params = _lib_clause(user)
    cols = ", ".join("i." + c.strip() for c in ITEM_COLS.split(","))
    rows = db.q(f"""SELECT {cols}, p.updated_at AS at, u.id AS uid, u.username, u.full_name, u.has_avatar, u.prefs AS uprefs
                    FROM progress p JOIN items i ON i.id = p.item_id JOIN users u ON u.id = p.user_id
                    WHERE p.watched = 1 AND i.missing = 0{clause} ORDER BY p.updated_at DESC LIMIT 200""", params)
    from .routes import history_uids
    allowed = history_uids(user)
    out = []
    for r in rows:
        if r["uid"] not in allowed:
            continue
        who = {"id": r.pop("uid"), "name": r.pop("full_name") or r["username"].split("@")[0],
               "avatar_url": f"/api/users/{r['id']}/avatar" if r.pop("has_avatar") else None, "me": False}
        who["avatar_url"] = f"/api/users/{who['id']}/avatar" if who["avatar_url"] else None
        who["me"] = who["id"] == user["id"]
        r.pop("username"), r.pop("uprefs")
        out.append({"who": who, "at": r.pop("at"), "item": r})
        if len(out) >= 60:
            break
    items = _decorate([o["item"] for o in out], user["id"])
    for o, it in zip(out, items):
        o["item"] = it
    return out


@router.get("/trending")
def api_trending(user: dict = Depends(auth.current_user)):
    """Most played on this server in the last 30 days (episodes grouped by show)."""
    clause, params = _lib_clause(user)
    rows = db.q(f"""SELECT COALESCE(s.parent_id, i.id) AS top, COUNT(*) AS n, COUNT(DISTINCT p.user_id) AS users
                    FROM plays p JOIN items i ON i.id = p.item_id LEFT JOIN items s ON s.id = i.parent_id AND i.type = 'episode'
                    WHERE p.started_at > ?{clause} GROUP BY top ORDER BY n DESC LIMIT 40""", (db.now() - 30 * 86400, *params))
    ids = [r["top"] for r in rows]
    items = {r["id"]: r for r in db.q(f"SELECT {ITEM_COLS} FROM items WHERE id IN ({','.join('?' * len(ids)) or 'NULL'})", ids)} if ids else {}
    out = []
    for r in rows:
        it = items.get(r["top"])
        if it:
            it["plays"], it["viewers"] = r["n"], r["users"]
            out.append(it)
    newest = db.q(f"SELECT {ITEM_COLS} FROM items i WHERE type IN ('movie','show') AND missing = 0{clause} ORDER BY added_at DESC LIMIT 20", params)
    rated = db.q(f"SELECT {ITEM_COLS} FROM items i WHERE type IN ('movie','show') AND missing = 0 AND rating > 0{clause} ORDER BY rating DESC LIMIT 20", params)
    return {"popular": _decorate(out, user["id"]), "newest": _decorate(newest, user["id"]), "top_rated": _decorate(rated, user["id"])}


# ---------------------------------------------------------------- notifications (Ankündigungen) and reports

@router.get("/notifications")
def api_notifications(user: dict = Depends(auth.current_user)):
    seen = _prefs(user)["notif_seen"]
    clause, params = _lib_clause(user, "i")
    notes = []
    for r in db.q(f"""SELECT l.id, l.name, COUNT(*) AS n, MAX(i.added_at) AS at FROM items i JOIN libraries l ON l.id = i.library_id
                      WHERE i.type IN ('movie','show','album','video','episode') AND i.missing = 0 AND i.added_at > ?{clause}
                      GROUP BY l.id ORDER BY at DESC""", (max(seen, db.now() - 14 * 86400), *params)):
        notes.append({"at": r["at"], "icon": "🆕", "text": f"{r['n']} neue Einträge in „{r['name']}“", "link": f"/library/{r['id']}?sort=added"})
    if user["is_admin"]:
        for s in db.q("SELECT name, last_error FROM shares WHERE last_error IS NOT NULL"):
            notes.append({"at": db.now(), "icon": "⚠", "text": f"Freigabe „{s['name']}“: {s['last_error'][:120]}", "link": "/settings#netzwerk"})
        n = db.q1("SELECT COUNT(*) AS c FROM reports WHERE status = 'open'")["c"]
        if n:
            notes.append({"at": db.now(), "icon": "🚩", "text": f"{n} offene Problemmeldung{'en' if n != 1 else ''}", "link": "/settings#probleme"})
    if not user.get("totp_enabled") and not user.get("is_managed") and not user.get("is_guest"):
        notes.append({"at": 0, "icon": "🔐", "text": "Tipp: Schütze dein Konto mit Zwei-Faktor-Authentifizierung", "link": "/settings#konto", "tip": True})
    notes.sort(key=lambda x: -x["at"])
    unseen = sum(1 for x in notes if x["at"] > seen and not x.get("tip"))
    return {"unseen": unseen, "items": notes}


@router.post("/notifications/seen")
def api_notifications_seen(user: dict = Depends(auth.current_user)):
    p = _prefs(user)
    p["notif_seen"] = db.now()
    db.ex("UPDATE users SET prefs = ? WHERE id = ?", (json.dumps(p), user["id"]))
    return {"ok": True}


REPORT_KINDS = {"video": "Bild fehlerhaft", "audio": "Ton fehlerhaft / asynchron", "subtitles": "Untertitel fehlerhaft",
                "metadata": "Falsche Infos / falscher Film", "playback": "Wiedergabe bricht ab", "other": "Sonstiges"}


class ReportBody(BaseModel):
    kind: str
    message: str | None = None


@router.post("/items/{item_id}/report")
def api_report(item_id: int, body: ReportBody, user: dict = Depends(auth.current_user)):
    if body.kind not in REPORT_KINDS:
        raise HTTPException(400, "Unbekannte Art")
    if not db.q1("SELECT 1 FROM items WHERE id = ?", (item_id,)):
        raise HTTPException(404)
    rid = db.ex("INSERT INTO reports(user_id, item_id, kind, message, created_at) VALUES(?,?,?,?,?)",
                (user["id"], item_id, body.kind, (body.message or "").strip()[:1000] or None, db.now()))
    webhooks.dispatch("report.new", {"user": user["username"], "kind": REPORT_KINDS[body.kind], **webhooks.item_payload(item_id)})
    return {"id": rid}


@router.get("/reports")
def api_reports(user: dict = Depends(auth.current_user)):
    where = "" if user["is_admin"] else " WHERE r.user_id = ?"
    rows = db.q(f"""SELECT r.*, u.username, i.title, i.type AS item_type FROM reports r LEFT JOIN users u ON u.id = r.user_id
                    LEFT JOIN items i ON i.id = r.item_id{where} ORDER BY r.status = 'done', r.created_at DESC LIMIT 300""",
                () if user["is_admin"] else (user["id"],))
    for r in rows:
        r["kind_label"] = REPORT_KINDS.get(r["kind"], r["kind"])
    return {"kinds": REPORT_KINDS, "reports": rows}


class ReportUpdate(BaseModel):
    status: str


@router.put("/reports/{report_id}")
def api_report_update(report_id: int, body: ReportUpdate, user: dict = Depends(auth.admin_user)):
    if body.status not in ("open", "done"):
        raise HTTPException(400)
    db.ex("UPDATE reports SET status = ? WHERE id = ?", (body.status, report_id))
    return {"ok": True}


@router.delete("/reports/{report_id}")
def api_report_delete(report_id: int, user: dict = Depends(auth.admin_user)):
    db.ex("DELETE FROM reports WHERE id = ?", (report_id,))
    return {"ok": True}


# ---------------------------------------------------------------- streaming services (TMDB watch providers)

FALLBACK_PROVIDERS = ["Amazon Prime Video", "Netflix", "Disney+", "Apple TV+", "Sky / WOW", "Paramount+", "RTL+", "Joyn",
                      "ZDF", "ARD Mediathek", "ORF ON", "Magenta TV", "MUBI", "Crunchyroll", "Pluto TV", "Rakuten TV",
                      "YouTube Premium", "Netzkino", "Videobuster", "Alleskino", "Filmfriend", "Arte"]


def _region(user: dict) -> str:
    r = _prefs(user)["region"]
    if r:
        return r
    lang = metadata.language()
    return lang.split("-")[1].upper() if "-" in lang else "AT"


@router.get("/streaming/providers")
def api_providers(user: dict = Depends(auth.current_user)):
    region = _region(user)
    key = metadata.api_key()
    cache = config.METADATA_DIR / f"providers-{region}.json"
    providers, source = None, "tmdb"
    if cache.exists() and time.time() - cache.stat().st_mtime < 86400:
        providers = json.loads(cache.read_text()) or None
    elif key:
        try:
            got = {}
            for kind in ("movie", "tv"):
                r = httpx.get(f"https://api.themoviedb.org/3/watch/providers/{kind}", timeout=15,
                              params=metadata.tmdb_params(watch_region=region, language=metadata.tmdb_language()), headers=metadata.tmdb_headers())
                for p in r.json().get("results", []):
                    prio = (p.get("display_priorities") or {}).get(region, p.get("display_priority", 999))
                    got.setdefault(p["provider_id"], {"id": p["provider_id"], "name": p["provider_name"], "priority": prio,
                                                      "logo": f"https://image.tmdb.org/t/p/w92{p['logo_path']}" if p.get("logo_path") else None})
            providers = sorted(got.values(), key=lambda x: (x["priority"], x["name"])) or None
            if providers:  # never cache a failed/empty answer (e.g. wrong key)
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(providers))
        except (httpx.HTTPError, ValueError):
            providers = None
    if providers is None:
        source = "builtin"
        providers = [{"id": -(i + 1), "name": n, "priority": i, "logo": None} for i, n in enumerate(FALLBACK_PROVIDERS)]
    return {"region": region, "source": source, "providers": providers, "selected": _prefs(user)["streaming_services"]}


@router.get("/items/{item_id}/watch-providers")
def api_item_providers(item_id: int, user: dict = Depends(auth.current_user)):
    """Where else this title streams (TMDB data, by JustWatch). Needs a TMDB key and an identified title."""
    it = db.q1("SELECT id, type, tmdb_id, parent_id FROM items WHERE id = ?", (item_id,))
    if not it:
        raise HTTPException(404)
    if it["type"] in ("season", "episode"):
        sid = it["parent_id"] if it["type"] == "season" else (db.q1("SELECT parent_id FROM items WHERE id = ?", (it["parent_id"],)) or {}).get("parent_id")
        it = db.q1("SELECT id, type, tmdb_id FROM items WHERE id = ?", (sid,)) or it
    key = metadata.api_key()
    if not key or not it.get("tmdb_id") or it["type"] not in ("movie", "show"):
        return {"available": False, "reason": "Dafür braucht es einen TMDB-Key und einen erkannten Titel", "offers": []}
    region = _region(user)
    try:
        r = httpx.get(f"https://api.themoviedb.org/3/{'movie' if it['type'] == 'movie' else 'tv'}/{it['tmdb_id']}/watch/providers",
                      params=metadata.tmdb_params(), headers=metadata.tmdb_headers(), timeout=15)
        res = r.json().get("results", {}).get(region, {})
    except (httpx.HTTPError, ValueError):
        return {"available": False, "reason": "TMDB nicht erreichbar", "offers": []}
    mine = set(_prefs(user)["streaming_services"])
    offers = []
    for kind, label in (("flatrate", "Abo"), ("free", "Gratis"), ("ads", "Mit Werbung"), ("rent", "Leihen"), ("buy", "Kaufen")):
        for p in res.get(kind, []):
            offers.append({"id": p["provider_id"], "name": p["provider_name"], "kind": label, "mine": p["provider_id"] in mine,
                           "logo": f"https://image.tmdb.org/t/p/w92{p['logo_path']}" if p.get("logo_path") else None})
    offers.sort(key=lambda o: (not o["mine"], ["Abo", "Gratis", "Mit Werbung", "Leihen", "Kaufen"].index(o["kind"])))
    return {"available": True, "region": region, "link": res.get("link"), "offers": offers}


# ---------------------------------------------------------------- Laterna Home: managed users, guest, PIN, switch user

class HomeUserBody(BaseModel):
    name: str
    pin: str | None = None
    allowed_libraries: list[int] | None = None
    max_age: int | None = None
    block_unrated: bool = False


class PinBody(BaseModel):
    pin: str | None = None  # empty = remove


def _check_pin(pin: str | None) -> str | None:
    pin = (pin or "").strip()
    if not pin:
        return None
    if not pin.isdigit() or len(pin) != 4:
        raise HTTPException(400, "Die PIN besteht aus 4 Ziffern")
    return auth.hash_password(pin)


@router.get("/home/users")
def api_home_users(user: dict = Depends(auth.current_user)):
    """Members of the caller's household: Laterna Home, or the own household of an account outside it."""
    if auth.household(user) == "main" and not user.get("home") and not user["is_admin"]:
        raise HTTPException(403, "Nur für Mitglieder von Laterna Home")
    out = []
    for u in auth.household_members(user):
        d = _public(u)
        d["manages_household"] = auth.is_household_admin(u)  # the TV asks this person's PIN before managing profiles
        if _can_manage(user, u):  # the profile editor needs the current settings
            d["allowed_libraries"] = json.loads(u["allowed_libraries"]) if u["allowed_libraries"] else None
            d["can_manage"] = True
        out.append(d)
    return out


class HomeOrderBody(BaseModel):
    ids: list[int]


@router.put("/home/order")
def api_home_order(body: HomeOrderBody, user: dict = Depends(auth.current_user)):
    """Order of the household members (settings, "Wer schaut?", TV): the admin for Laterna Home, the owner for an own household."""
    if not (user["is_admin"] if auth.household(user) == "main" else auth.is_household_admin(user)):
        raise HTTPException(403, "Nur wer den Haushalt verwaltet, kann die Reihenfolge ändern")
    known = [u["id"] for u in auth.household_members(user)]
    ids = [i for i in body.ids if i in known]
    ids += [i for i in known if i not in ids]
    for n, i in enumerate(ids):
        db.ex("UPDATE users SET home_position = ? WHERE id = ?", (n, i))
    return {"ok": True}


def _can_manage(user: dict, target: dict) -> bool:
    """Admins manage the profiles of Laterna Home, every other account the profiles of its own household."""
    if not target.get("is_managed") or target.get("is_guest"):
        return False
    if user["is_admin"] and target.get("home"):
        return True
    return auth.is_household_admin(user) and auth.household(user) != "main" and target.get("home_owner") == auth.household_owner_id(user)


def _name_in_household(user: dict, name: str, except_id: int | None = None) -> bool:
    """Profile names only have to be unique within one household; other households never see them."""
    for u in auth.household_members(user):
        if u["id"] != except_id and (u["full_name"] or u["username"]).strip().lower() == name.lower():
            return True
    return False


def _internal_username(name: str, owner: dict) -> str:
    # users.username is unique server-wide; profiles never log in by name, so a hidden suffix is fine
    base, n = name, 2
    while db.q1("SELECT 1 FROM users WHERE username = ?", (base,)):
        base = f"{name} · {owner['username']}" + (f" {n}" if n > 2 else "")
        n += 1
    return base


def _profile_limits(user: dict, libraries: list[int] | None, max_age: int | None, block_unrated: bool) -> tuple:
    """A profile of an outside account never gets more than the account itself (libraries, age rating)."""
    if user["is_admin"]:
        return libraries, max_age, block_unrated
    own = json.loads(user["allowed_libraries"]) if user.get("allowed_libraries") else None
    if own is not None:
        libraries = [l for l in (libraries if libraries is not None else own) if l in own]
    if user.get("max_age") is not None and (max_age is None or max_age > user["max_age"]):
        max_age = user["max_age"]
    return libraries, max_age, block_unrated or bool(user.get("block_unrated"))


@router.post("/home/managed")
def api_home_add_managed(body: HomeUserBody, user: dict = Depends(auth.current_user)):
    if not user["is_admin"] and not auth.is_household_admin(user):
        raise HTTPException(403, "Profile anlegen kann nur ein Admin des Haushalts")
    name = body.name.strip()
    if not name or len(name) > 40:
        raise HTTPException(400, "Bitte einen Namen eingeben")
    names.ensure(name)
    if _name_in_household(user, name):
        raise HTTPException(400, "In deinem Haushalt gibt es schon ein Profil mit diesem Namen")
    libraries, max_age, block = _profile_limits(user, body.allowed_libraries, body.max_age, body.block_unrated)
    import secrets as _s
    in_main = 1 if auth.household(user) == "main" else 0
    uid = db.ex("""INSERT INTO users(username, password_hash, is_admin, api_key, is_managed, home, home_owner, pin_hash, allowed_libraries, prefs, created_at)
                   VALUES(?, '!managed', 0, ?, 1, ?, ?, ?, ?, ?, ?)""",
                (_internal_username(name, user), _s.token_hex(20), in_main, None if in_main else auth.household_owner_id(user), _check_pin(body.pin),
                 json.dumps(libraries) if libraries is not None else None, json.dumps({"web_setup_done": True}), db.now()))
    db.ex("UPDATE users SET max_age = ?, block_unrated = ?, full_name = ? WHERE id = ?", (max_age, int(block), name, uid))
    events.record("user", f"Profil „{name}“ angelegt" + ("" if in_main else f" (Haushalt von {user['username']})"))
    return {"id": uid}


class ManagedEditBody(BaseModel):
    name: str | None = None                # new name (typo fixed), None = unchanged
    pin: str | None = None                 # None = unchanged, "" = remove
    allowed_libraries: list[int] | None = None
    all_libraries: bool = False            # True = every library (allowed_libraries is ignored)
    max_age: int | None = -1               # -1 = unchanged, None = no limit
    block_unrated: bool | None = None


@router.put("/home/managed/{user_id}")
def api_home_edit_managed(user_id: int, body: ManagedEditBody, user: dict = Depends(auth.current_user)):
    target = db.q1("SELECT * FROM users WHERE id = ?", (user_id,))
    if not target or not _can_manage(user, target):
        raise HTTPException(404, "Profil nicht gefunden")
    if body.name is not None:
        name = body.name.strip()
        if not name or len(name) > 40:
            raise HTTPException(400, "Bitte einen Namen eingeben")
        names.ensure(name)
        if _name_in_household(user, name, except_id=user_id):
            raise HTTPException(400, "In deinem Haushalt gibt es schon ein Profil mit diesem Namen")
        db.ex("UPDATE users SET full_name = ? WHERE id = ?", (name, user_id))
    libs = None if body.all_libraries else body.allowed_libraries
    age = target["max_age"] if body.max_age == -1 else body.max_age
    block = target["block_unrated"] if body.block_unrated is None else body.block_unrated
    libs, age, block = _profile_limits(user, libs, age, bool(block))
    if body.all_libraries or body.allowed_libraries is not None:
        db.ex("UPDATE users SET allowed_libraries = ? WHERE id = ?", (json.dumps(libs) if libs is not None else None, user_id))
    db.ex("UPDATE users SET max_age = ?, block_unrated = ? WHERE id = ?", (age, int(block), user_id))
    if body.pin is not None:
        db.ex("UPDATE users SET pin_hash = ? WHERE id = ?", (_check_pin(body.pin), user_id))
    return {"ok": True}


@router.delete("/home/managed/{user_id}")
def api_home_delete_managed(user_id: int, user: dict = Depends(auth.current_user)):
    target = db.q1("SELECT * FROM users WHERE id = ?", (user_id,))
    if not target or not _can_manage(user, target):
        raise HTTPException(404, "Profil nicht gefunden")
    _drop_avatar(user_id, everything=True)
    db.ex("DELETE FROM users WHERE id = ?", (user_id,))
    events.record("user", f"Profil „{target['full_name'] or target['username']}“ gelöscht")
    return {"ok": True}


@router.post("/home/guest")
def api_home_guest(enable: bool = True, user: dict = Depends(auth.admin_user)):
    g = db.q1("SELECT id FROM users WHERE is_guest = 1")
    if enable and not g:
        import secrets as _s
        db.ex("""INSERT INTO users(username, password_hash, is_admin, api_key, is_managed, is_guest, home, prefs, created_at)
                 VALUES('Gast', '!managed', 0, ?, 1, 1, 1, ?, ?)""", (_s.token_hex(20), json.dumps({"web_setup_done": True, "history_prompt_done": True}), db.now()))
    elif not enable and g:
        db.ex("DELETE FROM users WHERE id = ?", (g["id"],))
    return {"ok": True, "guest": enable}


@router.put("/me/pin")
def api_set_pin(body: PinBody, user: dict = Depends(auth.current_user)):
    db.ex("UPDATE users SET pin_hash = ? WHERE id = ?", (_check_pin(body.pin), user["id"]))
    return {"ok": True}


class SwitchBody(BaseModel):
    user_id: int
    pin: str | None = None
    keep_current: bool = False   # TV: open a second session (e.g. to manage profiles as the owner) without ending the active one


@router.post("/home/switch")
def api_home_switch(body: SwitchBody, request: Request, response: Response, user: dict = Depends(auth.current_user)):
    """Switch to another member of the own household (PIN if the target has one)."""
    target = db.q1("SELECT * FROM users WHERE id = ?", (body.user_id,))
    if auth.household(user) == "main" and not user.get("home") and not user["is_admin"]:
        raise HTTPException(403, "Nur für Mitglieder von Laterna Home")
    if not target or auth.household(target) != auth.household(user) or (auth.household(user) == "main" and not target["home"]):
        target = None
    if not target:
        raise HTTPException(404, "Benutzer nicht gefunden")
    if target["pin_hash"] and target["id"] != user["id"] and not auth.verify_password((body.pin or "").strip(), target["pin_hash"]):
        raise HTTPException(400, "PIN falsch")
    if target["totp_enabled"] and target["id"] != user["id"] and not user["is_admin"]:
        raise HTTPException(400, "Dieser Benutzer nutzt Zwei-Faktor-Anmeldung, bitte normal anmelden")
    old = request.headers.get("x-laterna-token") or request.cookies.get(auth.COOKIE_NAME)
    old_row = db.q1("SELECT user_agent, label FROM sessions WHERE token = ?", (old,)) if old else None
    if old and not body.keep_current:
        auth.delete_session(old)
    token = auth.create_session(target["id"], request)
    if old_row and (old_row["user_agent"] or "").startswith("Laterna TV-App"):  # the TV stays "Laterna TV-App (model)"
        db.ex("UPDATE sessions SET user_agent = ? WHERE token = ?", (old_row["user_agent"] + (" · Profile verwalten" if body.keep_current else ""), token))
    if old_row and old_row["label"]:  # and keeps the name it was given
        db.ex("UPDATE sessions SET label = ? WHERE token = ?", (old_row["label"], token))
    response.set_cookie(auth.COOKIE_NAME, token, max_age=serverconf.session_seconds(), httponly=True, samesite="lax", secure=serverconf.secure_cookie(request))
    via_header = bool(request.headers.get("x-laterna-token"))
    return {"ok": True, "token": token if via_header else None, "user": _public(target)}


class AccessBody(BaseModel):
    allowed_libraries: list[int] | None = None  # None = all
    home: bool | None = None
    pin: str | None = None
    max_age: int | None = -1       # -1 = unchanged, None = no limit, 0..18 = FSK limit
    block_unrated: bool | None = None
    upload_library_id: int | None = -1  # -1 = unchanged, None = no upload, id = library this user may upload into
    history_visibility: str | None = None  # private | users: the admin may set the sharing of the play history for this user
    discover: bool | None = None  # may search and request via Seerr/Radarr/Sonarr/Lidarr


@router.put("/users/{user_id}/access")
def api_user_access(user_id: int, body: AccessBody, user: dict = Depends(auth.household_admin)):
    target = db.q1("SELECT * FROM users WHERE id = ?", (user_id,))
    if not target:
        raise HTTPException(404)
    if not user["is_admin"]:
        # household admin: only the members of the own household, not themselves; libraries only from their own;
        # upload rights and Laterna Home stay with the server admins
        if target["id"] == user["id"] or not auth.in_scope(user, target["id"]):
            raise HTTPException(403, "Du kannst nur die Mitglieder deines Haushalts bearbeiten")
        own = json.loads(user["allowed_libraries"]) if user["allowed_libraries"] else None
        if own is not None:
            if body.allowed_libraries is None:
                body.allowed_libraries = list(own)
            elif any(x not in own for x in body.allowed_libraries):
                raise HTTPException(403, "Du kannst nur Mediatheken freigeben, die du selbst siehst")
        body.home, body.upload_library_id = None, -1
    db.ex("UPDATE users SET allowed_libraries = ? WHERE id = ?",
          (json.dumps(body.allowed_libraries) if body.allowed_libraries is not None else None, user_id))
    if body.home is not None and not target["is_managed"]:
        db.ex("UPDATE users SET home = ? WHERE id = ?", (int(body.home), user_id))
    if body.max_age != -1:
        if target["is_admin"] and body.max_age is not None:
            raise HTTPException(400, "Für Administratoren gibt es keine Altersgrenze")
        db.ex("UPDATE users SET max_age = ? WHERE id = ?", (body.max_age, user_id))
    if body.block_unrated is not None:
        db.ex("UPDATE users SET block_unrated = ? WHERE id = ?", (int(body.block_unrated), user_id))
    if body.discover is not None:
        if not body.discover and auth.is_owner(target):
            raise HTTPException(400, "Einem Hauptadmin lässt sich das Suchen und Anfordern nicht abschalten")
        db.ex("UPDATE users SET no_discover = ? WHERE id = ?", (0 if body.discover else 1, user_id))
    if body.pin is not None and target["is_managed"]:
        db.ex("UPDATE users SET pin_hash = ? WHERE id = ?", (_check_pin(body.pin), user_id))
    if body.upload_library_id != -1:
        lib_ok = body.upload_library_id and db.q1("SELECT 1 FROM libraries WHERE id = ?", (body.upload_library_id,))
        db.ex("UPDATE users SET upload_library_id = ?, can_upload = ? WHERE id = ?",
              (body.upload_library_id if lib_ok else None, 1 if lib_ok else 0, user_id))
    if body.history_visibility is not None:
        if body.history_visibility not in ("private", "users"):
            raise HTTPException(400, "history_visibility muss private oder users sein")
        prefs = json.loads(target["prefs"] or "{}")
        if prefs.get("history_visibility", "private") != body.history_visibility:
            prefs["history_visibility"], prefs["history_prompt_done"] = body.history_visibility, True
            db.ex("UPDATE users SET prefs = ? WHERE id = ?", (json.dumps(prefs), user_id))
            events.record("user", f"{user['username']} hat das Teilen des Abspielverlaufs von {target['full_name'] or target['username']} auf „{'sichtbar' if body.history_visibility == 'users' else 'privat'}“ gestellt")
    return {"ok": True}


@router.get("/users/access")
def api_users_access(user: dict = Depends(auth.household_admin)):
    ids = auth.scope_ids(user)
    rows = [u for u in db.q("SELECT * FROM users ORDER BY is_admin DESC, is_managed, username") if ids is None or u["id"] in ids]
    names = {u["id"]: u["full_name"] or u["username"] for u in rows}
    # which household each account belongs to, so the admin sees whose profiles these are
    return [{**_public(u), "allowed_libraries": json.loads(u["allowed_libraries"]) if u["allowed_libraries"] else None,
             "household": auth.household(u), "household_owner_name": None if auth.household(u) == "main" else names.get(int(auth.household(u)[1:])),
             "household_name": auth.household_name(auth.household(u), None if auth.household(u) == "main" else names.get(int(auth.household(u)[1:]), "?")),
             "owner": auth.household_owner(u), "hh_admin": not u["is_admin"] and auth.is_household_admin(u), "history_visibility": (json.loads(u["prefs"] or "{}").get("history_visibility") or "private")} for u in rows]


# ---------------------------------------------------------------- webhooks

class WebhookBody(BaseModel):
    url: str
    events: list[str] | None = None


@router.get("/webhooks")
def api_webhooks(user: dict = Depends(auth.admin_user)):
    rows = db.q("SELECT * FROM webhooks ORDER BY id")
    for r in rows:
        r["events"] = json.loads(r["events"] or "[]")
    return {"events": webhooks.EVENTS, "webhooks": rows, "enabled": serverconf.get("webhooks_enabled")}


@router.post("/webhooks")
def api_webhook_add(body: WebhookBody, user: dict = Depends(auth.admin_user)):
    if not body.url.startswith(("http://", "https://")):
        raise HTTPException(400, "URL muss mit http:// oder https:// beginnen")
    ev = [e for e in (body.events or []) if e in webhooks.EVENTS]
    return {"id": db.ex("INSERT INTO webhooks(url, events, created_at) VALUES(?,?,?)", (body.url.strip(), json.dumps(ev), db.now()))}


@router.delete("/webhooks/{hook_id}")
def api_webhook_delete(hook_id: int, user: dict = Depends(auth.admin_user)):
    db.ex("DELETE FROM webhooks WHERE id = ?", (hook_id,))
    return {"ok": True}


@router.post("/webhooks/{hook_id}/test")
def api_webhook_test(hook_id: int, user: dict = Depends(auth.admin_user)):
    return {"status": webhooks.dispatch("test", {"user": user["username"], "message": "Testnachricht von Laterna"}, sync_hook_id=hook_id)}


# ---------------------------------------------------------------- dashboard, events, console, conversions

# ---------------------------------------------------------------- screensaver (per household, user wish 2026-11-21)
SCREENSAVER_DEFAULT = 5
SCREENSAVER_STEPS = (5, 10, 15, 20, 30)


# ---------------------------------------------------------------- start screen (per household, user wish 2026-12-29)
SPLASH_STYLES = {"lantern": "Aufgehende Laterne", "gnome": "Heinzelmännchen klopft an",
                 "peek": "Heinzelmännchen schaut herein", "random": "Zufällig", "off": "Aus"}


def startscreen(user: dict | None) -> dict:
    """The household's start screen: which one ("off" = none) and whether its sound plays."""
    row = db.q1("SELECT splash_style, splash_sound FROM households WHERE key = ?", (auth.household(user),)) if user else None
    return {"style": row["splash_style"] if row and row["splash_style"] in SPLASH_STYLES else "lantern",
            "sound": not (row and row["splash_sound"] == 0)}


class StartscreenBody(BaseModel):
    style: str | None = None
    sound: bool | None = None


@router.get("/startscreen")
def api_startscreen(user: dict = Depends(auth.current_user)):
    key = auth.household(user)
    return {**startscreen(user), "styles": SPLASH_STYLES, "can_edit": auth.is_household_admin(user), "household": auth.household_name(key)}


@router.put("/startscreen")
def api_startscreen_set(body: StartscreenBody, user: dict = Depends(auth.household_admin)):
    cur = startscreen(user)
    if body.style is not None:
        if body.style not in SPLASH_STYLES:
            raise HTTPException(400, "Unbekannter Startbildschirm")
        cur["style"] = body.style
    if body.sound is not None:
        cur["sound"] = bool(body.sound)
    key = auth.household(user)
    db.ex("""INSERT INTO households(key, name, splash_style, splash_sound) VALUES(?, '', ?, ?)
             ON CONFLICT(key) DO UPDATE SET splash_style = excluded.splash_style, splash_sound = excluded.splash_sound""",
          (key, cur["style"], int(cur["sound"])))
    events.record("user", f"{user['username']} hat den Startbildschirm für {auth.household_name(key)} geändert: "
                  f"{SPLASH_STYLES[cur['style']]}" + ("" if cur["style"] == "off" else (", mit Ton" if cur["sound"] else ", ohne Ton")))
    return {"ok": True, **cur}


# what it shows (user wish 2026-12-29): lanterns, starry sky, aurora, pictures of the library, or a random one each time
SCREENSAVER_STYLES = {"lanterns": "Schwebende Laternen", "stars": "Sternenhimmel", "aurora": "Polarlicht",
                      "walk": "Heinzelmännchen im Wald", "walkold": "Laternenspaziergang",
                      "day": "Tag & Nacht", "campfire": "Lagerfeuer", "fireplace": "Kaminfeuer", "posters": "Bilder der Mediathek",
                      "random": "Zufällig"}


SCREENSAVER_AGES = (0, 6, 12, 16, 18)  # "Bilder der Mediathek": shown up to this age rating (household admin decides)
SCREENSAVER_AGE_DEFAULT = 16


class ScreensaverBody(BaseModel):
    minutes: int | None = None  # 0 = off
    style: str | None = None
    max_age: int | None = None


def _screensaver(user: dict) -> tuple[int, str]:
    row = db.q1("SELECT screensaver, screensaver_style FROM households WHERE key = ?", (auth.household(user),))
    minutes = row["screensaver"] if row and row["screensaver"] is not None else SCREENSAVER_DEFAULT
    style = row["screensaver_style"] if row and row["screensaver_style"] in SCREENSAVER_STYLES else "lanterns"
    return minutes, style


def _screensaver_age(user: dict) -> int:
    row = db.q1("SELECT screensaver_max_age FROM households WHERE key = ?", (auth.household(user),))
    v = row["screensaver_max_age"] if row else None
    return v if v in SCREENSAVER_AGES else SCREENSAVER_AGE_DEFAULT


@router.get("/screensaver")
def api_screensaver(user: dict = Depends(auth.current_user)):
    """Minutes without input until the screensaver starts on every device of the user's household (0 = off), and what it shows."""
    key = auth.household(user)
    minutes, style = _screensaver(user)
    return {"minutes": minutes, "style": style, "styles": SCREENSAVER_STYLES, "default": SCREENSAVER_DEFAULT,
            "max_age": _screensaver_age(user), "ages": SCREENSAVER_AGES,
            "can_edit": auth.is_household_admin(user), "household": auth.household_name(key)}


@router.put("/screensaver")
def api_screensaver_set(body: ScreensaverBody, user: dict = Depends(auth.household_admin)):
    key = auth.household(user)
    minutes, style = _screensaver(user)
    if body.minutes is not None:
        # only Aus / 5 / 10 / 15 / 20 / 30 minutes (user wish 2026-11-21); anything else snaps to the nearest step
        minutes = 0 if int(body.minutes) <= 0 else min(SCREENSAVER_STEPS, key=lambda m: abs(m - int(body.minutes)))
    if body.style is not None:
        if body.style not in SCREENSAVER_STYLES:
            raise HTTPException(400, "Unbekannter Bildschirmschoner")
        style = body.style
    max_age = _screensaver_age(user)
    if body.max_age is not None:
        if body.max_age not in SCREENSAVER_AGES:
            raise HTTPException(400, "Ungültige Altersfreigabe")
        max_age = body.max_age
    db.ex("""INSERT INTO households(key, name, screensaver, screensaver_style, screensaver_max_age) VALUES(?, '', ?, ?, ?)
             ON CONFLICT(key) DO UPDATE SET screensaver = excluded.screensaver, screensaver_style = excluded.screensaver_style,
             screensaver_max_age = excluded.screensaver_max_age""", (key, minutes, style, max_age))
    events.record("user", f"{user['username']} hat den Bildschirmschoner für {auth.household_name(key)} auf "
                  + (f"{minutes} Minuten" if minutes else "aus") + f" gestellt ({SCREENSAVER_STYLES[style]})")
    return {"ok": True, "minutes": minutes, "style": style, "max_age": max_age}


@router.get("/screensaver/art")
def api_screensaver_art(n: int = 30, user: dict = Depends(auth.current_user)):
    """Backgrounds of random films and series the profile may see (its libraries, its age rating) for the
    "Bilder der Mediathek" screensaver - and only up to the age rating the household admin set for it (it runs in the
    living room, on the TV everyone looks at; Whisparr titles count as 18)."""
    from .routes import age_limit, age_sql, allowed_library_ids
    top = _screensaver_age(user)
    where, args = ("i.type IN ('movie','show') AND i.missing = 0 AND i.has_backdrop > 0 AND l.type IN ('movie','tv')"
                   " AND (i.age_rating IS NULL OR i.age_rating <= ?)"), [top]
    if top < 18:
        where += " AND COALESCE(i.extra, '') NOT LIKE '%\"source\": \"whisparr\"%'"
    libs = allowed_library_ids(user)
    if libs is not None:
        if not libs:
            return {"items": []}
        where += f" AND i.library_id IN ({','.join('?' * len(libs))})"
        args += libs
    extra, eargs = age_sql(*age_limit(user), alias="i")
    rows = db.q(f"""SELECT i.id, i.title, i.year, i.type, i.has_backdrop FROM items i JOIN libraries l ON l.id = i.library_id
                    WHERE {where}{extra} ORDER BY RANDOM() LIMIT ?""", (*args, *eargs, max(1, min(80, n))))
    return {"items": [{"title": r["title"], "sub": " · ".join(x for x in (str(r["year"] or ""), "Film" if r["type"] == "movie" else "Serie") if x),
                       "url": f"/api/items/{r['id']}/image/backdrop?v={r['has_backdrop']}"} for r in rows]}


@router.get("/dashboard")
def api_dashboard(days: int = 14, user: dict = Depends(auth.household_admin)):
    # household admins (user wish 2026-11-21) see only their own household: its members' plays and streams
    ids = auth.scope_ids(user)
    uf, ua = ("", ()) if ids is None else (f" AND p.user_id IN ({','.join('?' * len(ids))})", tuple(ids))
    # days = 0: the whole time since the first play (tab "Gesamt"); then months instead of days once it spans > 3 months
    all_time = days <= 0
    first = (db.q1("SELECT MIN(p.started_at) AS m FROM plays p WHERE 1=1" + uf, ua) or {}).get("m")
    if all_time:
        start = 0
        days = max(1, int((db.now() - (first or db.now())) // 86400) + 1)
    else:
        days = max(7, min(365, days))
        start = db.now() - days * 86400
    bucket = "month" if all_time and days > 92 else "day"
    fmt = "%Y-%m" if bucket == "month" else "%Y-%m-%d"
    per_day = db.q(f"""SELECT strftime('{fmt}', p.started_at, 'unixepoch', 'localtime') AS day, i.type, COUNT(*) AS n
                      FROM plays p JOIN items i ON i.id = p.item_id WHERE p.started_at > ?{uf} GROUP BY day, i.type ORDER BY day""", (start, *ua))
    top_items = db.q(f"""SELECT COALESCE(s.parent_id, i.id) AS id, COUNT(*) AS n FROM plays p JOIN items i ON i.id = p.item_id
                        LEFT JOIN items s ON s.id = i.parent_id AND i.type = 'episode' WHERE p.started_at > ?{uf} GROUP BY 1 ORDER BY n DESC LIMIT 8""", (start, *ua))
    for t in top_items:
        t["title"] = (db.q1("SELECT title FROM items WHERE id = ?", (t["id"],)) or {}).get("title", "?")
    # who watched what: per viewer the titles, and the plays themselves (newest first)
    # every user, also those without plays in the period (user wish 2026-11-20: "alle Benutzer sehen")
    uu = "" if ids is None else f" WHERE u.id IN ({','.join('?' * len(ids))})"
    top_users = db.q(f"""SELECT u.id, COALESCE(u.full_name, u.username) AS username, COUNT(p.id) AS n FROM users u
                        LEFT JOIN plays p ON p.user_id = u.id AND p.started_at > ?{uu}
                        GROUP BY u.id ORDER BY n DESC, username COLLATE NOCASE""", (start, *ua))
    for u in top_users:
        u["titles"] = db.q("""SELECT COALESCE(sh.title, i.title) AS title, COUNT(*) AS n, MAX(p.started_at) AS last FROM plays p JOIN items i ON i.id = p.item_id
                              LEFT JOIN items se ON se.id = i.parent_id AND i.type = 'episode' LEFT JOIN items sh ON sh.id = se.parent_id
                              WHERE p.user_id = ? AND p.started_at > ? GROUP BY COALESCE(sh.id, i.id) ORDER BY n DESC, last DESC LIMIT 15""", (u["id"], start))
    recent = db.q(f"""SELECT p.started_at AS t, p.method, i.id AS item_id, i.type, i.title, i.season_number AS s, i.episode_number AS e, sh.title AS show,
                            COALESCE(u.full_name, u.username) AS user FROM plays p JOIN items i ON i.id = p.item_id JOIN users u ON u.id = p.user_id
                     LEFT JOIN items se ON se.id = i.parent_id AND i.type = 'episode' LEFT JOIN items sh ON sh.id = se.parent_id
                     WHERE p.started_at > ?{uf} ORDER BY p.started_at DESC LIMIT ?""", (start, *ua, 2000 if all_time else 300))
    methods = db.q(f"SELECT p.method, COUNT(*) AS n FROM plays p WHERE p.started_at > ?{uf} GROUP BY p.method", (start, *ua))
    sessions = [s for s in streaming.active_sessions() if ids is None or s.get("user_id") in ids]
    for s in sessions:  # length and series/episode for the progress bar of "Wird abgespielt"
        r = db.q1("""SELECT i.type, i.duration, i.season_number AS s, i.episode_number AS e, sh.title AS show FROM items i
                     LEFT JOIN items se ON se.id = i.parent_id AND i.type = 'episode' LEFT JOIN items sh ON sh.id = se.parent_id
                     WHERE i.id = ?""", (s["item_id"],))
        if r:
            s.update(type=r["type"], duration=r["duration"], show=r["show"], season=r["s"], episode=r["e"])
    scan = __import__("app.scanner", fromlist=["x"]).scan_state if ids is None else {"running": False}
    return {"days": days, "all": all_time, "bucket": bucket, "first": first, "sessions": sessions, "scan": scan, "per_day": per_day, "top_items": top_items,
            "top_users": top_users, "methods": methods, "recent": recent, "scoped": ids is not None,
            "household_name": None if ids is None else auth.household_name(auth.household(user))}


@router.get("/events")
def api_events(page: int = 1, user: dict = Depends(auth.admin_user)):
    return events.page(page)


@router.get("/system/logs")
def api_logs(lines: int = 300, level: str = "", q: str = "", user: dict = Depends(auth.admin_user)):
    rows = list(logbuffer.LINES)
    if level:
        order = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        rows = [r for r in rows if order.index(r["level"]) >= order.index(level.upper())] if level.upper() in order else rows
    if q:
        rows = [r for r in rows if q.lower() in r["msg"].lower()]
    return rows[-max(10, min(2000, lines)):]


class ClientLogBody(BaseModel):
    level: str = "error"
    message: str


@router.post("/client-log")
def api_client_log(body: ClientLogBody, user: dict = Depends(auth.current_user)):
    import logging
    logging.getLogger("laterna.web").log(logging.ERROR if body.level == "error" else logging.INFO, "[%s] %s", user["username"], body.message[:800])
    return {"ok": True}


@router.get("/conversions")
def api_conversions(user: dict = Depends(auth.admin_user)):
    rows = db.q("""SELECT o.*, i.title, i.type, i.parent_id FROM optimized o JOIN items i ON i.id = o.item_id ORDER BY
                   CASE o.status WHEN 'running' THEN 0 WHEN 'queued' THEN 1 WHEN 'error' THEN 2 ELSE 3 END, o.created_at DESC""")
    return {"profiles": {k: v[0] for k, v in optimize.PROFILES.items()}, "items": rows}


class OptimizeBody(BaseModel):
    profile: str = "tv"


@router.post("/items/{item_id}/optimize")
def api_optimize(item_id: int, body: OptimizeBody, user: dict = Depends(auth.admin_user)):
    ids = [item_id]
    it = db.q1("SELECT type FROM items WHERE id = ?", (item_id,))
    if it and it["type"] in ("show", "season"):  # whole show / season
        ids = [r["id"] for r in db.q("""WITH RECURSIVE sub(id) AS (SELECT ? UNION ALL SELECT i.id FROM items i JOIN sub ON i.parent_id = sub.id)
                                        SELECT id FROM items WHERE id IN (SELECT id FROM sub) AND type = 'episode' AND missing = 0""", (item_id,))]
    try:
        return {"queued": [optimize.enqueue(i, body.profile) for i in ids]}
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.delete("/conversions/{opt_id}")
def api_conversion_delete(opt_id: int, user: dict = Depends(auth.admin_user)):
    optimize.remove(opt_id)
    return {"ok": True}


# ---------------------------------------------------------------- Abspiel-Check (kaputte Dateien, ISO)

@router.get("/playcheck")
def api_playcheck(user: dict = Depends(auth.admin_user)):
    from .. import playcheck
    return playcheck.report()


class PlaycheckStart(BaseModel):
    all: bool = False  # True = auch schon geprüfte Dateien noch einmal


@router.post("/playcheck/deep")
def api_playcheck_deep(body: PlaycheckStart, user: dict = Depends(auth.admin_user)):
    from .. import playcheck, shares
    used = [p["name"] for p in shares.problems() if p["libraries"]]
    if used:  # every file there would be "not found": wait until the share is back
        raise HTTPException(409, shares.blocked_message(used[0]))
    try:
        return playcheck.start_deep(only_new=not body.all)
    except ValueError as e:
        raise HTTPException(409, str(e))


@router.delete("/playcheck/deep")
def api_playcheck_stop(user: dict = Depends(auth.admin_user)):
    from .. import playcheck
    playcheck.stop_deep()
    return playcheck.status()


class PlaycheckAction(BaseModel):
    action: str  # recheck | ignore | unignore | redownload


@router.post("/playcheck/{item_id}")
def api_playcheck_action(item_id: int, body: PlaycheckAction, user: dict = Depends(auth.admin_user)):
    from .. import playcheck
    try:
        if body.action == "recheck":
            return playcheck.recheck_async(item_id)
        if body.action in ("ignore", "unignore"):
            playcheck.set_ignored(item_id, body.action == "ignore")
            return {"message": "Als in Ordnung gemerkt – wird erst wieder geprüft, wenn sich die Datei ändert" if body.action == "ignore" else "Wieder als Problem in der Liste"}
        if body.action == "redownload":
            return {"message": playcheck.redownload(item_id)}
    except LookupError as e:
        raise HTTPException(404, str(e))
    except RuntimeError as e:
        raise HTTPException(502, str(e))
    raise HTTPException(400, "Unbekannte Aktion")


# ---------------------------------------------------------------- server settings pages

@router.get("/server/settings")
def api_server_settings(request: Request, user: dict = Depends(auth.admin_user)):
    owner = db.q1("SELECT username, email FROM users WHERE is_admin = 1 ORDER BY id LIMIT 1")
    return {"values": serverconf.all_values(), "choices": serverconf.CHOICES, "version": __version__,
            "owner": owner, "transcode_dir": str(config.TRANSCODE_DIR), "hw": ffmpeg.HW.to_dict(),
            "env": {"hwaccel": ffmpeg.configured_hwaccel(), "config_dir": str(config.CONFIG_DIR)},
            "arr_hook": "/api/hooks/arr?token=" + scanner.hook_token()}


@router.post("/server/settings")
def api_server_settings_save(values: dict, user: dict = Depends(auth.admin_user)):
    try:
        out = serverconf.set_values(values)
    except ValueError as e:
        raise HTTPException(400, str(e))
    if "hwaccel" in values:
        ffmpeg.detect_hardware(force=True)
    if any(k.startswith("dlna_") for k in values):
        from .. import dlna
        dlna.reconfigure()
    return {"values": out}


@router.get("/files/move")
def api_files_move_status(user: dict = Depends(auth.admin_user)):
    """Admin: optimised versions / offline copies still in an old folder, and a running move."""
    from .. import optimize
    return optimize.move_status()


@router.post("/files/move")
def api_files_move(body: dict, user: dict = Depends(auth.admin_user)):
    """Admin: move the files of a group ("optimized", "offline" or both when empty) from old folders into the current one."""
    from .. import optimize
    group = body.get("group") or None
    if group not in (None, *optimize.GROUPS):
        raise HTTPException(400, "Unbekannte Auswahl")
    try:
        return optimize.move_start(group)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/dlna/status")
def api_dlna_status(user: dict = Depends(auth.admin_user)):
    from .. import dlna
    return {**dlna.status(), "libraries": dlna.library_ids()}


@router.get("/server/remote-status")
def api_remote_status(request: Request, user: dict = Depends(auth.admin_user)):
    """Fernzugriff: private address, public IP and whether the public address answers."""
    import socket
    from ..main import remote_access_enabled
    private = None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("192.0.2.1", 80))
        private = s.getsockname()[0]
        s.close()
    except OSError:
        pass
    public_ip = None
    try:
        public_ip = httpx.get("https://api.ipify.org", timeout=6).text.strip()
    except httpx.HTTPError:
        pass
    url = (db.get_setting("public_url") or "").rstrip("/")
    reachable, detail = None, ""
    if url:
        try:
            r = httpx.get(url + "/api/health", timeout=8, follow_redirects=True)
            reachable = r.status_code == 200
            detail = f"HTTP {r.status_code}"
        except httpx.HTTPError as e:
            reachable, detail = False, str(e)[:120]
    return {"enabled": remote_access_enabled(), "private": f"{private or '?'}:{config.PORT}", "public_ip": public_ip,
            "public_port": serverconf.get("public_port"), "public_url": url or None, "reachable": reachable, "detail": detail,
            "client": request.client.host if request.client else None}


class DeleteFileBody(BaseModel):
    confirm: bool = False


@router.post("/items/{item_id}/delete-file")
def api_delete_media(item_id: int, body: DeleteFileBody, user: dict = Depends(auth.admin_user)):
    """"Medien dürfen gelöscht werden": remove the file from disk (fails on read-only shares)."""
    if not serverconf.get("allow_media_deletion"):
        raise HTTPException(403, "Löschen von Medien ist in Einstellungen › Mediathek nicht erlaubt")
    it = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not it or not it["path"] or it["type"] == "folder" or not body.confirm:
        raise HTTPException(400, "Nur einzelne Dateien, mit Bestätigung")
    try:
        os.remove(it["path"])
    except OSError as e:
        raise HTTPException(400, f"Datei konnte nicht gelöscht werden: {e.strerror} (Freigabe nur lesend eingebunden?)")
    db.ex("DELETE FROM items WHERE id = ?", (item_id,))
    events.record("server", f"{user['username']} hat {os.path.basename(it['path'])} gelöscht")
    return {"ok": True}


# ---------------------------------------------------------------- pre-roll (Vorspann) & theme music (used by the players)

def preroll(item: dict) -> list[dict]:
    """Before a movie: the Vorspann videos (Extras › Vorspann). Random Kinotrailer of other movies were removed in 0.58.0."""
    if item["type"] != "movie":
        return []
    return _vorspann()


def _vorspann() -> list[dict]:
    """Extras › Vorspann: "a,b" = play all in order, "a;b" = pick one at random."""
    raw = (serverconf.get("preroll_paths") or "").strip()
    if not raw:
        return []
    paths = [p.strip() for p in (raw.split(";") if ";" in raw else raw.split(","))]
    paths = [p for p in paths if p and os.path.isfile(p)]
    if ";" in raw and paths:
        paths = [random.choice(paths)]
    return [{"url": f"/api/preroll/{i}?p={abs(hash(p)) % 10**8}", "title": "Vorspann", "path_index": i, "_path": p} for i, p in enumerate(paths)]


@router.get("/preroll/{index}")
def api_preroll(index: int, user: dict = Depends(auth.current_user)):
    raw = (serverconf.get("preroll_paths") or "").strip()
    paths = [p.strip() for p in raw.replace(";", ",").split(",") if p.strip()]
    if index >= len(paths) or not os.path.isfile(paths[index]):
        raise HTTPException(404)
    return FileResponse(paths[index])


# ---------------------------------------------------------------- maintenance & troubleshooting

@router.get("/maintenance")
def api_maintenance(user: dict = Depends(auth.admin_user)):
    from .. import maintenance
    return maintenance.status()


@router.post("/maintenance/run")
def api_maintenance_run(user: dict = Depends(auth.admin_user)):
    import threading
    from .. import maintenance
    threading.Thread(target=maintenance.run, kwargs={"force": True}, daemon=True).start()
    return {"started": True}


@router.post("/troubleshoot/{action}")
def api_troubleshoot(action: str, user: dict = Depends(auth.admin_user)):
    from .. import maintenance
    if action == "optimize-db":
        maintenance.optimize_db(); return {"ok": True, "message": "Datenbank optimiert"}
    if action == "clean-packages":
        return {"ok": True, "message": f"{maintenance.clean_packages()} verwaiste Pakete entfernt"}
    if action == "clean-cache":
        return {"ok": True, "message": f"{maintenance.clean_cache()} alte Cache-Dateien entfernt"}
    raise HTTPException(404)


@router.get("/troubleshoot/logs.txt")
def api_download_logs(user: dict = Depends(auth.admin_user)):
    text = "\n".join(f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(r['t']))} {r['level']:7} {r['name']}: {r['msg']}" for r in logbuffer.LINES)
    return Response(text, media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f"attachment; filename=laterna-log-{time.strftime('%Y%m%d-%H%M')}.txt"})


@router.get("/troubleshoot/database.db")
def api_download_db(user: dict = Depends(auth.admin_user)):
    """Consistent copy of the database. Contains share and mail passwords - handle with care."""
    import sqlite3
    import tempfile
    tmp = Path(tempfile.mkstemp(suffix=".db", dir=str(config.TRANSCODE_DIR))[1])
    src, dst = sqlite3.connect(str(config.DB_PATH)), sqlite3.connect(str(tmp))
    src.backup(dst)
    dst.close(), src.close()
    from starlette.background import BackgroundTask
    return FileResponse(str(tmp), filename=f"laterna-{time.strftime('%Y%m%d-%H%M')}.db", media_type="application/octet-stream",
                        background=BackgroundTask(lambda: tmp.unlink(missing_ok=True)))


@router.post("/scan/cancel")
def api_scan_cancel(user: dict = Depends(auth.admin_user)):
    from .. import scanner
    return {"cancelled": scanner.cancel_scan()}


@router.get("/items/{item_id}/theme")
def api_theme(item_id: int, user: dict = Depends(auth.current_user)):
    """theme.mp3 in the show folder (Titelmusik)."""
    it = db.q1("SELECT id, type FROM items WHERE id = ?", (item_id,))
    if not it or it["type"] != "show":
        raise HTTPException(404)
    ep = db.q1("""SELECT e.path FROM items e JOIN items s ON s.id = e.parent_id WHERE s.parent_id = ? AND e.path IS NOT NULL LIMIT 1""", (item_id,))
    if not ep:
        raise HTTPException(404)
    p = Path(ep["path"]).parent
    for cand in (p, p.parent, p.parent.parent):
        for name in ("theme.mp3", "theme.m4a", "theme.ogg"):
            if (cand / name).exists():
                return FileResponse(str(cand / name))
    raise HTTPException(404)


# ---------------------------------------------------------------- ratings & reviews, metadata editing

class RatingBody(BaseModel):
    stars: float | None = None   # 0.5 .. 5
    review: str | None = None


@router.put("/items/{item_id}/rating")
def api_rate(item_id: int, body: RatingBody, user: dict = Depends(auth.current_user)):
    if not db.q1("SELECT 1 FROM items WHERE id = ?", (item_id,)):
        raise HTTPException(404)
    stars = None if body.stars is None else max(0.5, min(5.0, round(body.stars * 2) / 2))
    review = (body.review or "").strip()[:4000] or None
    if stars is None and not review:
        db.ex("DELETE FROM ratings WHERE user_id = ? AND item_id = ?", (user["id"], item_id))
        return {"ok": True, "deleted": True}
    db.ex("""INSERT INTO ratings(user_id, item_id, stars, review, created_at, updated_at) VALUES(?,?,?,?,?,?)
             ON CONFLICT(user_id, item_id) DO UPDATE SET stars = excluded.stars, review = excluded.review, updated_at = excluded.updated_at""",
          (user["id"], item_id, stars, review, db.now(), db.now()))
    return {"ok": True}


@router.get("/items/{item_id}/reviews")
def api_reviews(item_id: int, user: dict = Depends(auth.current_user)):
    """Reviews of users on this server (those who share their activity, plus your own) and TMDB reviews."""
    it = db.q1("SELECT id, type, tmdb_id FROM items WHERE id = ?", (item_id,))
    if not it:
        raise HTTPException(404)
    from .routes import history_uids
    allowed = history_uids(user)
    local = []
    for r in db.q("""SELECT r.*, u.username, u.full_name, u.has_avatar, u.prefs FROM ratings r JOIN users u ON u.id = r.user_id
                     WHERE r.item_id = ? ORDER BY r.updated_at DESC""", (item_id,)):
        if r["user_id"] not in allowed:
            continue
        local.append({"author": r["full_name"] or r["username"].split("@")[0], "avatar": f"/api/users/{r['user_id']}/avatar" if r["has_avatar"] else None,
                      "stars": r["stars"], "text": r["review"], "date": r["updated_at"], "source": "laterna", "mine": r["user_id"] == user["id"]})
    external = []
    key = metadata.api_key()
    if key and it["tmdb_id"] and it["type"] in ("movie", "show"):
        cache = config.METADATA_DIR / str(item_id) / "reviews.json"
        if cache.exists() and time.time() - cache.stat().st_mtime < 86400:
            external = json.loads(cache.read_text())
        else:
            try:
                r = httpx.get(f"https://api.themoviedb.org/3/{'movie' if it['type'] == 'movie' else 'tv'}/{it['tmdb_id']}/reviews",
                              params=metadata.tmdb_params(), headers=metadata.tmdb_headers(), timeout=15)
                for x in r.json().get("results", [])[:20]:
                    a = x.get("author_details") or {}
                    av = a.get("avatar_path")
                    external.append({"author": x.get("author"), "stars": (a.get("rating") / 2) if a.get("rating") else None,
                                     "text": (x.get("content") or "")[:1500], "date": x.get("created_at", "")[:10], "source": "tmdb", "url": x.get("url"),
                                     "avatar": f"https://image.tmdb.org/t/p/w45{av}" if av and av.startswith("/") and "http" not in av else None})
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(external))
            except (httpx.HTTPError, ValueError):
                pass
    return {"local": local, "external": external}


class MetaEditBody(BaseModel):
    title: str | None = None
    year: int | None = None
    overview: str | None = None
    genres: str | None = None
    content_rating: str | None = None


@router.put("/items/{item_id}/metadata")
def api_edit_metadata(item_id: int, body: MetaEditBody, user: dict = Depends(auth.admin_user)):
    """Edit by hand; the scan keeps these values (metadata_fetched = 1)."""
    from ..scanner import sort_key
    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    if "title" in fields:
        fields["title"] = fields["title"].strip() or "Unbekannt"
        fields["sort_title"] = sort_key(fields["title"])
    clear_rating = "content_rating" in fields and not fields["content_rating"].strip()  # empty = none (a season then follows its show again)
    if "content_rating" in fields:
        fields["content_rating"] = fields["content_rating"].strip() or None
    if not fields:
        return {"ok": True}
    sets = ", ".join(f"{k} = ?" for k in fields)
    db.ex(f"UPDATE items SET {sets}, metadata_fetched = 1, updated_at = ? WHERE id = ?", (*fields.values(), db.now(), item_id))
    if "title" in fields or "overview" in fields:  # metadata updates keep what was typed by hand (metadata._apply)
        metadata.lock_fields(item_id, title="title" in fields, overview="overview" in fields)
    if "content_rating" in fields or clear_rating:
        from ..ratings import refresh_item
        refresh_item(item_id)
    return {"ok": True}


@router.post("/items/{item_id}/poster")
async def api_upload_poster(item_id: int, file: UploadFile = File(...), default: bool = False, user: dict = Depends(auth.admin_user)):
    data = await file.read()
    if not data or len(data) > 20 * 1024 * 1024:
        raise HTTPException(400, "Bild fehlt oder ist zu groß")
    return metadata.upload_artwork(item_id, "poster", data, as_default=default)


@router.post("/items/{item_id}/backdrop")
async def api_upload_backdrop(item_id: int, file: UploadFile = File(...), default: bool = False, user: dict = Depends(auth.admin_user)):
    data = await file.read()
    if not data or len(data) > 20 * 1024 * 1024:
        raise HTTPException(400, "Bild fehlt oder ist zu groß")
    return metadata.upload_artwork(item_id, "backdrop", data, as_default=default)


@router.post("/items/{item_id}/watched")
def api_mark_watched(item_id: int, value: bool = True, user: dict = Depends(auth.current_user)):
    """Mark a movie/episode or a whole show/season as watched (value=false: unwatched)."""
    rows = db.q("""WITH RECURSIVE sub(id) AS (SELECT ? UNION ALL SELECT i.id FROM items i JOIN sub ON i.parent_id = sub.id)
                   SELECT id, duration FROM items WHERE id IN (SELECT id FROM sub) AND path IS NOT NULL AND missing = 0""", (item_id,))
    for r in rows:
        if value:
            db.ex("""INSERT INTO progress(user_id, item_id, position, duration, watched, updated_at) VALUES(?,?,0,?,1,?)
                     ON CONFLICT(user_id, item_id) DO UPDATE SET position = 0, watched = 1, updated_at = excluded.updated_at""",
                  (user["id"], r["id"], r["duration"], db.now()))
        else:
            db.ex("DELETE FROM progress WHERE user_id = ? AND item_id = ?", (user["id"], r["id"]))
    return {"ok": True, "count": len(rows)}



# ---------------------------------------------------------------- people (cast & crew pages)

GENDER = {1: "weiblich", 2: "männlich", 3: "nicht-binär"}
DEPT_DE = {"Acting": "Schauspiel", "Directing": "Regie", "Writing": "Drehbuch", "Production": "Produktion", "Sound": "Ton & Musik",
           "Camera": "Kamera", "Editing": "Schnitt", "Art": "Ausstattung", "Costume & Make-Up": "Kostüm & Maske", "Crew": "Crew",
           "Visual Effects": "Visuelle Effekte", "Lighting": "Licht", "Creator": "Idee"}


@router.get("/person/{person_id}")
def api_person(person_id: int, user: dict = Depends(auth.current_user)):
    """Person from TMDB (cached for a week) plus the titles of this server they appear in."""
    if not metadata.api_key():
        raise HTTPException(400, "Für Personen-Infos ist ein TMDB-Key nötig (Einstellungen › Metadaten)")
    cache = config.METADATA_DIR / "people" / f"{person_id}.json"
    data = None
    if cache.exists() and time.time() - cache.stat().st_mtime < 7 * 86400:
        data = json.loads(cache.read_text())
    else:
        try:
            params = metadata.tmdb_params(language=metadata.tmdb_language(), append_to_response="combined_credits,external_ids")
            r = httpx.get(f"https://api.themoviedb.org/3/person/{person_id}", params=params, headers=metadata.tmdb_headers(), timeout=20)
            if r.status_code == 404:
                raise HTTPException(404, "Person bei TMDB nicht gefunden")
            data = r.json()
            if not data.get("biography"):  # no German biography: use the English one
                en = httpx.get(f"https://api.themoviedb.org/3/person/{person_id}", params=metadata.tmdb_params(language="en-US"),
                               headers=metadata.tmdb_headers(), timeout=20).json()
                data["biography"], data["biography_lang"] = en.get("biography") or "", "en"
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(data))
        except httpx.HTTPError as e:
            raise HTTPException(502, f"TMDB nicht erreichbar: {e}")
    # titles in this library: match by TMDB person id in the stored cast/crew
    clause, params = _lib_clause(user, "i")
    mine = []
    needle = f'"id": {person_id}'
    for row in db.q(f"SELECT {', '.join('i.' + c.strip() for c in ITEM_COLS.split(','))}, i.extra FROM items i "
                    f"WHERE i.type IN ('movie','show') AND i.missing = 0 AND i.extra LIKE ?{clause}", (f"%{needle}%", *params)):
        try:
            ex = json.loads(row.pop("extra") or "{}")
        except ValueError:
            continue
        roles = [p.get("role") for p in ex.get("cast", []) + ex.get("crew", []) if p.get("id") == person_id and p.get("role")]
        if roles:
            row["person_role"] = ", ".join(dict.fromkeys(roles))
            mine.append(row)
    mine = _decorate(mine, user["id"])
    for m in mine:
        m["csub_override"] = m["person_role"]
    owned = {m["tmdb_id"] for m in mine}
    known, seen = [], set()
    cc = data.get("combined_credits") or {}
    for c in sorted(cc.get("cast", []) + cc.get("crew", []), key=lambda c: -(c.get("vote_count") or 0)):
        key = (c.get("media_type"), c.get("id"))
        if key in seen or c.get("id") in owned or c.get("media_type") not in ("movie", "tv"):
            continue
        seen.add(key)
        date = c.get("release_date") or c.get("first_air_date") or ""
        known.append({"title": c.get("title") or c.get("name"), "year": date[:4] or None, "type": "Film" if c["media_type"] == "movie" else "Serie",
                      "role": c.get("character") or c.get("job") or "", "poster": f"https://image.tmdb.org/t/p/w185{c['poster_path']}" if c.get("poster_path") else None,
                      "link": f"https://www.themoviedb.org/{c['media_type']}/{c['id']}"})
        if len(known) >= 24:
            break
    return {"id": person_id, "name": data.get("name"), "biography": data.get("biography") or "", "biography_lang": data.get("biography_lang", "de"),
            "birthday": data.get("birthday"), "deathday": data.get("deathday"), "place_of_birth": data.get("place_of_birth"),
            "known_for": DEPT_DE.get(data.get("known_for_department"), data.get("known_for_department")), "gender": GENDER.get(data.get("gender")),
            "photo": f"https://image.tmdb.org/t/p/h632{data['profile_path']}" if data.get("profile_path") else None,
            "imdb": (data.get("external_ids") or {}).get("imdb_id"), "tmdb_link": f"https://www.themoviedb.org/person/{person_id}",
            "in_library": mine, "known": known}



# ---------------------------------------------------------------- TV pairing ("Gib diesen Code ein")

_pairings: dict[str, dict] = {}
PAIR_TTL = 600


class PairStart(BaseModel):
    device: str | None = None


@router.post("/tv/pair/start")
def api_pair_start(body: PairStart, request: Request):
    """Called by the TV app without login: returns a short code the user confirms on laterna/link."""
    import secrets as _s
    for k in [k for k, v in _pairings.items() if time.time() - v["created"] > PAIR_TTL]:
        _pairings.pop(k, None)
    if len(_pairings) > 50:
        raise HTTPException(429, "Zu viele offene Kopplungen")
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    code = "".join(_s.choice(alphabet) for _ in range(6))
    pid = _s.token_urlsafe(24)
    _pairings[pid] = {"code": code, "created": time.time(), "device": (body.device or "Samsung TV")[:60],
                      "ip": request.client.host if request.client else "", "token": None, "user": None}
    from ..main import base_url
    return {"id": pid, "code": code, "expires_in": PAIR_TTL, "link": base_url(request) + "/link"}


@router.get("/tv/pair/{pid}/qr.svg", include_in_schema=False)
def api_pair_qr(pid: str, request: Request):
    """QR code for the TV's pairing screen: the phone camera opens laterna/link with the code already filled in."""
    p = _pairings.get(pid)
    if not p or time.time() - p["created"] > PAIR_TTL:
        raise HTTPException(404, "Kopplung abgelaufen")
    import io
    import segno
    from fastapi.responses import Response as _Resp
    from ..main import base_url
    buf = io.BytesIO()
    segno.make(f"{base_url(request)}/link?code={p['code']}", error="m").save(buf, kind="svg", scale=10, border=2, dark="#111", light="#fff")
    return _Resp(buf.getvalue(), media_type="image/svg+xml", headers={"Cache-Control": "no-store"})


@router.get("/tv/pair/{pid}")
def api_pair_status(pid: str):
    p = _pairings.get(pid)
    if not p or time.time() - p["created"] > PAIR_TTL:
        raise HTTPException(404, "Kopplung abgelaufen")
    if not p["token"]:
        return {"status": "waiting"}
    _pairings.pop(pid, None)  # token is handed out exactly once
    return {"status": "done", "token": p["token"], "user": p["user"]}


class TvLog(BaseModel):
    msg: str


@router.post("/tv/log")
def api_tv_log(body: TvLog, request: Request, user: dict = Depends(auth.current_user)):
    """Diagnostics from the TV app (e.g. what the Samsung player answers to a jump), written to the server log."""
    import logging
    logging.getLogger("laterna.tvapp").info("TV-App %s (%s): %s", user["username"], request.client.host if request.client else "?", body.msg[:1200])
    return {"ok": True}


class PairConfirm(BaseModel):
    code: str


@router.post("/tv/pair/confirm")
def api_pair_confirm(body: PairConfirm, request: Request, user: dict = Depends(auth.current_user)):
    code = "".join(ch for ch in body.code.upper() if ch.isalnum())
    p = next((v for v in _pairings.values() if v["code"] == code and not v["token"] and time.time() - v["created"] < PAIR_TTL), None)
    if not p:
        raise HTTPException(404, "Code unbekannt oder abgelaufen. Am Fernseher wird ein neuer angezeigt.")
    token = auth.create_session(user["id"])
    db.ex("UPDATE sessions SET user_agent = ?, ip = ? WHERE token = ?", (f"Laterna TV-App ({p['device']})", p["ip"], token))
    p["token"], p["user"] = token, _public(user)
    events.record("user", f"{user['username']} hat {p['device']} gekoppelt")
    return {"ok": True, "device": p["device"]}
