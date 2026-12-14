"""Medien zwischen Ordnern bzw. NAS verschieben - zwei Fenster wie im Total Commander: links und rechts je ein Ort
(Ordner einer Mediathek, eingebundene Freigabe oder beliebiger Ordner), markierte Ordner/Dateien wandern in den
aktuellen Ordner der anderen Seite.

Ablauf pro markiertem Eintrag (Ordner, bzw. Datei samt gleichnamiger Begleitdateien):
  1. in einen versteckten Ordner im Ziel kopieren (".laterna-move-…": den übergeht der Scanner), Größe jeder Datei prüfen
  2. liegen darin Titel, die Sonarr/Radarr verwalten (auch mehrere, z. B. ein Ordner „A“ mit vielen Filmen): dort den
     neuen Pfad eintragen (ohne dass sie selbst verschieben)
  3. unter der Scan-Sperre umbenennen und Laternas Pfade umschreiben - Gesehen-Status, Bewertungen, Bilder hängen an
     der ID und bleiben; liegt das Ziel in keinem Ordner der Mediathek, wird es einer
  4. erst dann das Original löschen; Sonarr/Radarr lesen die Titel neu ein
Vorher prüft check(): Ziel beschreibbar, Platz, Original löschbar, und ob Sonarr/Radarr das Ziel sehen (Markerdatei im
Ziel, gesucht über ihre Dateisystem-API, denn deren Pfade unterscheiden sich von Laternas). Sehen sie es, fehlt aber
der Stammordner, wird er dort angelegt; sehen sie es nicht, bleibt der Eintrag gesperrt."""
import logging
import os
import secrets
import shutil
import stat
import threading
import time
import urllib.parse
from pathlib import Path

from . import arr, db, services
from .completeness import _norm

log = logging.getLogger("laterna.mover")
CHUNK = 8 * 1024 * 1024
SPACE_RESERVE = 1024 ** 3  # keep 1 GB free on the target
ARR_SKIP = {"proc", "sys", "dev", "run", "etc", "usr", "bin", "sbin", "lib", "lib32", "lib64", "libx32", "boot", "var", "tmp", "opt",
            "srv", "root", "home", "app", "lsiopy", "package", "defaults", "config", "etc", "snap", "lost+found"}
ARR_MAX_DEPTH = 5
ARR_MAX_LISTINGS = 400
SKIP_NAMES = {"@eaDir", "#recycle", "$RECYCLE.BIN", "System Volume Information", "lost+found"}
MOUNT_WAIT = 4    # seconds the place list waits for a mount (free space, writable)
BROWSE_WAIT = 45  # seconds a folder listing may take before the NAS counts as not answering

_lock = threading.Lock()
_job: dict = {"running": False}


def _within(fn, default, seconds: float, reraise: bool = False):
    """fn() in its own thread, at most `seconds` long: a hanging NAS mount must not hang the request (the thread may
    finish later on its own). reraise: an exception of fn is raised here instead of logged."""
    box: dict = {}

    def run():
        try:
            box["v"] = fn()
        except Exception as e:  # noqa: BLE001
            box["e"] = e
            if not reraise:
                log.exception("Medien verschieben: %s", getattr(fn, "__name__", fn))
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    if reraise and "e" in box:
        raise box["e"]
    return box.get("v", default)


def _roots() -> list[dict]:
    return db.q("SELECT lf.library_id, lf.path, l.name, l.type FROM library_folders lf JOIN libraries l ON l.id = lf.library_id")


def _root_of(path: str, roots: list[dict], library_id: int | None = None) -> str | None:
    """The library folder a path lies in (the longest one; only folders of `library_id` if given)."""
    hits = [r["path"].rstrip("/") for r in roots if (path == r["path"].rstrip("/") or path.startswith(r["path"].rstrip("/") + "/"))
            and (library_id is None or r["library_id"] == library_id)]
    return max(hits, key=len) if hits else None


def _arr_maps() -> dict:
    try:
        return arr._maps()
    except Exception:  # noqa: BLE001
        log.exception("Sonarr/Radarr nicht abrufbar")
        return {}


def _cached_maps() -> dict:
    """Sonarr/Radarr as far as already known - for the listings, which must not wait for them."""
    return arr._cache if arr._cache.get("at") else {}


def _like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _norm_path(p: str) -> str:
    p = os.path.normpath(p or "")
    if not os.path.isabs(p):
        raise ValueError(f"Kein absoluter Pfad: {p}")
    return p


def _under(p: str, d: str) -> bool:
    """p is d or lies below it."""
    return p == d or p.startswith(d.rstrip("/") + "/")


def _writable(p: str) -> bool:
    try:
        return os.path.isdir(p) and os.access(p, os.W_OK)
    except OSError:
        return False


def _free(p: str) -> int | None:
    try:
        return shutil.disk_usage(p).free
    except OSError:
        return None


def _tree_size(src: str, files: list[str] | None = None) -> int:
    if files:
        return sum(os.path.getsize(f) for f in files if os.path.isfile(f))
    total = 0
    for dp, _dn, fn in os.walk(src):
        for f in fn:
            try:
                total += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return total


# ---------------------------------------------------------------- the two panes: places and folder listings

def places(library_id: int | None = None) -> dict:
    """What the pane drop-downs offer for a library: its folders, the mounted network shares, the folders of other
    libraries of the same kind - each with free space and whether Laterna may write there."""
    from . import shares  # noqa: PLC0415
    libs = db.q("SELECT id, name, type FROM libraries ORDER BY COALESCE(position, 1e9), id")
    lib = next((x for x in libs if x["id"] == library_id), libs[0] if libs else None)
    roots = _roots()
    out: list[dict] = []
    seen: set[str] = set()

    def add(path: str, label: str, group: str):
        path = path.rstrip("/") or "/"
        if path not in seen:
            seen.add(path)
            out.append({"path": path, "label": label, "group": group})
    if lib:
        for r in roots:
            if r["library_id"] == lib["id"]:
                add(r["path"], r["path"], f"Mediathek {lib['name']}")
    mounted = shares._mounted_paths()
    for s in db.q("SELECT * FROM shares ORDER BY name"):
        mp = str(shares.mount_point(s))
        if mp in mounted:
            add(mp, f"{s['name']} ({mp})", "Netzwerkfreigaben")
    if lib:
        for r in roots:
            if r["library_id"] != lib["id"] and r["type"] == lib["type"]:
                add(r["path"], f"{r['path']} · {r['name']}", "Andere Mediatheken")
    infos: dict = {}
    threads = [threading.Thread(target=lambda p=p["path"]: infos.__setitem__(p, {"writable": _writable(p), "free": _free(p)}), daemon=True)
               for p in out]
    for t in threads:
        t.start()
    end = time.time() + MOUNT_WAIT
    for t in threads:
        t.join(max(0.0, end - time.time()))
    for p in out:  # a mount that doesn't answer in time can't be used
        p.update(infos.get(p["path"]) or {"writable": False, "free": None, "error": "antwortet nicht"})
    return {"libraries": libs, "library": lib["id"] if lib else None, "places": out}


def browse(path: str, quick: bool = False) -> dict:
    """One pane: the folders and files in `path` (hidden ones left out), folders first. What Laterna knows about
    them comes from the database, not from the NAS: the title and year of a film or show folder, how many titles a
    folder holds, their size, and whether Sonarr/Radarr manage it (from what is cached - no waiting for them).
    quick: without asking the NAS at all - only what Laterna knows lies there ("partial"); the pane shows that at
    once and then asks again without quick (a slow NAS can take long for a big folder)."""
    path = _norm_path(path)
    base = path.rstrip("/") + "/"
    hi = path.rstrip("/") + "0"  # "0" follows "/": everything below `path` sorts between base and hi (uses the path index)
    rows = db.q("SELECT id, type, title, year, path, size FROM items WHERE missing = 0 AND path >= ? AND path < ?", (base, hi))
    shows = db.q("SELECT id, title, year, folder FROM items WHERE type = 'show' AND missing = 0 AND folder >= ? AND folder < ?", (base, hi))
    # folder or file, and a file's size: from the database where Laterna knows the entry, from the NAS only for the rest
    known: dict[str, tuple[bool, int | None]] = {}
    for r in rows:
        top, sep, _rest = r["path"][len(base):].partition("/")
        known[top] = (True, None) if sep else known.get(top, (False, r["size"]))
    for s in shows:
        known[s["folder"][len(base):].split("/", 1)[0]] = (True, None)

    def listing():  # names only: one directory read; a stat per entry costs a round trip each on SMB/NFS
        return [n for n in os.listdir(path) if not n.startswith(".") and n not in SKIP_NAMES]
    if quick:
        names = list(known)
    else:
        try:
            names = _within(listing, None, BROWSE_WAIT, reraise=True)
        except FileNotFoundError:
            raise RuntimeError(f"{path} gibt es nicht (mehr)") from None
        except NotADirectoryError:
            raise RuntimeError(f"{path} ist kein Ordner") from None
        except PermissionError:
            raise RuntimeError(f"Keine Berechtigung für {path}") from None
        if names is None:
            raise RuntimeError(f"{path} antwortet nicht (Freigabe hängt?)")
    unknown = [n for n in names if n not in known]

    def stats():
        out = {}
        for n in unknown:
            try:
                st = os.stat(os.path.join(path, n))
                out[n] = (stat.S_ISDIR(st.st_mode), st.st_size)
            except OSError:
                pass
        return out
    found = (_within(stats, None, BROWSE_WAIT) or {}) if unknown else {}
    entries = []
    for n in names:
        is_dir, size = known.get(n) or found.get(n) or (None, None)
        if is_dir is None:
            continue  # vanished, or the NAS didn't answer for it
        entries.append({"name": n, "path": os.path.join(path, n), "dir": is_dir, "size": None if is_dir else size})
    maps = _cached_maps()
    by_name = {e["name"]: e for e in entries}
    for e in entries:
        e.update(size_db=0, titles=0, title=None, year=None, kind=None, managed=None)
    movie_dirs: dict[str, list[dict]] = {}
    for r in rows:
        rel = r["path"][len(base):]
        top = rel.split("/", 1)[0]
        e = by_name.get(top)
        if not e:
            continue
        e["size_db"] += r["size"] or 0
        if r["path"] == e["path"]:  # the entry is this file
            e.update(title=r["title"], year=r["year"], kind=r["type"])
        if r["type"] == "movie":
            e["titles"] += 1
            movie_dirs.setdefault(os.path.dirname(r["path"]), []).append(r)
    for s in shows:
        e = by_name.get(s["folder"][len(base):].split("/", 1)[0])
        if e:
            e["titles"] += 1
            if s["folder"].rstrip("/") == e["path"]:
                e.update(title=s["title"], year=s["year"], kind="show")
                rec = (maps.get("series") or {}).get(_norm(e["name"]))
                e["managed"] = "Sonarr" if rec else None
    for e in entries:
        if e["dir"] and e["kind"] is None and len(movie_dirs.get(e["path"], [])) == 1 and e["titles"] == 1:
            m = movie_dirs[e["path"]][0]
            e.update(title=m["title"], year=m["year"], kind="movie")
            e["managed"] = "Radarr" if (maps.get("movies") or {}).get(_norm(e["name"])) else None
        if e["dir"]:
            e["size"] = e["size_db"] or None  # folders: what Laterna knows lies in them (reading the NAS would be slow)
        del e["size_db"]
    entries.sort(key=lambda e: (not e["dir"], e["name"].casefold()))
    parent = os.path.dirname(path) if path != "/" else None
    if quick:
        return {"path": path, "parent": parent, "entries": entries, "partial": True, "writable": None, "free": None}
    info = _within(lambda: (_writable(path), _free(path)), (None, None), MOUNT_WAIT)
    return {"path": path, "parent": parent, "entries": entries, "partial": False, "writable": info[0], "free": info[1]}


def mkdir(path: str, name: str) -> str:
    """A new folder in `path` (F7 in the pane)."""
    path = _norm_path(path)
    name = (name or "").strip()
    if not name or name in (".", "..") or "/" in name or "\\" in name or name.startswith("."):
        raise RuntimeError("Ungültiger Ordnername")
    new = os.path.join(path, name)
    if os.path.exists(new):
        raise RuntimeError(f"{name} gibt es dort schon")
    try:
        os.mkdir(new)
    except OSError as e:
        raise RuntimeError(f"Ordner nicht angelegt: {e.strerror or e}") from None
    return new


# ---------------------------------------------------------------- what moving an entry means

def _unit(src: str, target: str, maps: dict) -> dict:
    """What moving `src` into `target` takes: a folder moves as a whole; a file takes the files with the same name
    stem next to it (subtitles, .nfo, poster). Plus the titles Sonarr/Radarr manage in it and the libraries of the
    titles in it."""
    if os.path.isdir(src):
        u = {"mode": "dir", "src": src, "files": None, "dest": os.path.join(target, os.path.basename(src))}
        like = _like(src) + "/%"
        movies = db.q("SELECT id, library_id, path FROM items WHERE type = 'movie' AND missing = 0 AND path LIKE ? ESCAPE '\\'", (like,))
        shows = db.q("SELECT id, library_id, folder FROM items WHERE type = 'show' AND missing = 0 AND (folder = ? OR folder LIKE ? ESCAPE '\\')", (src, like))
        libs = {r["library_id"] for r in db.q("SELECT DISTINCT library_id FROM items WHERE path LIKE ? ESCAPE '\\' OR folder = ? OR folder LIKE ? ESCAPE '\\'",
                                                  (like, src, like))}
        refs = []
        per_dir: dict[str, int] = {}
        for m in movies:
            per_dir[os.path.dirname(m["path"])] = per_dir.get(os.path.dirname(m["path"]), 0) + 1
        for d, n in per_dir.items():  # a film's own folder is what Radarr knows as its path
            rec = (maps.get("movies") or {}).get(_norm(os.path.basename(d))) if n == 1 else None
            if rec:
                refs.append({"kind": "radarr", "rec": rec, "old": d})
        for s in shows:
            rec = (maps.get("series") or {}).get(_norm(os.path.basename(s["folder"].rstrip("/"))))
            if rec:
                refs.append({"kind": "sonarr", "rec": rec, "old": s["folder"].rstrip("/")})
    else:
        d, stem = os.path.dirname(src), Path(src).stem
        try:
            files = sorted(str(p) for p in Path(d).iterdir() if p.is_file() and (str(p) == src or p.name.startswith(stem + ".")))
        except OSError:
            files = [src]
        u = {"mode": "files", "src": src, "files": files or [src], "dest": os.path.join(target, os.path.basename(src))}
        libs = {r["library_id"] for r in db.q(f"SELECT DISTINCT library_id FROM items WHERE path IN ({','.join('?' * len(u['files']))})", tuple(u["files"]))}
        refs = []
    for r in refs:  # where the title's folder lies after the move, seen from Laterna
        r["new"] = os.path.join(target, os.path.relpath(r["old"], os.path.dirname(src)))
    u["refs"], u["libs"] = refs, sorted(libs)
    return u


def _library_target(src: str, target: str, library_id: int, roots: list[dict]) -> str:
    """Which folder becomes the library's folder on the target: keeps the source's layout below its library folder
    (moving …/Filme/A/Titel into Ziel/A makes Ziel the library folder, not Ziel/A)."""
    root = _root_of(os.path.dirname(src), roots, library_id)
    sub = os.path.relpath(os.path.dirname(src), root) if root else "."
    if sub != "." and target.endswith("/" + sub):
        return target[: -len(sub) - 1]
    return target


# ---------------------------------------------------------------- Sonarr/Radarr: where do they see the target?

def arr_locate(svc: dict, target: str) -> str | None:
    """Path under which a Sonarr/Radarr instance sees Laterna's folder `target` (their containers mount the NAS
    elsewhere: Laterna /mnt/shares/archiv/Filme, Radarr maybe /archiv/Filme). A marker file is put into the target and
    searched for through the service's file system API: its root folders and their parents first, then from "/".
    None = the service does not see the target at all."""
    marker = Path(target) / f".laterna-probe-{secrets.token_hex(6)}"
    marker.write_text("Laterna: Prüfung, ob Sonarr/Radarr diesen Ordner sehen - wird gleich wieder gelöscht\n")
    try:
        roots = [r.get("path", "").rstrip("/") for r in services.get_json(svc, "/api/v3/rootfolder") or [] if r.get("path")]
        queue: list[tuple[str, int]] = []
        for r in roots:
            parts = [p for p in r.split("/") if p]
            for n in range(len(parts), 0, -1):  # the root folder, then its parents
                queue.append(("/" + "/".join(parts[:n]), n))
        queue.append(("/", 0))
        seen: set[str] = set()
        listings = 0
        while queue and listings < ARR_MAX_LISTINGS:
            p, depth = queue.pop(0)
            p = p.rstrip("/") or "/"
            if p in seen:
                continue
            seen.add(p)
            listings += 1
            q = urllib.parse.quote(p if p.endswith("/") else p + "/")
            try:
                lst = services.get_json(svc, f"/api/v3/filesystem?path={q}&includeFiles=true&allowFoldersWithoutTrailingSlashes=true")
            except Exception:  # noqa: BLE001
                continue
            if any(f.get("name") == marker.name for f in lst.get("files") or []):
                return p
            if depth < ARR_MAX_DEPTH:
                for d in lst.get("directories") or []:
                    name = d.get("name") or ""
                    if depth == 0 and name.lower() in ARR_SKIP:
                        continue
                    if name.startswith(".") or name in ("@eaDir", "#recycle", "$RECYCLE.BIN"):
                        continue
                    queue.append((d.get("path") or (p.rstrip("/") + "/" + name), depth + 1))
        return None
    finally:
        try:
            marker.unlink()
        except OSError:
            pass


def _arr_root_exists(svc: dict, arr_path: str) -> bool:
    for r in services.get_json(svc, "/api/v3/rootfolder") or []:
        rp = (r.get("path") or "").rstrip("/")
        if rp and (arr_path == rp or arr_path.startswith(rp + "/")):
            return True
    return False



# ---------------------------------------------------------------- check

def _plan(paths: list[str], target: str, locate: bool = True) -> dict:
    """Everything that would stop the move, before anything is touched. Per entry ok or the reason; overall problems
    (target not writable, too little space) block all. Entries keep their internal plan under "_u"."""
    target = (target or "").rstrip("/")
    out: dict = {"target": target, "problems": [], "warnings": [], "units": [], "arr": [], "total": 0, "free": None}
    try:
        target = _norm_path(target)
    except ValueError:
        out["problems"].append("Kein Zielordner gewählt")
        return _done(out)
    out["target"], out["free"] = target, _free(target)
    if not os.path.isdir(target):
        out["problems"].append(f"Zielordner {target} gibt es nicht (Freigabe eingebunden?)")
        return _done(out)
    if not _writable(target) or not _probe_write(target):
        out["problems"].append(f"In {target} kann Laterna nicht schreiben – die Freigabe ist wohl „nur lesen“ eingebunden "
                               "(Quellen verwalten › Bearbeiten › Haken bei „nur lesen“ entfernen)")
        return _done(out)
    roots = _roots()
    maps = _arr_maps()
    srcs: list[str] = []
    for p in paths or []:
        try:
            p = _norm_path(p)
        except ValueError:
            continue
        if p not in srcs:
            srcs.append(p)
    srcs = [p for p in srcs if not any(q != p and _under(p, q) for q in srcs)]  # inside another marked folder: moves with it
    need_svc: dict[str, dict] = {}
    taken: set[str] = set()
    for src in srcs:
        entry = {"src": src, "title": os.path.basename(src), "dest": os.path.join(target, os.path.basename(src)), "problem": None,
                 "managed": [], "size": 0}
        out["units"].append(entry)
        if not os.path.exists(src):
            entry["problem"] = "gibt es nicht (mehr)"
            continue
        if os.path.dirname(src) == target:
            entry["problem"] = "liegt schon dort"
            continue
        if _under(target, src):
            entry["problem"] = "das Ziel liegt in diesem Ordner"
            continue
        u = _unit(src, target, maps)
        files = u["files"] or [src]
        if u["mode"] == "files" and any(f in taken for f in files):
            out["units"].pop()  # a companion file of an entry already planned (e.g. .srt next to the marked .mkv)
            continue
        taken.update(files)
        if any(os.path.exists(os.path.join(target, os.path.basename(f))) for f in files):
            entry["problem"] = "am Ziel gibt es das schon"
            continue
        if not os.access(os.path.dirname(src), os.W_OK):
            entry["problem"] = "Quelle ist nur lesbar eingebunden – das Original könnte nicht gelöscht werden"
            continue
        try:
            entry["size"] = _tree_size(src, u["files"])
        except OSError as e:
            entry["problem"] = f"Quelle nicht lesbar: {e}"
            continue
        if u["mode"] == "files" and len(files) > 1:
            entry["title"] += f" (+{len(files) - 1} Begleitdatei{'en' if len(files) > 2 else ''})"
        entry["_u"] = u
        out["total"] += entry["size"]
        for lib_id in u["libs"]:
            lt = _library_target(src, target, lib_id, roots)
            other = _root_of(lt, roots)
            if other and _root_of(lt, roots, lib_id) is None:
                lib = next((r["name"] for r in roots if r["path"].rstrip("/") == other), "?")
                w = f"{target} gehört zur Mediathek „{lib}“ – was darin liegt, erscheint danach dort"
                if w not in out["warnings"]:
                    out["warnings"].append(w)
        for r in u["refs"]:
            svc = r["rec"]["_svc"]
            need_svc.setdefault(svc["id"], svc)
            if svc.get("name") not in entry["managed"]:
                entry["managed"].append(svc.get("name"))
    for sid, svc in need_svc.items():
        info = {"id": sid, "name": svc.get("name"), "path": None, "root_exists": False, "error": None}
        if locate:
            try:
                info["path"] = arr_locate(svc, target)
                info["root_exists"] = bool(info["path"]) and _arr_root_exists(svc, info["path"])
            except Exception as e:  # noqa: BLE001
                info["error"] = str(e)
        out["arr"].append(info)
        if not info["path"]:
            why = info["error"] or f"{svc.get('name')} sieht {target} nicht – das NAS muss auch im {svc.get('name')}-Container eingebunden sein"
            for entry in out["units"]:
                if not entry["problem"] and any(r["rec"]["_svc"]["id"] == sid for r in entry.get("_u", {}).get("refs", [])):
                    entry["problem"] = why
                    out["total"] -= entry["size"]
        elif not info["root_exists"]:
            out["warnings"].append(f"{svc.get('name')} sieht das Ziel als {info['path']} – dieser Stammordner wird dort angelegt")
    if out["free"] is not None and out["total"] > out["free"] - SPACE_RESERVE:
        out["problems"].append(f"Zu wenig Platz auf dem Ziel: {_gb(out['total'])} nötig, {_gb(out['free'])} frei")
    return _done(out)


def check(paths: list[str], target: str, locate: bool = True) -> dict:
    """_plan() without the internal parts (they hold the Sonarr/Radarr records with their API keys)."""
    out = _plan(paths, target, locate)
    out["units"] = [{k: v for k, v in u.items() if not k.startswith("_")} for u in out["units"]]
    return out


def _done(out: dict) -> dict:
    out["ok"] = not out["problems"] and any(not u["problem"] for u in out["units"])
    return out


def _probe_write(target: str) -> bool:
    p = Path(target) / f".laterna-write-{secrets.token_hex(4)}"
    try:
        p.write_bytes(b"")
        p.unlink()
        return True
    except OSError:
        return False


def _gb(n: int | None) -> str:
    return f"{(n or 0) / 1024 ** 3:.1f} GB"


# ---------------------------------------------------------------- the job

def status() -> dict:
    with _lock:
        return {k: (list(v) if isinstance(v, list) else v) for k, v in _job.items()}


def cancel() -> None:
    with _lock:
        if _job.get("running"):
            _job["cancel"] = True



def start(paths: list[str], target: str) -> dict:
    with _lock:
        if _job.get("running"):
            raise RuntimeError("Es läuft schon ein Verschieben")
    chk = _plan(paths, target)
    if chk["problems"]:
        raise RuntimeError(" · ".join(chk["problems"]))
    todo = [u for u in chk["units"] if not u["problem"]]
    if not todo:
        raise RuntimeError("Nichts zu verschieben: " + " · ".join(f"{u['title']}: {u['problem']}" for u in chk["units"]))
    with _lock:
        _job.clear()
        _job.update(running=True, cancel=False, target=chk["target"], total=sum(u["size"] for u in todo), copied=0,
                    current=None, done=[], errors=[{"title": u["title"], "error": u["problem"]} for u in chk["units"] if u["problem"]],
                    count=len(todo), started=time.time(), finished=None)
    threading.Thread(target=_run, args=(todo, chk), daemon=True, name="mover").start()
    return status()


def _run(todo: list[dict], chk: dict) -> None:
    arr_paths = {a["id"]: a.get("path") for a in chk["arr"]}
    try:
        for a in chk["arr"]:  # Stammordner anlegen, wo Sonarr/Radarr das Ziel sehen, aber noch keinen haben
            if a["path"] and not a["root_exists"]:
                svc = next(s for s in services.all_() if s["id"] == a["id"])
                try:
                    services.send_json(svc, "POST", "/api/v3/rootfolder", {"path": a["path"]})
                    log.info("%s: Stammordner %s angelegt", svc.get("name"), a["path"])
                except RuntimeError as e:
                    log.warning("%s: Stammordner %s nicht angelegt: %s", svc.get("name"), a["path"], e)
        for entry in todo:
            if _job.get("cancel"):
                break
            with _lock:
                _job["current"] = entry["title"]
            try:
                move_unit(entry["_u"], chk["target"], arr_paths)
                with _lock:
                    _job["done"].append({"title": entry["title"], "dest": entry["dest"]})
            except _Cancelled:
                with _lock:
                    _job["errors"].append({"title": entry["title"], "error": "abgebrochen – Original unverändert"})
                break
            except Exception as e:  # noqa: BLE001
                log.exception("Verschieben von %s fehlgeschlagen", entry["src"])
                with _lock:
                    _job["errors"].append({"title": entry["title"], "error": str(e)})
        arr.invalidate()
    finally:
        with _lock:
            _job.update(running=False, current=None, finished=time.time())


class _Cancelled(Exception):
    pass


def _progress(n: int) -> None:
    with _lock:
        _job["copied"] = _job.get("copied", 0) + n
        cancelled = _job.get("cancel")
    if cancelled:
        raise _Cancelled()


def _copy_file(src: str, dst: str) -> None:
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        while True:
            buf = fi.read(CHUNK)
            if not buf:
                break
            fo.write(buf)
            _progress(len(buf))
    shutil.copystat(src, dst)
    if os.path.getsize(src) != os.path.getsize(dst):
        raise RuntimeError(f"Kopie von {os.path.basename(src)} unvollständig")



def move_unit(u: dict, target: str, arr_paths: dict) -> None:
    """Copy, check, tell Sonarr/Radarr, switch over, delete the original - see the module text."""
    from . import scanner  # noqa: PLC0415  (scanner imports a lot)
    os.makedirs(target, exist_ok=True)
    tmp = os.path.join(target, f".laterna-move-{secrets.token_hex(4)}")
    if u["mode"] == "dir":
        pairs = []
        for dp, _dn, fn in os.walk(u["src"]):
            for f in fn:
                s = os.path.join(dp, f)
                pairs.append((s, os.path.join(tmp, os.path.relpath(s, u["src"]))))
    else:
        pairs = [(f, os.path.join(tmp, os.path.basename(f))) for f in u["files"]]
    os.makedirs(tmp)
    if u["mode"] == "dir":
        for dp, dn, _fn in os.walk(u["src"]):  # empty folders (e.g. "Extras") too
            for d in dn:
                os.makedirs(os.path.join(tmp, os.path.relpath(os.path.join(dp, d), u["src"])), exist_ok=True)
    changed: list[tuple[dict, str]] = []  # Sonarr/Radarr entries already pointed to the target, with their old path
    moved: list[tuple[str, str]] = []  # (original, copy at the target) already switched over in Laterna
    try:
        for s, d in pairs:
            _copy_file(s, d)
        for r in u["refs"]:
            arr_target = arr_paths.get(r["rec"]["_svc"]["id"])
            if not arr_target:
                raise RuntimeError(f"{r['rec']['_svc'].get('name')} sieht das Ziel nicht")
            new = arr_target.rstrip("/") + "/" + os.path.relpath(r["new"], target).replace(os.sep, "/")
            changed.append((r, _arr_set_path((r["kind"], r["rec"]), new)))
        if not scanner._scan_lock.acquire(timeout=1800):
            raise RuntimeError("Suchlauf läuft zu lange – später erneut versuchen")
        try:
            if u["mode"] == "dir":
                os.rename(tmp, u["dest"])
                moved.append((u["src"], u["dest"]))
                _repath(u["src"], u["dest"])
            else:
                for f in u["files"]:
                    nf = os.path.join(target, os.path.basename(f))
                    os.rename(os.path.join(tmp, os.path.basename(f)), nf)
                    moved.append((f, nf))
                    _repath(f, nf)
                os.rmdir(tmp)
            roots = _roots()
            for lib_id in u["libs"]:
                _ensure_library_folder(lib_id, _library_target(u["src"], target, lib_id, roots))
        finally:
            scanner._scan_lock.release()
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        for orig, copy in reversed(moved):  # the original is still complete: Laterna points back to it, the copy goes
            try:
                _repath(copy, orig)
            except Exception:  # noqa: BLE001
                log.exception("Pfade von %s nicht zurückgesetzt", copy)
            if os.path.isdir(copy):
                shutil.rmtree(copy, ignore_errors=True)
            elif os.path.exists(copy):
                try:
                    os.unlink(copy)
                except OSError:
                    pass
        for r, old in changed:
            try:
                _arr_set_path((r["kind"], r["rec"]), old)
            except Exception:  # noqa: BLE001
                log.exception("Pfad in %s nicht zurückgesetzt", r["rec"]["_svc"].get("name"))
        raise
    # switched over: now the original can go
    try:
        if u["mode"] == "dir":
            shutil.rmtree(u["src"])
        else:
            for f in u["files"]:
                os.unlink(f)
    except OSError as e:
        log.warning("%s: Original nicht vollständig gelöscht: %s", u["src"], e)
    for r in u["refs"]:
        _arr_rescan((r["kind"], r["rec"]))
    log.info("Verschoben: %s -> %s", u["src"], u["dest"])


def _arr_set_path(arr_ref: tuple, new_path: str) -> str:
    """Set a series'/movie's path in Sonarr/Radarr without letting them move files; returns the old path."""
    kind, rec = arr_ref
    svc = rec["_svc"]
    ep = "series" if kind == "sonarr" else "movie"
    full = services.get_json(svc, f"/api/v3/{ep}/{rec['id']}")
    old = full.get("path")
    full["path"] = new_path
    services.send_json(svc, "PUT", f"/api/v3/{ep}/{rec['id']}?moveFiles=false", full)
    return old


def _arr_rescan(arr_ref: tuple) -> None:
    kind, rec = arr_ref
    body = {"name": "RescanSeries", "seriesId": rec["id"]} if kind == "sonarr" else {"name": "RescanMovie", "movieId": rec["id"]}
    try:
        services.send_json(rec["_svc"], "POST", "/api/v3/command", body)
    except RuntimeError as e:
        log.warning("Neu einlesen in %s nicht angestoßen: %s", rec["_svc"].get("name"), e)


def _repath(old: str, new: str) -> None:
    """All items at or below `old` (title, seasons, episodes, extras) now live under `new`."""
    old = old.rstrip("/")
    like = _like(old) + "/%"
    rows = db.q("SELECT id, path, folder FROM items WHERE path = ? OR folder = ? OR path LIKE ? ESCAPE '\\' OR folder LIKE ? ESCAPE '\\'",
                (old, old, like, like))
    for r in rows:
        def mv(p: str | None) -> str | None:
            if p and (p == old or p.startswith(old + "/")):
                return new + p[len(old):]
            return p
        db.ex("UPDATE items SET path = ?, folder = ? WHERE id = ?", (mv(r["path"]), mv(r["folder"]), r["id"]))


def _ensure_library_folder(library_id: int, target: str) -> None:
    """The target becomes a folder of the title's library if no folder of that library covers it yet."""
    rows = db.q("SELECT path FROM library_folders WHERE library_id = ?", (library_id,))
    if any(target == r["path"].rstrip("/") or target.startswith(r["path"].rstrip("/") + "/") for r in rows):
        return
    if db.q1("SELECT 1 FROM library_folders WHERE path = ?", (target,)):
        return  # belongs to another library: the scan of that one finds the title there
    db.ex("INSERT INTO library_folders (library_id, path) VALUES (?, ?)", (library_id, target))
    log.info("Ordner %s zur Mediathek %s hinzugefügt", target, library_id)
