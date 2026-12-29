"""Server-wide settings from the settings pages (stored in the settings table, with defaults)."""
import ipaddress
import json
import logging

from . import config, db

DEFAULTS = {
    # Allgemein
    "log_debug": False, "log_verbose": False,
    # Fernzugriff
    "public_port": "",
    # Mediathek
    "scan_auto_changes": True, "scan_periodic": True, "scan_interval_hours": config.SCAN_INTERVAL_HOURS or 6,
    "empty_trash": True, "allow_media_deletion": False, "continue_weeks": 16, "continue_max": 40,
    "watched_threshold": 90, "thumbnails": "frames", "scanner_low_priority": False,
    # Netzwerk
    "lan_networks": "", "no_auth_networks": "", "webhooks_enabled": True,
    # Transcoder (hwaccel: start value from LATERNA_HWACCEL, afterwards set on the settings page)
    "hwaccel": config.HWACCEL if config.HWACCEL in ("auto", "vaapi", "nvenc", "qsv", "v4l2m2m", "software") else "auto",
    "transcoder_quality": "auto", "background_preset": "veryfast", "disable_video_transcode": False,
    "max_transcodes": config.MAX_TRANSCODE_SESSIONS, "max_background": 1,
    # Geplante Aufgaben
    "maint_start": 2, "maint_end": 5, "backup_db": True, "backup_dir": str(config.CONFIG_DIR / "backups"), "backup_keep": 5,
    "optimize_db_weekly": True, "clean_packages_weekly": True, "clean_cache_weekly": True, "maint_scan_all": False,
    "maint_analyze": True, "maint_auto_optimize": False, "maint_refresh_meta": True,
    # Optimierte Versionen: target folder (e.g. a mounted share) and the free-space brake
    "optimize_dir": str(config.CONFIG_DIR / "optimized"), "optimize_min_free_gb": 10,
    # Offline copies (phone/tablet app) in a folder of their own; empty = optimize_dir. 0 GB = same brake as optimize_min_free_gb
    "offline_dir": "", "offline_min_free_gb": 0,
    # Offline copies for the phone/tablet app: days on the server after the last download (0 = keep for good)
    "offline_keep_days": 1,
    # Anmeldung: login lifetime and HTTPS-only cookies (start values from LATERNA_SESSION_DAYS / _SECURE_COOKIES)
    "session_days": config.SESSION_DAYS, "secure_cookies": config.SECURE_COOKIES,
    # Benutzer: additional blocked names (comma-separated), on top of the built-in list in names.py
    "blocked_names": "",
    # Extras
    "preroll_paths": "",
    # Extras tab on the detail page: which trailers to list
    "extras_local": True, "extras_youtube": True,
    # Mediatheken
    "combine_recent": False,
    # Wechselnde Bilder: every art_rotate_days another poster/background from up to art_rotate_count per title
    "art_rotate": False, "art_rotate_days": 7, "art_rotate_count": 5, "art_rotate_kinds": "poster,backdrop",
    "art_rotate_libs": "", "art_rotate_auto": True,
    # DLNA
    "dlna_enabled": False, "dlna_name": "", "dlna_libraries": "", "dlna_max_age": "",
    # Sprachen (defaults for users without own choice)
    "auto_select_tracks": True, "default_audio_lang": "", "default_sub_mode": "auto", "default_sub_lang": "",
}
CHOICES = {
    "hwaccel": ("auto", "vaapi", "nvenc", "qsv", "v4l2m2m", "software"),
    "thumbnails": ("frames", "never"),
    "transcoder_quality": ("auto", "speed", "quality"),
    "background_preset": ("ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow"),
    "default_sub_mode": ("auto", "off", "forced", "always"),
}
X264_PRESET = {"auto": "veryfast", "speed": "ultrafast", "quality": "fast"}


def get(key: str):
    raw = db.get_setting("srv_" + key)
    default = DEFAULTS[key]
    if raw is None:
        return default
    try:
        v = json.loads(raw)
    except ValueError:
        return default
    return type(default)(v) if not isinstance(default, str) else str(v)


def all_values() -> dict:
    return {k: get(k) for k in DEFAULTS}


_dir_ok: dict[str, float] = {}  # folder -> when it passed check_offline_dir (a NAS takes seconds for the test file)


def check_offline_dir(path: str) -> str:
    """Like _check_offline_dir, but a folder that passed in the last 10 minutes is not tested again: picking it
    under „Durchsuchen…“ already checked it, saving right after should not make the admin wait a second time."""
    import time
    p = (path or "").strip().rstrip("/")
    if p and time.time() - _dir_ok.get(p, 0) < 600:
        return p
    p = _check_offline_dir(path)
    if p:
        _dir_ok[p] = time.time()
    return p


def _check_offline_dir(path: str) -> str:
    """Offline-copy folder chosen in the settings: absolute, outside every library folder, creatable and writable
    (checked with a test file). Returns the cleaned path; raises ValueError with a German message."""
    import os
    import uuid
    p = (path or "").strip()
    if not p:
        return ""
    p = p.rstrip("/") or "/"
    if not p.startswith("/") or p == "/":
        raise ValueError("Ordner für Offline-Kopien: bitte einen vollständigen Pfad im Container angeben, z. B. /mnt/offline")
    for r in db.q("SELECT path FROM library_folders"):
        root = (r["path"] or "").rstrip("/")
        if root and (p == root or p.startswith(root + "/")):
            raise ValueError(f"Ordner für Offline-Kopien liegt in einem Mediathek-Ordner ({root}) – bitte einen Ordner außerhalb wählen")
    try:
        os.makedirs(p, exist_ok=True)
    except OSError as e:
        raise ValueError(f"Ordner für Offline-Kopien lässt sich nicht anlegen: {p} ({e.strerror or e})")
    test = os.path.join(p, f".laterna-test-{uuid.uuid4().hex[:8]}")
    try:
        with open(test, "wb") as f:
            f.write(b"laterna")
        os.remove(test)
    except OSError as e:
        raise ValueError(f"In den Ordner für Offline-Kopien kann Laterna nicht schreiben: {p} ({e.strerror or e})")
    return p


def set_values(values: dict) -> dict:
    # check the offline folder first, so a refused folder saves nothing of the form; unchanged = no check
    # (the maintenance form always sends every field, a share that is offline right now must not block the rest)
    if "offline_dir" in values:
        new = str(values.get("offline_dir") or "").strip()
        values = {**values, "offline_dir": new if new == get("offline_dir") else check_offline_dir(new)}
    for k, v in values.items():
        if k not in DEFAULTS:
            continue
        d = DEFAULTS[k]
        if isinstance(d, bool):
            v = bool(v)
        elif isinstance(d, int):
            v = int(v)
        else:
            v = str(v or "").strip()
        if k in CHOICES and v not in CHOICES[k]:
            raise ValueError(f"Ungültiger Wert für {k}")
        if k in ("lan_networks", "no_auth_networks") and v:
            for n in v.split(","):
                ipaddress.ip_network(n.strip(), strict=False)  # raises ValueError
        if k in ("maint_start", "maint_end"):
            v = max(0, min(23, v))
        if k == "watched_threshold":
            v = max(50, min(100, v))
        if k == "offline_min_free_gb":
            v = max(0, min(1000, v))  # 0 = same value as optimize_min_free_gb
        if k == "optimize_min_free_gb":
            v = max(1, min(1000, v))
        if k == "art_rotate_days":
            v = max(1, min(365, v))
        if k == "art_rotate_count":
            v = max(2, min(20, v))
        if k == "art_rotate_kinds":
            v = ",".join(x for x in v.split(",") if x in ("poster", "backdrop"))
        if k == "art_rotate_libs":
            v = ",".join(x.strip() for x in v.split(",") if x.strip().isdigit())
        if k == "offline_keep_days":
            v = max(0, min(3650, v))
        if k == "session_days":
            v = max(1, min(365, v))
        if k in ("max_transcodes", "max_background"):
            v = max(0 if k == "max_background" else 1, min(32, v))
        db.set_setting("srv_" + k, json.dumps(v))
    apply_logging()
    return all_values()


def secure_cookie(request) -> bool:
    """Secure flag for login cookies: only when switched on AND the request came over HTTPS (directly or through a
    reverse proxy). Plain-HTTP access in the home network keeps working, so nobody locks himself out."""
    if not get("secure_cookies"):
        return False
    proto = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return request.url.scheme == "https" or proto == "https"


def session_seconds() -> int:
    return get("session_days") * 86400


def networks(key: str) -> list:
    out = []
    for n in (get(key) or "").split(","):
        n = n.strip()
        if n:
            try:
                out.append(ipaddress.ip_network(n, strict=False))
            except ValueError:
                pass
    return out


def in_networks(ip: str, key: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(a.version == n.version and a in n for n in networks(key))


def apply_logging() -> None:
    try:
        level = logging.DEBUG if get("log_debug") or get("log_verbose") else getattr(logging, config.LOG_LEVEL.upper(), logging.INFO)
    except Exception:  # noqa: BLE001  (database not ready)
        return
    logging.getLogger().setLevel(level)
    for noisy in ("httpx", "httpcore", "multipart"):
        logging.getLogger(noisy).setLevel(logging.DEBUG if get("log_verbose") else logging.WARNING)
