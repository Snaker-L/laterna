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
Ziel, gesucht über ihre Dateisystem-API, denn deren Pfade unterscheiden sich von Laternas). Ist das Ziel dort kein
Stammverzeichnis, sagt der Dialog, dass es dort angelegt gehört (Laterna legt keines an); sehen sie es nicht, fragt der Dialog: Pfad selbst angeben oder nicht eintragen
(der Titel wird dort dann nicht mehr überwacht). Ein fehlender Zielordner wird angelegt. Den Fortschritt meldet status()
je Eintrag in Schritten (Kopieren mit Bytes, Pfad eintragen, umschalten, Original löschen, neu einlesen)."""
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
ARR_TTL = 600  # seconds the answer of Sonarr/Radarr (login, where they see a folder) is reused
_arr_cache: dict[tuple, tuple[float, object]] = {}
_checks: dict[str, dict] = {}  # progress of running checks, by the id the dialog sends along


def _cached(key: tuple, fn):
    """(value, from_cache): Sonarr/Radarr are asked once, not at every check of the dialog."""
    hit = _arr_cache.get(key)
    if hit and time.time() - hit[0] < ARR_TTL:
        return hit[1], True
    v = fn()
    _arr_cache[key] = (time.time(), v)
    return v, False


_tmp_lock = threading.Lock()


def _tmp_list_file() -> Path:
    from . import config  # noqa: PLC0415
    return Path(config.CONFIG_DIR) / "move-temp.json"


def _tmp_note(path: str, add: bool) -> None:
    """Remembers the hidden copy folders (.laterna-move-…) on disk, so that what a restart or a failed clean-up
    leaves behind is removed at the next start (cleanup_leftovers)."""
    import json  # noqa: PLC0415
    with _tmp_lock:
        f = _tmp_list_file()
        try:
            items = json.loads(f.read_text()) if f.exists() else []
        except (OSError, ValueError):
            items = []
        items = [x for x in items if x != path] + ([path] if add else [])
        try:
            f.write_text(json.dumps(items))
        except OSError as e:
            log.warning("Liste der Kopie-Ordner nicht gespeichert: %s", e)


def cleanup_leftovers() -> None:
    """At the start: copies of a move that was cut off (server restart) are deleted - the originals are untouched."""
    import json  # noqa: PLC0415
    try:
        items = json.loads(_tmp_list_file().read_text())
    except (OSError, ValueError):
        return
    for p in items:
        if os.path.basename(p).startswith(".laterna-move-"):
            shutil.rmtree(p, ignore_errors=True)
            if os.path.exists(p):
                log.warning("Liegengebliebene Kopie %s nicht gelöscht (NAS nicht erreichbar?)", p)
                continue
            log.info("Liegengebliebene Kopie eines abgebrochenen Verschiebens gelöscht: %s", p)
        _tmp_note(p, False)


def check_progress(cid: str) -> dict:
    with _lock:
        c = _checks.get(cid)
        return {"steps": [dict(x) for x in c["steps"]]} if c else {"steps": []}


def _reporter(cid: str | None):
    """report(key, label, state, detail=None) for the waiting window of the dialog (check_progress)."""
    if not cid:
        return lambda *a, **k: None
    with _lock:
        for k in [k for k, v in _checks.items() if time.time() - v["at"] > 600]:
            del _checks[k]
        _checks[cid] = {"at": time.time(), "steps": []}

    def report(key: str, label: str, state: str, detail: str | None = None) -> None:
        with _lock:
            steps = _checks[cid]["steps"]
            x = next((s for s in steps if s["key"] == key), None)
            if x is None:
                steps.append({"key": key, "label": label, "state": state, "detail": detail})
            else:
                x.update(label=label, state=state, detail=detail)
    return report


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
            if n != 1:
                continue
            for kind, m in (("radarr", "movies"), ("whisparr", "whisparr")):
                rec = (maps.get(m) or {}).get(_norm(os.path.basename(d)))
                if rec:
                    refs.append({"kind": kind, "rec": rec, "old": d})
                    break
        for s in shows:
            rec = (maps.get("series") or {}).get(_norm(os.path.basename(s["folder"].rstrip("/"))))
            if rec:
                refs.append({"kind": "sonarr", "rec": rec, "old": s["folder"].rstrip("/")})
        tracks = db.q("SELECT path FROM items WHERE type = 'track' AND missing = 0 AND path LIKE ? ESCAPE '\\'", (like,))
        seen: set[str] = set()
        for t in tracks:  # music: the artist's folder (at or below the marked one) is what Lidarr knows as its path
            d = os.path.dirname(t["path"])
            while _under(d, src) and d not in seen:
                seen.add(d)
                rec = (maps.get("artists") or {}).get(_norm(os.path.basename(d)))
                if rec:
                    refs.append({"kind": "lidarr", "rec": rec, "old": d})
                    break
                if d == src:
                    break
                d = os.path.dirname(d)
        kinds = ({"movie"} if movies else set()) | ({"show"} if shows else set()) | ({"music"} if tracks else set())
    else:
        d, stem = os.path.dirname(src), Path(src).stem
        try:
            files = sorted(str(p) for p in Path(d).iterdir() if p.is_file() and (str(p) == src or p.name.startswith(stem + ".")))
        except OSError:
            files = [src]
        u = {"mode": "files", "src": src, "files": files or [src], "dest": os.path.join(target, os.path.basename(src))}
        rows = db.q(f"SELECT DISTINCT library_id, type FROM items WHERE path IN ({','.join('?' * len(u['files']))})", tuple(u["files"]))
        libs = {r["library_id"] for r in rows}
        kinds = {"movie" if r["type"] == "movie" else "show" for r in rows if r["type"] in ("movie", "episode")}
        refs = []
    for r in refs:  # where the title's folder lies after the move, seen from Laterna
        r["new"] = os.path.join(target, os.path.relpath(r["old"], os.path.dirname(src)))
    u["refs"], u["libs"], u["kinds"] = refs, sorted(libs), sorted(kinds)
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

def _marker_name() -> str:
    """Name of the probe file. No leading dot: Lidarr's file system API leaves hidden files out (Radarr does not),
    so a hidden marker would never be found there."""
    return f"laterna-probe-{secrets.token_hex(6)}.txt"


def arr_locate(svc: dict, target: str) -> str | None:
    """Path under which a Sonarr/Radarr instance sees Laterna's folder `target` (their containers mount the NAS
    elsewhere: Laterna /mnt/shares/archiv/Filme, Radarr maybe /archiv/Filme). A marker file is put into the target and
    searched for through the service's file system API: its root folders and their parents first, then from "/".
    None = the service does not see the target at all."""
    marker = Path(target) / _marker_name()
    marker.write_text("Laterna: Prüfung, ob Sonarr/Radarr diesen Ordner sehen - wird gleich wieder gelöscht\n")
    try:
        roots = [r.get("path", "").rstrip("/") for r in services.get_json(svc, f"{_api(svc)}/rootfolder") or [] if r.get("path")]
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
                lst = services.get_json(svc, f"{_api(svc)}/filesystem?path={q}&includeFiles=true&allowFoldersWithoutTrailingSlashes=true")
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


def arr_sees(svc: dict, target: str, arr_path: str) -> bool:
    """Does the service see Laterna's folder `target` as `arr_path` (the path the user typed)? Marker file, as above."""
    marker = Path(target) / _marker_name()
    marker.write_text("Laterna: Prüfung, ob Sonarr/Radarr diesen Ordner sehen - wird gleich wieder gelöscht\n")
    try:
        q = urllib.parse.quote(arr_path.rstrip("/") + "/")
        try:
            lst = services.get_json(svc, f"{_api(svc)}/filesystem?path={q}&includeFiles=true&allowFoldersWithoutTrailingSlashes=true")
        except Exception:  # noqa: BLE001
            return False
        return any(f.get("name") == marker.name for f in (lst or {}).get("files") or [])
    finally:
        try:
            marker.unlink()
        except OSError:
            pass


def _arr_suggest(refs: list[dict], target: str) -> str | None:
    """Where the service probably sees `target`: from a title it manages, the prefix its paths differ from Laterna's
    (Radarr /data/nas/Filme/X = Laterna /mnt/shares/nas/Filme/X -> /mnt/shares = /data), applied to the target."""
    for r in refs:
        a = [p for p in (r["rec"].get("path") or "").split("/") if p]
        b = [p for p in (r.get("old") or "").split("/") if p]
        while a and b and a[-1] == b[-1]:
            a.pop()
            b.pop()
        lat, svc = "/" + "/".join(b), "/" + "/".join(a)
        if _under(target, lat):
            return (svc.rstrip("/") + "/" + target[len(lat):].lstrip("/")).rstrip("/") or "/"
    return None


def _is_key_problem(e: Exception) -> bool:
    return getattr(e, "code", None) in (401, 403) or "401" in str(e) or "Unauthorized" in str(e)


def _arr_error(svc: dict, e: Exception) -> str:
    name = svc.get("name")
    if _is_key_problem(e):
        return f"{name} lehnt den API-Key ab – unten den richtigen eintragen"
    return f"{name} antwortet nicht: {e}"


def _arr_root_exists(svc: dict, arr_path: str) -> bool:
    for r in services.get_json(svc, f"{_api(svc)}/rootfolder") or []:
        rp = (r.get("path") or "").rstrip("/")
        if rp and (arr_path == rp or arr_path.startswith(rp + "/")):
            return True
    return False



# ---------------------------------------------------------------- check

def _share_roots() -> list[str]:
    """Mount points of the network shares Laterna knows."""
    from . import shares  # noqa: PLC0415
    try:
        return [str(shares.mount_point(s)).rstrip("/") for s in db.q("SELECT * FROM shares")]
    except Exception:  # noqa: BLE001
        log.exception("Freigaben nicht lesbar")
        return []


def _layout_hint(srcs: list[str], target: str) -> dict | None:
    """Moving from one share to another: the folder below the share that keeps the source's layout, e.g. from
    <nas>/Filme/X into <archiv> -> <archiv>/Filme (created if missing). None if there is nothing to suggest (target is
    already that folder, a folder elsewhere, the same share, or the sources lie in different folders)."""
    roots = _share_roots()

    def root_of(p: str) -> str | None:
        hits = [r for r in roots if _under(p, r)]
        return max(hits, key=len) if hits else None
    troot = root_of(target)
    if not troot or not srcs:
        return None
    rels = set()
    for s in srcs:
        r = root_of(os.path.dirname(s))
        if not r or r == troot:
            return None
        rels.add(os.path.relpath(os.path.dirname(s), r))
    if len(rels) != 1:
        return None
    rel = rels.pop()
    trel = os.path.relpath(target, troot)
    if rel == "." or trel == rel or (trel != "." and not rel.startswith(trel + "/")):
        return None
    sug = os.path.join(troot, rel)
    return {"target": sug, "exists": os.path.isdir(sug), "rel": rel}


def _existing_base(target: str) -> str | None:
    """The nearest folder at or above `target` that exists (None: not even "/")."""
    p = target
    while p and not os.path.isdir(p):
        parent = os.path.dirname(p)
        if parent == p:
            return None
        p = parent
    return p or None


def _plan(paths: list[str], target: str, locate: bool = True, choices: dict | None = None, report=None) -> dict:
    """Everything that would stop the move, before anything is touched. Per entry ok or the reason; overall problems
    (target not writable, too little space) block all. Entries keep their internal plan under "_u".
    A target folder that does not exist yet is created at the start (if the folder above it is writable).
    choices: what to do with a Sonarr/Radarr instance that does not see the target on its own, per service id:
    {"mode": "path", "path": "/data/archiv"} = the user says where it sees the target; {"mode": "skip"} = leave its
    path as it is (the title is no longer monitored there, so it does not download it again)."""
    choices = choices or {}
    rep = report or (lambda *a, **k: None)
    target = (target or "").rstrip("/")
    out: dict = {"target": target, "problems": [], "warnings": [], "units": [], "arr": [], "arr_missing": [], "total": 0,
                 "free": None, "create_target": False, "layout": None}
    try:
        target = _norm_path(target)
    except ValueError:
        out["problems"].append("Kein Zielordner gewählt")
        return _done(out)
    rep("target", "Zielordner, freien Platz und Schreibrechte prüfen", "run")
    base = target if os.path.isdir(target) else _existing_base(target)
    out["target"], out["free"] = target, _free(base) if base else None
    if not base or base in ("/", os.path.sep):
        out["problems"].append(f"Zielordner {target} gibt es nicht (Freigabe eingebunden?)")
        rep("target", "Zielordner, freien Platz und Schreibrechte prüfen", "err", "Zielordner fehlt")
        return _done(out)
    if not _writable(base) or not _probe_write(base):
        out["problems"].append(f"In {base} kann Laterna nicht schreiben – die Freigabe ist wohl „nur lesen“ eingebunden "
                               "(Quellen verwalten › Bearbeiten › Haken bei „nur lesen“ entfernen)")
        rep("target", "Zielordner, freien Platz und Schreibrechte prüfen", "err", "nicht beschreibbar")
        return _done(out)
    rep("target", "Zielordner, freien Platz und Schreibrechte prüfen", "ok", f"{_gb(out['free'])} frei" if out["free"] is not None else None)
    if base != target:
        out["create_target"] = True
        out["warnings"].append(f"Den Ordner {target} gibt es noch nicht – er wird angelegt")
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
    out["layout"] = _layout_hint(srcs, target)
    need_svc: dict[str, dict] = {}
    taken: set[str] = set()
    units_label = f"{len(srcs)} {'Eintrag' if len(srcs) == 1 else 'Einträge'} prüfen (Größe, Titel, wer sie verwaltet)"
    rep("units", units_label, "run")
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
    rep("units", units_label, "ok", _gb(out["total"]))
    kinds = {k for u in out["units"] for k in (u.get("_u") or {}).get("kinds", ())}
    for kind, t in (("movie", "radarr"), ("show", "sonarr"), ("music", "lidarr")):  # titles that Sonarr/Radarr/Lidarr might manage, but none is set up
        if kind in kinds and not services.of_type(t):
            out["arr_missing"].append(t)
    for sid, svc in need_svc.items():
        ch = choices.get(sid) or {}
        mode = ch.get("mode") if ch.get("mode") in ("path", "skip") else "auto"
        info = {"id": sid, "name": svc.get("name"), "type": svc.get("type"), "mode": mode, "path": None, "root_exists": False,
                "error": None, "verified": False, "ask": False, "key_problem": False, "login": None}
        name = svc.get("name")
        if locate and mode != "skip":
            rep(f"login:{sid}", f"{name}: Anmeldung", "run")
            try:
                ver, again = _cached(("login", sid), lambda: (services.get_json(svc, f"{_api(svc)}/system/status") or {}).get("version"))
                info["login"] = True
                rep(f"login:{sid}", f"{name}: Anmeldung", "ok", "ok" + (f" (Version {ver})" if ver else "") + (" · von vorhin" if again else ""))
            except Exception as e:  # noqa: BLE001
                info["login"], info["error"], info["key_problem"] = False, _arr_error(svc, e), _is_key_problem(e)
                rep(f"login:{sid}", f"{name}: Anmeldung", "err", info["error"])
        if mode == "skip":
            rep(f"loc:{sid}", f"{name}: Pfad wird nicht eingetragen", "ok")
            out["warnings"].append(f"{svc.get('name')}: Pfad wird nicht eingetragen – die Titel bleiben dort mit dem alten Pfad "
                                   f"und werden nicht mehr überwacht (sonst lädt {svc.get('name')} sie neu)")
        elif mode == "path":
            p = "/" + (ch.get("path") or "").strip().strip("/")
            info["path"] = p.rstrip("/") or "/"
            if locate and base == target and info["login"]:
                rep(f"loc:{sid}", f"{name}: Pfad {info['path']} prüfen", "run")
                try:
                    info["verified"], again = _cached(("sees", sid, target, info["path"]), lambda: arr_sees(svc, target, info["path"]))
                    info["root_exists"] = _arr_root_exists(svc, info["path"])
                    rep(f"loc:{sid}", f"{name}: Pfad {info['path']} prüfen", "ok",
                        ("sichtbar" if info["verified"] else "derzeit nicht sichtbar") + (" · von vorhin" if again else ""))
                except Exception as e:  # noqa: BLE001
                    info["error"] = str(e)
                    rep(f"loc:{sid}", f"{name}: Pfad {info['path']} prüfen", "err", str(e))
            if not info["verified"]:
                out["warnings"].append(f"{svc.get('name')} sieht {info['path']} derzeit nicht – der Pfad wird trotzdem eingetragen; "
                                       f"{svc.get('name')} findet die Titel erst, wenn das NAS dort in seinem Container eingebunden ist")
        elif locate and info["login"]:
            label = f"{name}: Wo sieht {name} das Ziel? (sucht im Container, kann bis zu einer Minute dauern)"
            rep(f"loc:{sid}", label, "run")
            try:
                found, again = _cached(("loc", sid, base), lambda: arr_locate(svc, base))
                if found and base != target:
                    found = found.rstrip("/") + "/" + os.path.relpath(target, base).replace(os.sep, "/")
                info["path"], info["verified"] = found, bool(found)
                info["root_exists"] = bool(found) and _arr_root_exists(svc, found)
                rep(f"loc:{sid}", f"{name}: Wo sieht {name} das Ziel?", "ok",
                    (f"als {found}" if found else "gar nicht – im Container nicht eingebunden") + (" · von vorhin" if again else ""))
            except Exception as e:  # noqa: BLE001
                info["error"] = _arr_error(svc, e)
                info["key_problem"] = _is_key_problem(e)
                rep(f"loc:{sid}", label, "err", info["error"])
        out["arr"].append(info)
        if mode == "auto" and not info["path"]:
            svc_refs = [r for e in out["units"] for r in (e.get("_u") or {}).get("refs", []) if r["rec"]["_svc"]["id"] == sid]
            info["suggest"] = _arr_suggest(svc_refs, target)
            info["titles"] = sorted({os.path.basename(r["old"]) for r in svc_refs})[:20]
            info["ask"] = True
            why = info["error"] or f"{svc.get('name')} sieht {target} nicht – Entscheidung offen"
            for entry in out["units"]:
                if not entry["problem"] and any(r["rec"]["_svc"]["id"] == sid for r in entry.get("_u", {}).get("refs", [])):
                    entry["problem"], entry["pending"] = why, sid
                    out["total"] -= entry["size"]
        elif mode != "skip" and info["path"] and not info["root_exists"]:
            # no root folder there: Laterna does not add one (the service refuses folders it cannot see, and which folders
            # it gets is the user's call) - the dialog says that it belongs there, otherwise the service warns
            info["root_hint"] = True
    if out["free"] is not None and out["total"] > out["free"] - SPACE_RESERVE:
        out["problems"].append(f"Zu wenig Platz auf dem Ziel: {_gb(out['total'])} nötig, {_gb(out['free'])} frei")
    return _done(out)


def check(paths: list[str], target: str, locate: bool = True, choices: dict | None = None, check_id: str | None = None) -> dict:
    """_plan() without the internal parts (they hold the Sonarr/Radarr records with their API keys).
    check_id: the steps are reported under it while the check runs (check_progress)."""
    out = _plan(paths, target, locate, choices, _reporter(check_id))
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
    n = n or 0
    return f"{n / 1024 ** 4:.1f} TB" if n >= 1024 ** 4 else f"{n / 1024 ** 3:.1f} GB"


# ---------------------------------------------------------------- the job

def cancel() -> None:
    with _lock:
        if _job.get("running"):
            _job["cancel"] = True



def _svc_names(u: dict) -> list[tuple[str, str]]:
    """(id, name) of the Sonarr/Radarr instances that manage titles in a unit, each once."""
    out: list[tuple[str, str]] = []
    for r in u["refs"]:
        s = r["rec"]["_svc"]
        if (s["id"], s.get("name")) not in out:
            out.append((s["id"], s.get("name")))
    return out


def _unit_steps(u: dict, skip: set, verify: set | None = None) -> list[dict]:
    """The steps of one entry, as the progress window lists them. verify: services that must find the files at the
    new place before the original is deleted (those that see the target)."""
    verify = verify or set()
    svcs = _svc_names(u)
    steps = [{"key": "copy", "label": "Kopieren und Größe prüfen"}]
    steps += [{"key": f"set:{sid}", "label": f"{name}: neuen Pfad eintragen"} for sid, name in svcs if sid not in skip]
    steps.append({"key": "switch", "label": "In Laterna umschalten (Gesehen-Status, Bewertungen bleiben)"})
    steps += [{"key": f"verify:{sid}", "label": f"{name}: findet die Dateien am neuen Ort?"} for sid, name in svcs if sid in verify]
    steps += [{"key": f"unmon:{sid}", "label": f"{name}: nicht mehr überwachen (Pfad bleibt alt)"} for sid, name in svcs if sid in skip]
    steps.append({"key": "delete", "label": "Original löschen"})
    steps += [{"key": f"rescan:{sid}", "label": f"{name}: neu einlesen (nicht prüfbar – sieht den Ordner derzeit nicht)"}
              for sid, name in svcs if sid not in skip and sid not in verify]
    for s in steps:
        s.update(state="todo", error=None, detail=None)
    return steps


def start(paths: list[str], target: str, choices: dict | None = None) -> dict:
    with _lock:
        if _job.get("running"):
            raise RuntimeError("Es läuft schon ein Verschieben")
    chk = _plan(paths, target, choices=choices)
    if chk["problems"]:
        raise RuntimeError(" · ".join(chk["problems"]))
    todo = [u for u in chk["units"] if not u["problem"]]
    if not todo:
        raise RuntimeError("Nichts zu verschieben: " + " · ".join(f"{u['title']}: {u['problem']}" for u in chk["units"]))
    skip = {a["id"] for a in chk["arr"] if a["mode"] == "skip"}
    verify = {a["id"] for a in chk["arr"] if a["mode"] != "skip" and a.get("verified")}
    pre = []
    if chk["create_target"]:
        pre.append({"key": "mkdir", "label": f"Zielordner {chk['target']} anlegen"})
    for s in pre:
        s.update(state="todo", error=None, detail=None)
    items = [{"title": u["title"], "dest": u["dest"], "size": u["size"], "copied": 0, "state": "wait", "error": None,
              "steps": _unit_steps(u["_u"], skip, verify)} for u in todo]
    with _lock:
        _job.clear()
        _job.update(running=True, cancel=False, target=chk["target"], total=sum(u["size"] for u in todo), copied=0,
                    current=None, index=None, pre=pre, items=items, done=[],
                    errors=[{"title": u["title"], "error": u["problem"]} for u in chk["units"] if u["problem"]],
                    count=len(todo), started=time.time(), finished=None)
    threading.Thread(target=_run, args=(todo, chk, skip, verify), daemon=True, name="mover").start()
    return status()


def status() -> dict:
    with _lock:
        out = {k: (list(v) if isinstance(v, list) else v) for k, v in _job.items()}
        for k in ("items", "pre"):
            if k in out:
                out[k] = [{**x, "steps": [dict(s) for s in x["steps"]]} if "steps" in x else dict(x) for x in out[k]]
        return out


def _mark(steps: list[dict], key: str, state: str, error: str | None = None, detail: str | None = None) -> None:
    with _lock:
        for s in steps:
            if s["key"] == key:
                s["state"], s["error"], s["detail"] = state, error, detail


def _run(todo: list[dict], chk: dict, skip: set | None = None, verify: set | None = None) -> None:
    skip, verify = skip or set(), verify or set()
    arr_paths = {a["id"]: a.get("path") for a in chk["arr"] if a["id"] not in skip}
    pre = _job.get("pre") or []
    try:
        if chk.get("create_target"):
            _mark(pre, "mkdir", "run")
            try:
                os.makedirs(chk["target"], exist_ok=True)
                _mark(pre, "mkdir", "ok")
            except OSError as e:
                _mark(pre, "mkdir", "err", str(e))
                with _lock:
                    _job["errors"] += [{"title": entry["title"], "error": f"Zielordner nicht angelegt: {e}"} for entry in todo]
                return
        for i, entry in enumerate(todo):
            item = _job["items"][i]
            if _job.get("cancel"):
                with _lock:
                    item["state"] = "skip"
                continue
            with _lock:
                _job["current"], _job["index"], item["state"] = entry["title"], i, "run"
            step = lambda key, state, error=None, detail=None, it=item: _mark(it["steps"], key, state, error, detail)  # noqa: E731
            try:
                move_unit(entry["_u"], chk["target"], arr_paths, skip, step, verify)
                with _lock:
                    item["state"] = "ok"
                    _job["done"].append({"title": entry["title"], "dest": entry["dest"]})
            except _Cancelled:
                with _lock:
                    item.update(state="err", error="abgebrochen – Original unverändert")
                    _job["errors"].append({"title": entry["title"], "error": "abgebrochen – Original unverändert"})
                _fail_running(item)
            except Exception as e:  # noqa: BLE001
                log.exception("Verschieben von %s fehlgeschlagen", entry["src"])
                with _lock:
                    item.update(state="err", error=str(e))
                    _job["errors"].append({"title": entry["title"], "error": str(e)})
                _fail_running(item)
        arr.invalidate()
    finally:
        with _lock:
            _job.update(running=False, current=None, finished=time.time())
            rescan = _job.pop("rescan", False)
        if rescan:  # the scan stopped for switching over starts again
            from . import scanner  # noqa: PLC0415
            scanner.scan_async()


def _fail_running(item: dict) -> None:
    with _lock:
        for s in item["steps"]:
            if s["state"] == "run":
                s["state"] = "err"


class _Cancelled(Exception):
    pass


def _progress(n: int) -> None:
    with _lock:
        _job["copied"] = _job.get("copied", 0) + n
        i = _job.get("index")
        if i is not None and _job.get("items"):
            _job["items"][i]["copied"] += n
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


def _no_step(key: str, state: str, error: str | None = None, detail: str | None = None) -> None:
    pass


def move_unit(u: dict, target: str, arr_paths: dict, skip: set | None = None, step=_no_step, verify: set | None = None) -> None:
    """Copy, check, tell Sonarr/Radarr, switch over, delete the original - see the module text.
    skip: Sonarr/Radarr instances whose path is not to be changed (their titles are no longer monitored instead).
    step(key, state[, error]): reports the steps of _unit_steps() as they run."""
    from . import scanner  # noqa: PLC0415  (scanner imports a lot)
    skip, verify = skip or set(), verify or set()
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
    _tmp_note(tmp, True)
    if u["mode"] == "dir":
        for dp, dn, _fn in os.walk(u["src"]):  # empty folders (e.g. "Extras") too
            for d in dn:
                os.makedirs(os.path.join(tmp, os.path.relpath(os.path.join(dp, d), u["src"])), exist_ok=True)
    changed: list[tuple[dict, str]] = []  # Sonarr/Radarr entries already pointed to the target, with their old path
    moved: list[tuple[str, str]] = []  # (original, copy at the target) already switched over in Laterna
    refs = [r for r in u["refs"] if r["rec"]["_svc"]["id"] not in skip]
    try:
        step("copy", "run")
        for s, d in pairs:
            _copy_file(s, d)
        step("copy", "ok")
        for r in refs:
            sid = r["rec"]["_svc"]["id"]
            step(f"set:{sid}", "run")
            arr_target = arr_paths.get(sid)
            if not arr_target:
                raise RuntimeError(f"{r['rec']['_svc'].get('name')} sieht das Ziel nicht")
            new = arr_target.rstrip("/") + "/" + os.path.relpath(r["new"], target).replace(os.sep, "/")
            changed.append((r, _arr_set_path((r["kind"], r["rec"]), new)))
        for sid, _name in _svc_names({"refs": refs}):
            step(f"set:{sid}", "ok")
        step("switch", "run")
        if not scanner._scan_lock.acquire(timeout=3):  # a scan is running: stop it briefly instead of waiting for its end
            if scanner.cancel_scan():
                with _lock:
                    _job["rescan"] = True
            step("switch", "run", None, "ein Suchlauf läuft – er wird kurz angehalten und danach neu gestartet")
            if not scanner._scan_lock.acquire(timeout=300):
                raise RuntimeError("Der Suchlauf hält nicht an – unter „Scannen & Aktualisieren“ abbrechen und erneut verschieben")
            step("switch", "run")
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
        _tmp_note(tmp, False)
        step("switch", "ok")
        # Sonarr/Radarr/… that see the target must find the files there before the original goes - else all back
        for sid, name in _svc_names({"refs": refs}):
            if sid not in verify:
                continue
            step(f"verify:{sid}", "run")
            for r in [r for r in refs if r["rec"]["_svc"]["id"] == sid]:
                new = arr_paths[sid].rstrip("/") + "/" + os.path.relpath(r["new"], target).replace(os.sep, "/")
                ok, why = _arr_confirm(r["kind"], r["rec"], new)
                if not ok:
                    step(f"verify:{sid}", "err", why)
                    raise RuntimeError(f"{name} {why} – alles zurückgesetzt, das Original bleibt")
                step(f"verify:{sid}", "run", None, why)
            step(f"verify:{sid}", "ok", None, why)
    except BaseException:
        shutil.rmtree(tmp, ignore_errors=True)
        if not os.path.exists(tmp):
            _tmp_note(tmp, False)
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
                _arr_rescan((r["kind"], r["rec"]))  # finds the files at the old place again
            except Exception:  # noqa: BLE001
                log.exception("Pfad in %s nicht zurückgesetzt", r["rec"]["_svc"].get("name"))
        raise
    # switched over: Sonarr/Radarr that keep the old path must not download the titles again
    for r in u["refs"]:
        sid = r["rec"]["_svc"]["id"]
        if sid in skip:
            step(f"unmon:{sid}", "run")
            try:
                _arr_unmonitor((r["kind"], r["rec"]))
                step(f"unmon:{sid}", "ok")
            except Exception as e:  # noqa: BLE001
                log.warning("%s: Überwachung nicht beendet: %s", r["rec"]["_svc"].get("name"), e)
                step(f"unmon:{sid}", "err", str(e))
    # now the original can go
    step("delete", "run")
    try:
        if u["mode"] == "dir":
            shutil.rmtree(u["src"])
        else:
            for f in u["files"]:
                os.unlink(f)
        step("delete", "ok")
    except OSError as e:
        log.warning("%s: Original nicht vollständig gelöscht: %s", u["src"], e)
        step("delete", "err", f"nicht vollständig gelöscht: {e}")
    unchecked = [r for r in refs if r["rec"]["_svc"]["id"] not in verify]  # those that could not check: read in anyway
    for sid, _name in _svc_names({"refs": unchecked}):
        step(f"rescan:{sid}", "run")
    for r in unchecked:
        _arr_rescan((r["kind"], r["rec"]))
    for sid, _name in _svc_names({"refs": unchecked}):
        step(f"rescan:{sid}", "ok")
    log.info("Verschoben: %s -> %s", u["src"], u["dest"])


# what each kind of service calls its titles, how it reads one in again, and what it counts of the files
ARR_KINDS = {
    "radarr": {"ep": "movie", "cmd": ("RescanMovie", "movieId"), "count": None},
    "whisparr": {"ep": "movie", "cmd": ("RescanMovie", "movieId"), "count": None},
    "sonarr": {"ep": "series", "cmd": ("RescanSeries", "seriesId"), "count": "episodeFileCount"},
    "lidarr": {"ep": "artist", "cmd": ("RefreshArtist", "artistId"), "count": "trackFileCount"},
}
ARR_CONFIRM_WAIT = 180  # seconds a service may take to read a title in again


def _api(svc: dict) -> str:
    return "/api/v1" if svc.get("type") == "lidarr" else "/api/v3"


def _arr_record(kind: str, rec: dict) -> tuple[dict, str]:
    svc = rec["_svc"]
    url = f"{_api(svc)}/{ARR_KINDS[kind]['ep']}/{rec['id']}"
    return services.get_json(svc, url), url


def _arr_unmonitor(arr_ref: tuple) -> None:
    """The title stays in the service with its old path, but is no longer monitored (it would be missing there)."""
    kind, rec = arr_ref
    full, url = _arr_record(kind, rec)
    full["monitored"] = False
    services.send_json(rec["_svc"], "PUT", f"{url}?moveFiles=false", full)


def _arr_set_path(arr_ref: tuple, new_path: str) -> str:
    """Set a title's path in Sonarr/Radarr/Whisparr/Lidarr without letting them move files; returns the old path."""
    kind, rec = arr_ref
    full, url = _arr_record(kind, rec)
    old = full.get("path")
    full["path"] = new_path
    services.send_json(rec["_svc"], "PUT", f"{url}?moveFiles=false", full)
    return old


def _arr_command(kind: str, rec: dict) -> dict | None:
    name, field = ARR_KINDS[kind]["cmd"]
    return services.send_json(rec["_svc"], "POST", f"{_api(rec['_svc'])}/command", {"name": name, field: rec["id"]})


def _arr_rescan(arr_ref: tuple) -> None:
    kind, rec = arr_ref
    try:
        _arr_command(kind, rec)
    except RuntimeError as e:
        log.warning("Neu einlesen in %s nicht angestoßen: %s", rec["_svc"].get("name"), e)


def _arr_confirm(kind: str, rec: dict, new_path: str) -> tuple[bool, str]:
    """Has the service read the title in at its new path and found its files there? (ok, what it found / why not)"""
    svc = rec["_svc"]
    try:
        cmd = _arr_command(kind, rec) or {}
        end = time.time() + ARR_CONFIRM_WAIT
        while cmd.get("id") and time.time() < end:
            st = services.get_json(svc, f"{_api(svc)}/command/{cmd['id']}") or {}
            if st.get("status") in ("completed", "failed", "aborted", "cancelled", "orphaned"):
                break
            time.sleep(2)
        else:
            if cmd.get("id"):
                return False, "liest den Titel nicht rechtzeitig neu ein"
        full, _url = _arr_record(kind, rec)
    except Exception as e:  # noqa: BLE001
        return False, f"antwortet nicht ({e})"
    if (full.get("path") or "").rstrip("/") != new_path.rstrip("/"):
        return False, f"führt den Titel unter {full.get('path')} statt {new_path}"
    key = ARR_KINDS[kind]["count"]
    if key is None:  # a film: its one file
        if not full.get("hasFile"):
            return False, "findet die Datei am neuen Ort nicht"
        p = (full.get("movieFile") or {}).get("path")
        if p and not p.startswith(new_path.rstrip("/") + "/"):
            return False, f"führt die Datei noch unter {p}"
        return True, "Datei gefunden"
    before = (rec.get("statistics") or {}).get(key) or 0
    now = (full.get("statistics") or {}).get(key) or 0
    if now < before:
        return False, f"findet am neuen Ort nur {now} von {before} Dateien"
    return True, f"{now} Dateien gefunden"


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
