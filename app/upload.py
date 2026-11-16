"""Resumable media upload. A user with the upload right streams a (possibly large) file into an upload-enabled
library. Bytes are appended to a temp file, so a dropped connection resumes from the current offset instead of
starting over. The finished file is moved into the library folder (under a per-user subfolder; whole folder uploads
keep their structure) and the library is rescanned so it shows up as a film/series."""
import hashlib
import logging
import os
import re
import threading
from pathlib import Path

from . import config, db, scanner

log = logging.getLogger("laterna.upload")
TMP_SUBDIR = ".laterna-uploads"
MAX_BYTES = (int(os.environ.get("LATERNA_UPLOAD_MAX_GB", "0") or 0)) * 1024**3  # 0 = no limit
_UNSAFE = re.compile(r"[^\w .()\[\]\-]+", re.UNICODE)  # keeps unicode letters/digits/_ , strips path-unsafe chars


MAX_DEPTH = 8  # folder levels kept from an uploaded folder tree
KINDS = ("movie", "tv")
BUCKET = {"movie": "Filme", "tv": "Serien"}  # subfolders a mixed library reads as films / series (scanner.MIXED_*_DIRS)


def safe_name(name: str) -> str:
    name = os.path.basename((name or "").replace("\\", "/")).strip()
    name = _UNSAFE.sub("_", name).lstrip(".")
    return name[:200] or "upload"


def safe_rel(name: str) -> str:
    """Relative path of an uploaded file inside the user's upload folder: 'Serie/Staffel 1/Folge.mkv' keeps its
    folders, every component is cleaned like safe_name; '.', '..' and empty parts are dropped."""
    parts = []
    for p in (name or "").replace("\\", "/").split("/"):
        p = p.strip()
        if p in ("", ".", ".."):
            continue
        p = _UNSAFE.sub("_", p).lstrip(".")[:200]
        if p:
            parts.append(p)
    return "/".join(parts[-MAX_DEPTH:]) or "upload"


def _show_folder(filename: str) -> str:
    """'American Dad (2005) - S03E04 - Titel.mkv' -> 'American Dad (2005)': a bare episode file gets its own show
    folder, so the series scanner groups it instead of treating the user folder as the show.
    Release names use dots/underscores as spaces ('Scooby-Doo.auf.heisser.Spur.S01E02...') - those become spaces."""
    stem = Path(filename).stem
    m = scanner.EPISODE_RE.search(stem) or scanner.EPISODE_ALT_RE.search(stem)
    head = re.sub(r"[\s._\-\[\(]+$", "", stem[:m.start()]) if m else ""
    head = re.sub(r"\s+", " ", re.sub(r"[._]+", " ", head or stem)).strip()
    return safe_name(head)


def _norm(name: str) -> str:
    return re.sub(r"[^\w]+", "", name.casefold())


def _existing_show_dir(parent: Path, folder: str) -> str:
    """Reuse a show folder that already exists under another spelling ('Scooby-Doo.auf.heisser.Spur' vs.
    'Scooby-Doo auf heisser Spur'), so single episodes of one show do not end up as two shows."""
    want = _norm(folder)
    try:
        for e in os.scandir(parent):
            if e.is_dir() and not e.name.startswith(".") and _norm(e.name) == want:
                return e.name
    except OSError:
        pass
    return folder


_scan_timers: dict[int, threading.Timer] = {}
_scan_timers_lock = threading.Lock()


def schedule_scan(lib_id: int, delay: float = 20.0) -> None:
    """One scan after the last finished file of a batch instead of one per file (each scan runs ffprobe over the
    share and competes with the running upload). If a scan is already running, try again a bit later."""
    def fire():
        with _scan_timers_lock:
            _scan_timers.pop(lib_id, None)
        if not scanner.scan_async(lib_id):
            schedule_scan(lib_id, 30.0)
    with _scan_timers_lock:
        old = _scan_timers.pop(lib_id, None)
        if old:
            old.cancel()
        t = threading.Timer(delay, fire)
        t.daemon = True
        _scan_timers[lib_id] = t
        t.start()


def append(tmp: Path, data: bytes) -> int:
    """Blocking write of one block (runs in a worker thread, the share can be slow). Returns the new file size."""
    with open(tmp, "ab") as f:
        f.write(data)
        return f.tell()


def is_video(name: str) -> bool:
    return Path(name).suffix.lower() in config.VIDEO_EXTENSIONS


def _root(lib: dict) -> Path:
    roots = scanner.library_roots(lib["id"])
    return Path(roots[0] if roots else lib["path"])


def upload_libraries(user: dict) -> list[dict]:
    """Libraries this user may upload into. Admins into every library marked "Upload erlaubt" (libraries.allow_upload;
    if none is marked, into all of them); everyone else into the single library the admin assigned them
    (users.upload_library_id)."""
    if user.get("is_admin"):
        return list(db.q("SELECT * FROM libraries WHERE allow_upload = 1 ORDER BY COALESCE(position, 1000000), name")) or \
            list(db.q("SELECT * FROM libraries ORDER BY COALESCE(position, 1000000), name"))
    lid = user.get("upload_library_id")
    return list(db.q("SELECT * FROM libraries WHERE id = ?", (lid,))) if lid else []


def can_upload_to(user: dict, lib: dict | None) -> bool:
    if not lib:
        return False
    return any(l["id"] == lib["id"] for l in upload_libraries(user))


def _user_folder(user: dict) -> str:
    return safe_name(user.get("full_name") or (user.get("username") or "").split("@")[0]) or "upload"


def tmp_path(lib: dict, user: dict, name: str, size: int) -> Path:
    key = hashlib.sha1(f"{user['id']}|{safe_rel(name)}|{size}".encode()).hexdigest()[:20]
    return _root(lib) / TMP_SUBDIR / f"{key}.part"


def disk(lib: dict) -> dict:
    """Free and total bytes of the filesystem the library lives on (e.g. the NAS share for uploads)."""
    try:
        st = os.statvfs(str(_root(lib)))
        return {"free": st.f_bavail * st.f_frsize, "total": st.f_blocks * st.f_frsize}
    except OSError:
        return {"free": None, "total": None}


def current_offset(lib: dict, user: dict, name: str, size: int) -> int:
    try:
        return tmp_path(lib, user, name, size).stat().st_size
    except OSError:
        return 0


def dest_folder(lib: dict, user: dict, kind: str) -> Path:
    """<root>/<User> - inside a mixed library <root>/<User>/Filme or /Serien, which the mixed scanner reads as a
    nested collection (films as films, series as series)."""
    d = _root(lib) / _user_folder(user)
    return d / BUCKET.get(kind, BUCKET["movie"]) if lib["type"] == "mixed" else d


def finalize(lib: dict, user: dict, name: str, tmp: Path, kind: str = "movie") -> Path:
    rel = Path(safe_rel(name))
    dest_dir = dest_folder(lib, user, kind)
    if kind == "tv" and lib["type"] == "mixed" and len(rel.parts) == 1:
        rel = Path(_existing_show_dir(dest_dir, _show_folder(rel.name))) / rel.name  # bare episode file -> show folder
    dest = dest_dir / rel
    if dest_dir not in dest.parents:  # components are sanitized, this only guards against future mistakes
        raise ValueError(f"Upload-Ziel außerhalb des Ordners: {rel}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    stem, ext = os.path.splitext(dest.name)
    n = 2
    while dest.exists():
        dest = dest.with_name(f"{stem} ({n}){ext}")
        n += 1
    os.replace(tmp, dest)
    log.info("Upload fertig: %s -> %s (Benutzer %s, Mediathek %s)", rel, dest, user.get("username"), lib["name"])
    return dest
