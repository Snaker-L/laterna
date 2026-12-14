"""Filme und Serien von einem NAS auf ein anderes verschieben, mit gleicher Ordnerstruktur.

Ablauf pro Titel (Film-Ordner bzw. Serien-Ordner):
  1. in einen versteckten Ordner neben dem Ziel kopieren (".laterna-move-…": den übergeht der Scanner), Größe jeder Datei prüfen
  2. verwaltet Sonarr/Radarr den Titel: dort den neuen Pfad eintragen (ohne dass sie selbst verschieben)
  3. unter der Scan-Sperre umbenennen und Laternas Pfade umschreiben - Gesehen-Status, Bewertungen, Bilder hängen an
     der ID und bleiben
  4. erst dann das Original löschen; Sonarr/Radarr lesen den Titel neu ein
Vorher prüft check(): Ziel beschreibbar, Platz, Original löschbar, und ob Sonarr/Radarr das Ziel sehen (Markerdatei im
Ziel, gesucht über ihre Dateisystem-API, denn deren Pfade unterscheiden sich von Laternas). Sehen sie es, fehlt aber
der Stammordner, wird er dort angelegt; sehen sie es nicht, sind ihre Titel gesperrt."""
import logging
import os
import secrets
import shutil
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
MOVIE_LIB_TYPES = ("movie", "mixed")
SHOW_LIB_TYPES = ("tv", "mixed")
ARR_WAIT = 8     # seconds the list waits for Sonarr/Radarr when nothing is cached yet (without them: no "managed" badge)
MOUNT_WAIT = 4   # seconds the list waits for the targets' mounts (free space, writable)

_lock = threading.Lock()
_job: dict = {"running": False}


# ---------------------------------------------------------------- what can be moved

def _roots() -> list[dict]:
    return db.q("SELECT lf.library_id, lf.path, l.name, l.type FROM library_folders lf JOIN libraries l ON l.id = lf.library_id")


def _root_of(path: str, roots: list[dict], library_id: int | None = None) -> str | None:
    """The library folder a path lies in (the longest one; the item's own library first)."""
    hits = [r["path"].rstrip("/") for r in roots if path.startswith(r["path"].rstrip("/") + "/") and (library_id is None or r["library_id"] == library_id)]
    return max(hits, key=len) if hits else None


def _arr_maps() -> dict:
    try:
        return arr._maps()
    except Exception:  # noqa: BLE001
        log.exception("Sonarr/Radarr nicht abrufbar")
        return {}


def _unit(item: dict, roots: list[dict], maps: dict, dir_counts: dict | None = None, list_files: bool = True) -> dict | None:
    """What moving a title means: its folder (or, for a film without a folder of its own, its file and the files with
    the same name stem next to it) relative to the library folder it lies in.
    dir_counts: films per folder, counted once for a whole list (saves one query per film);
    list_files=False: don't read the folder on the NAS for the companion files (only needed when actually moving)."""
    if item["type"] == "movie":
        if not item.get("path"):
            return None
        root = _root_of(item["path"], roots, item["library_id"]) or _root_of(item["path"], roots)
        if not root:
            return None
        d = os.path.dirname(item["path"])
        if dir_counts is not None:
            others = dir_counts.get(d, 0)
        else:
            others = db.q1("SELECT COUNT(*) AS n FROM items WHERE type = 'movie' AND missing = 0 AND path LIKE ? ESCAPE '\\'", (_like(d) + "/%",))["n"]
        if d != root and others <= 1:
            rec = (maps.get("movies") or {}).get(_norm(os.path.basename(d)))
            return {"mode": "dir", "src": d, "root": root, "rel": os.path.relpath(d, root), "arr": ("radarr", rec) if rec else None}
        stem = Path(item["path"]).stem
        if not list_files:
            return {"mode": "files", "src": item["path"], "files": [item["path"]], "root": root,
                    "rel": os.path.relpath(item["path"], root), "arr": None}
        try:
            files = sorted(str(p) for p in Path(d).iterdir() if p.is_file() and p.name.startswith(stem))
        except OSError:
            files = [item["path"]]
        return {"mode": "files", "src": item["path"], "files": files or [item["path"]], "root": root,
                "rel": os.path.relpath(item["path"], root), "arr": None}
    folder = (item.get("folder") or "").rstrip("/")
    root = _root_of(folder, roots, item["library_id"]) or _root_of(folder, roots) if folder else None
    if not root:
        return None
    rec = (maps.get("series") or {}).get(_norm(os.path.basename(folder)))
    return {"mode": "dir", "src": folder, "root": root, "rel": os.path.relpath(folder, root), "arr": ("sonarr", rec) if rec else None}


def _within(fn, default, seconds: float):
    """fn() in its own thread, at most `seconds` long: a hanging NAS mount or Sonarr/Radarr must not keep the list
    from loading (the thread may finish later on its own)."""
    box: dict = {}

    def run():
        try:
            box["v"] = fn()
        except Exception:  # noqa: BLE001
            log.exception("Medien verschieben: %s", getattr(fn, "__name__", fn))
    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(seconds)
    return box.get("v", default)


def _target_info(p: str) -> dict:
    return {"writable": _writable(p), "free": _free(p)}


def _like(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def candidates(kind: str) -> dict:
    """Films ("movie") or shows ("show") with where they lie now, size and whether Radarr/Sonarr manage them."""
    kind = "show" if kind == "show" else "movie"
    roots = _roots()
    # for the list only the "managed by" badge needs Sonarr/Radarr: take what is already cached, however old, instead of
    # waiting for their whole libraries (check() before moving always asks them afresh)
    maps = arr._cache if arr._cache.get("at") else _within(_arr_maps, {}, ARR_WAIT)
    if kind == "movie":
        rows = db.q("SELECT id, library_id, type, title, year, path, folder, size FROM items WHERE type = 'movie' AND missing = 0 ORDER BY sort_title")
    else:
        rows = db.q("""SELECT s.id, s.library_id, s.type, s.title, s.year, s.path, s.folder,
                       (SELECT SUM(e.size) FROM items se JOIN items e ON e.parent_id = se.id WHERE se.parent_id = s.id AND e.missing = 0) AS size
                       FROM items s WHERE s.type = 'show' AND s.missing = 0 ORDER BY s.sort_title""")
    dir_counts: dict | None = None
    if kind == "movie":
        dir_counts = {}
        for r in rows:
            if r["path"]:
                d = os.path.dirname(r["path"])
                while d and d != "/" and d != os.path.dirname(d):  # count the film in its folder and every folder above
                    dir_counts[d] = dir_counts.get(d, 0) + 1
                    d = os.path.dirname(d)
    out = []
    for r in rows:
        u = _unit(r, roots, maps, dir_counts, list_files=False)
        if not u:
            continue
        out.append({"id": r["id"], "title": r["title"], "year": r["year"], "size": r["size"] or 0, "root": u["root"], "rel": u["rel"],
                    "managed": {"radarr": "Radarr", "sonarr": "Sonarr"}[u["arr"][0]] if u["arr"] else None})
    lib_types = MOVIE_LIB_TYPES if kind == "movie" else SHOW_LIB_TYPES
    targets = [{"path": r["path"].rstrip("/"), "library": r["name"]} for r in roots if r["type"] in lib_types]
    infos: dict = {}
    threads = [threading.Thread(target=lambda t=t: infos.__setitem__(t["path"], _target_info(t["path"])), daemon=True) for t in targets]
    for t in threads:
        t.start()
    end = time.time() + MOUNT_WAIT
    for t in threads:
        t.join(max(0.0, end - time.time()))
    for t in targets:  # a target whose mount doesn't answer in time can't be chosen
        t.update(infos.get(t["path"]) or {"writable": False, "free": None, "error": "antwortet nicht"})
    return {"items": out, "roots": sorted({x["root"] for x in out}), "targets": targets}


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

def check(ids: list[int], target: str, locate=True) -> dict:
    """Everything that would stop the move, before anything is touched. Per title: ok or the reason; overall problems
    (target not writable, too little space) block all."""
    target = (target or "").rstrip("/")
    out: dict = {"target": target, "problems": [], "warnings": [], "units": [], "arr": [], "total": 0, "free": _free(target)}
    if not target or not os.path.isdir(target):
        out["problems"].append(f"Zielordner {target or '?'} gibt es nicht (Freigabe eingebunden?)")
        return _done(out)
    if not _writable(target) or not _probe_write(target):
        out["problems"].append(f"In {target} kann Laterna nicht schreiben – die Freigabe ist wohl „nur lesen“ eingebunden "
                               "(Quellen verwalten › Bearbeiten › Haken bei „nur lesen“ entfernen)")
        return _done(out)
    roots = _roots()
    maps = _arr_maps()
    covered_by = _root_of(target + "/x", roots)
    need_svc: dict[str, dict] = {}
    for iid in ids:
        item = db.q1("SELECT id, library_id, type, title, year, path, folder FROM items WHERE id = ? AND type IN ('movie', 'show')", (iid,))
        if not item:
            continue
        u = _unit(item, roots, maps)
        entry = {"id": iid, "title": item["title"], "year": item["year"], "problem": None}
        out["units"].append(entry)
        if not u:
            entry["problem"] = "liegt in keinem Mediathek-Ordner"
            continue
        entry.update(src=u["src"], rel=u["rel"], dest=os.path.join(target, u["rel"]), managed=u["arr"][1]["_svc"]["name"] if u["arr"] else None)
        if u["root"] == target or target.startswith(u["src"].rstrip("/") + "/") or u["src"].startswith(target + "/"):
            entry["problem"] = "liegt schon dort"
            continue
        if os.path.exists(entry["dest"]):
            entry["problem"] = "am Ziel gibt es diesen Ordner schon"
            continue
        parent = os.path.dirname(u["src"]) if u["mode"] == "dir" else os.path.dirname(u["src"])
        if not os.access(parent, os.W_OK):
            entry["problem"] = "Quelle ist nur lesbar eingebunden – das Original könnte nicht gelöscht werden"
            continue
        try:
            entry["size"] = _tree_size(u["src"], u.get("files"))
        except OSError as e:
            entry["problem"] = f"Quelle nicht lesbar: {e}"
            continue
        out["total"] += entry["size"]
        if covered_by and _root_of(target + "/x", roots, item["library_id"]) is None:
            lib = next((r["name"] for r in roots if r["path"].rstrip("/") == covered_by), "?")
            out["warnings"].append(f"{target} gehört zur Mediathek „{lib}“ – „{item['title']}“ erscheint danach dort")
        if u["arr"]:
            svc = u["arr"][1]["_svc"]
            need_svc.setdefault(svc["id"], svc)
            entry["svc"] = svc["id"]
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
                if entry.get("svc") == sid and not entry["problem"]:
                    entry["problem"] = why
                    out["total"] -= entry.get("size", 0)
        elif not info["root_exists"]:
            out["warnings"].append(f"{svc.get('name')} sieht das Ziel als {info['path']} – dieser Stammordner wird dort angelegt")
    if out["free"] is not None and out["total"] > out["free"] - SPACE_RESERVE:
        out["problems"].append(f"Zu wenig Platz auf dem Ziel: {_gb(out['total'])} nötig, {_gb(out['free'])} frei")
    return _done(out)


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


def start(ids: list[int], target: str) -> dict:
    with _lock:
        if _job.get("running"):
            raise RuntimeError("Es läuft schon ein Verschieben")
    chk = check(ids, target)
    if chk["problems"]:
        raise RuntimeError(" · ".join(chk["problems"]))
    todo = [u for u in chk["units"] if not u["problem"]]
    if not todo:
        raise RuntimeError("Nichts zu verschieben: " + " · ".join(f"{u['title']}: {u['problem']}" for u in chk["units"]))
    with _lock:
        _job.clear()
        _job.update(running=True, cancel=False, target=chk["target"], total=sum(u.get("size", 0) for u in todo), copied=0,
                    current=None, done=[], errors=[{"title": u["title"], "error": u["problem"]} for u in chk["units"] if u["problem"]],
                    count=len(todo), started=time.time(), finished=None)
    threading.Thread(target=_run, args=(todo, chk), daemon=True, name="mover").start()
    return status()


def _run(todo: list[dict], chk: dict) -> None:
    arr_paths = {a["id"]: a for a in chk["arr"]}
    try:
        for a in chk["arr"]:  # Stammordner anlegen, wo Sonarr/Radarr das Ziel sehen, aber noch keinen haben
            if a["path"] and not a["root_exists"]:
                svc = next(s for s in services.all_() if s["id"] == a["id"])
                try:
                    services.send_json(svc, "POST", "/api/v3/rootfolder", {"path": a["path"]})
                    log.info("%s: Stammordner %s angelegt", svc.get("name"), a["path"])
                except RuntimeError as e:
                    log.warning("%s: Stammordner %s nicht angelegt: %s", svc.get("name"), a["path"], e)
        roots, maps = _roots(), _arr_maps()
        for entry in todo:
            if _job.get("cancel"):
                break
            item = db.q1("SELECT id, library_id, type, title, year, path, folder FROM items WHERE id = ?", (entry["id"],))
            u = _unit(item, roots, maps) if item else None
            with _lock:
                _job["current"] = entry["title"]
            try:
                if not u:
                    raise RuntimeError("nicht mehr gefunden")
                arr_target = (arr_paths.get(u["arr"][1]["_svc"]["id"]) or {}).get("path") if u["arr"] else None
                move_unit(item, u, chk["target"], arr_target)
                with _lock:
                    _job["done"].append({"title": entry["title"], "dest": os.path.join(chk["target"], u["rel"])})
            except _Cancelled:
                with _lock:
                    _job["errors"].append({"title": entry["title"], "error": "abgebrochen – Original unverändert"})
                break
            except Exception as e:  # noqa: BLE001
                log.exception("Verschieben von %s fehlgeschlagen", entry["title"])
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


def move_unit(item: dict, u: dict, target: str, arr_target: str | None) -> None:
    """Copy, check, tell Sonarr/Radarr, switch over, delete the original - see the module text."""
    from . import scanner  # noqa: PLC0415  (scanner imports a lot)
    dest = os.path.join(target, u["rel"])
    parent = os.path.dirname(dest)
    os.makedirs(parent, exist_ok=True)
    tmp = os.path.join(parent, f".laterna-move-{secrets.token_hex(4)}")
    if u["mode"] == "dir":
        pairs = []
        for dp, _dn, fn in os.walk(u["src"]):
            for f in fn:
                s = os.path.join(dp, f)
                pairs.append((s, os.path.join(tmp, os.path.relpath(s, u["src"]))))
        os.makedirs(tmp)
    else:
        pairs = [(f, os.path.join(tmp, os.path.basename(f))) for f in u["files"]]
        os.makedirs(tmp)
    arr_old = None
    try:
        for s, d in pairs:
            _copy_file(s, d)
        if u["arr"] and arr_target:
            arr_old = _arr_set_path(u["arr"], arr_target.rstrip("/") + "/" + u["rel"].replace(os.sep, "/"))
        elif u["arr"]:
            raise RuntimeError("Sonarr/Radarr sieht das Ziel nicht")
        if not scanner._scan_lock.acquire(timeout=1800):
            raise RuntimeError("Suchlauf läuft zu lange – später erneut versuchen")
        try:
            if u["mode"] == "dir":
                os.rename(tmp, dest)
                _repath(u["src"], dest)
            else:
                for f in u["files"]:
                    os.rename(os.path.join(tmp, os.path.basename(f)), os.path.join(parent, os.path.basename(f)))
                    _repath(f, os.path.join(parent, os.path.basename(f)))
                os.rmdir(tmp)
            _ensure_library_folder(item["library_id"], target)
        finally:
            scanner._scan_lock.release()
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        if arr_old:
            try:
                _arr_set_path(u["arr"], arr_old)
            except Exception:  # noqa: BLE001
                log.exception("Pfad in %s nicht zurückgesetzt", u["arr"][1]["_svc"].get("name"))
        raise
    # switched over: now the original can go
    try:
        if u["mode"] == "dir":
            shutil.rmtree(u["src"])
        else:
            for f in u["files"]:
                os.unlink(f)
    except OSError as e:
        log.warning("%s: Original nicht vollständig gelöscht: %s", item["title"], e)
    if u["arr"]:
        _arr_rescan(u["arr"])
    log.info("%s verschoben: %s -> %s", item["title"], u["src"], dest)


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
