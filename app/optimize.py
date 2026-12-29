"""Optimierte Versionen: background conversion of media into a browser-friendly MP4 (H.264/AAC, faststart).
Played by direct play instead of live transcoding. Files live in <config>/optimized/<item_id>-<profile>.mp4."""
import logging
import os
import re
import subprocess
import threading
import time
from pathlib import Path

from . import config, db, events

log = logging.getLogger("laterna.optimize")


def _is_offline(profile: str | None) -> bool:
    return profile in OFFLINE_PROFILES


def offline_dir_set() -> bool:
    """A folder of its own for the offline copies (setting 'offline_dir'); empty = they go to optimize_dir like before."""
    from . import serverconf
    return bool((serverconf.get("offline_dir") or "").strip())


def out_dir(profile: str | None = None) -> Path:
    """Where the optimised files go: setting 'optimize_dir' (e.g. a mounted NAS share), default <config>/optimized.
    Offline copies (phone/tablet app) go to 'offline_dir' when that is set; all other profiles never do."""
    from . import serverconf
    if _is_offline(profile) and offline_dir_set():
        return Path(serverconf.get("offline_dir").strip())
    p = (serverconf.get("optimize_dir") or "").strip()
    return Path(p) if p else config.CONFIG_DIR / "optimized"


def all_out_dirs() -> list[Path]:
    """Every folder conversions write to (for creating them and cleaning up .part leftovers)."""
    dirs = [out_dir()]
    if offline_dir_set() and out_dir(OFFLINE_PROFILES[0]) != dirs[0]:
        dirs.append(out_dir(OFFLINE_PROFILES[0]))
    return dirs


def free_gb(path: Path | None = None) -> float:
    p = path or out_dir()
    while not p.exists() and p.parent != p:
        p = p.parent
    try:
        st = os.statvfs(p)
        return st.f_bavail * st.f_frsize / 2 ** 30
    except OSError:
        return 0.0


def min_free_gb(profile: str | None = None) -> float:
    """Minimum free space for the profile's folder; offline copies in their own folder: 'offline_min_free_gb' (0 = same value)."""
    from . import serverconf
    if _is_offline(profile) and offline_dir_set() and serverconf.get("offline_min_free_gb") > 0:
        return float(max(1, serverconf.get("offline_min_free_gb")))
    return float(max(1, serverconf.get("optimize_min_free_gb")))


def space_status(profile: str | None = None) -> dict:
    """Free space on the drive the profile writes to and whether conversions may run (the brake that keeps the disk
    from filling up). A full offline folder does not stop the other conversions, and the other way round."""
    d = out_dir(profile)
    free, need = free_gb(d), min_free_gb(profile)
    return {"dir": str(d), "free_gb": round(free, 1), "min_free_gb": need, "ok": free >= need}


_last_space_warn: dict[str, float] = {}


def space_ok(profile: str | None = None) -> bool:
    st = space_status(profile)
    if not st["ok"] and time.time() - _last_space_warn.get(st["dir"], 0) > 3600:
        _last_space_warn[st["dir"]] = time.time()
        what = "Offline-Kopien" if _is_offline(profile) and offline_dir_set() else "Optimierung"
        log.warning("%s pausiert: nur %.1f GB frei auf %s (Mindestwert %s GB)", what, st["free_gb"], st["dir"], st["min_free_gb"])
        events.record("error", f"{what} pausiert: nur {st['free_gb']} GB frei auf {st['dir']} (Mindestwert {st['min_free_gb']} GB)")
    return st["ok"]
PROFILES = {  # name: (label, max height, crf)
    "mobile": ("Mobil (720p)", 720, 23),
    "tv": ("TV (1080p)", 1080, 21),
    "original": ("Originalauflösung", None, 20),
    # "Offline verfügbar" in the phone/tablet app: all audio tracks (preferred language first), deleted offline_keep_seconds() after the last download
    "offline720": ("Offline (720p)", 720, 23),
    "offline1080": ("Offline (1080p)", 1080, 21),
}
OFFLINE_PROFILES = ("offline720", "offline1080")
def offline_keep_seconds() -> int:
    """How long an offline copy stays on the server after the last download by a device (checked hourly);
    0 = for good. Set by the admin under Offline & Downloads (days)."""
    from . import serverconf
    return serverconf.get("offline_keep_days") * 86400


_wake = threading.Event()
_wake_fast = threading.Event()  # Überholspur (siehe start_worker)
_procs: dict[int, subprocess.Popen] = {}


def start_worker() -> None:
    for d in all_out_dirs():
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            log.warning("Ordner für %s nicht anlegbar (%s): %s", "optimierte Versionen" if d == out_dir() else "Offline-Kopien", d, e)
    db.ex("UPDATE optimized SET status = 'queued', progress = 0 WHERE status = 'running'")  # interrupted by a restart
    cleanup_missing()
    from . import serverconf
    for i in range(max(1, serverconf.get("max_background"))):
        threading.Thread(target=_loop, daemon=True, name=f"laterna-optimize-{i}").start()
    # Überholspur: Offline-Kopien ohne Neukodierung des Bildes (nur umpacken, dauert Sekunden bis wenige Minuten)
    # warten nicht hinter einer stundenlangen Umwandlung
    threading.Thread(target=_loop, args=(True,), daemon=True, name="laterna-optimize-fast").start()


def cleanup_missing() -> int:
    """Forget finished versions whose file is gone (deleted by hand, share not mounted) and stale .part leftovers."""
    n = 0
    for r in db.q("SELECT id, path FROM optimized WHERE status = 'done'"):
        if not r["path"] or not os.path.exists(r["path"]):
            db.ex("DELETE FROM optimized WHERE id = ?", (r["id"],))
            n += 1
    for d in all_out_dirs():
        try:
            for f in d.glob("*.part.mp4"):
                if f.stat().st_mtime < time.time() - 3600 and not any(p.poll() is None for p in _procs.values()):
                    f.unlink(missing_ok=True)
        except OSError:
            pass
    if n:
        log.info("%d optimierte Versionen ohne Datei aus der Liste entfernt", n)
    return n


def enqueue(item_id: int, profile: str) -> int:
    if profile not in PROFILES:
        raise ValueError("Unbekanntes Profil")
    item = db.q1("SELECT id, path, type FROM items WHERE id = ?", (item_id,))
    if not item or not item["path"] or item["type"] not in ("movie", "episode", "video"):
        raise ValueError("Nur Filme, Episoden und Videos lassen sich optimieren")
    if profile in OFFLINE_PROFILES and offer_original(item_id, profile):
        return db.q1("SELECT id FROM optimized WHERE item_id = ? AND profile = ?", (item_id, profile))["id"]
    db.ex("""INSERT INTO optimized(item_id, profile, status, created_at) VALUES(?,?, 'queued', ?)
             ON CONFLICT(item_id, profile) DO UPDATE SET status = 'queued', progress = 0, error = NULL""", (item_id, profile, db.now()))
    _wake.set()
    _wake_fast.set()
    return db.q1("SELECT id FROM optimized WHERE item_id = ? AND profile = ?", (item_id, profile))["id"]


def retry(opt_ids: list[int]) -> int:
    """Failed conversions back into the queue ("Nochmal"); anything that is not failed stays as it is. Returns how many."""
    n = 0
    for i in opt_ids[:5000]:
        n += 1 if db.q1("SELECT 1 FROM optimized WHERE id = ? AND status = 'error'", (int(i),)) else 0
        db.ex("UPDATE optimized SET status = 'queued', progress = 0, error = NULL WHERE id = ? AND status = 'error'", (int(i),))
    if n:
        _wake.set()
        _wake_fast.set()
    return n


def auto_enqueue(profile: str = "tv", dry: bool = False) -> int:
    """Like the big streaming services: every file a device could not play directly gets an optimised version
    made in advance. Runs in the nightly maintenance for libraries with 'Automatisch optimieren' switched on."""
    from . import ffmpeg, scanner
    n = 0
    if not dry and not space_ok():
        return 0
    for lib in db.q("SELECT * FROM libraries WHERE type IN ('movie','tv','mixed','other')"):
        if not scanner.library_options(lib)["auto_optimize"]:
            continue
        for it in db.q("""SELECT i.* FROM items i WHERE i.library_id = ? AND i.type IN ('movie','episode','video') AND i.missing = 0
                          AND i.path IS NOT NULL AND i.media_info IS NOT NULL AND i.media_info != '{}'
                          AND NOT EXISTS (SELECT 1 FROM optimized o WHERE o.item_id = i.id)""", (lib["id"],)):
            if ffmpeg.can_direct_play(it, db.item_media_info(it), None):
                continue
            if not dry:
                enqueue(it["id"], profile)
            n += 1
    return n


def remove(opt_id: int) -> None:
    row = db.q1("SELECT * FROM optimized WHERE id = ?", (opt_id,))
    if not row:
        return
    p = _procs.get(opt_id)
    if p and p.poll() is None:
        p.kill()
    # „Original direkt“: der Eintrag zeigt auf die Datei der Mediathek - die wird nie gelöscht, nur der Eintrag
    own = not row["direct"] and not db.q1("SELECT 1 FROM items WHERE path = ?", (row["path"],))
    if own and row["path"] and os.path.exists(row["path"]):
        os.remove(row["path"])
    db.ex("DELETE FROM optimized WHERE id = ?", (opt_id,))


def cleanup_offline() -> int:
    """Offline copies only exist to be downloaded by the app: drop them the set number of days after the last download."""
    n = 0
    keep = offline_keep_seconds()
    if not keep:  # 0 days: the admin keeps them for good
        return 0
    cut = db.now() - keep
    for r in db.q(f"SELECT id FROM optimized WHERE profile IN ({','.join('?' * len(OFFLINE_PROFILES))}) AND status IN ('done','error') AND keep = 0 "
                  "AND COALESCE(finished_at, created_at) < ?", (*OFFLINE_PROFILES, cut)):
        remove(r["id"])
        n += 1
    return n


# ---------------------------------------------------------------- moving existing files after a folder change
# After the folder for optimised versions or offline copies was changed, the files made before stay where they are
# (their path is stored per file). The admin can move them into the current folder: one file after the other, copied
# under a .part name, renamed, then the stored path is switched and only after that the old file goes. A device
# reading the old file at that moment keeps reading it (an open file survives its deletion), the next request
# already gets the new one.

_move = {"running": False, "total": 0, "done": 0, "failed": 0, "bytes": 0, "current": "", "error": "", "finished_at": 0, "group": ""}
_move_lock = threading.Lock()
GROUPS = ("offline", "optimized")


def _in_dir(path: str, d: Path) -> bool:
    try:
        return os.path.dirname(os.path.abspath(path)) == os.path.abspath(str(d))
    except (TypeError, ValueError):
        return False


def files_elsewhere(group: str | None = None) -> list[dict]:
    """Finished files (offline copies, optimised versions or both) that are not in the folder new ones of their kind
    go to (and whose file is there). Each row carries its target folder."""
    ph = ",".join("?" * len(OFFLINE_PROFILES))
    cond = {"offline": f" AND o.profile IN ({ph})", "optimized": f" AND o.profile NOT IN ({ph})"}.get(group or "", "")
    rows = db.q(f"""SELECT o.id, o.item_id, o.profile, o.path, o.size, i.title FROM optimized o JOIN items i ON i.id = o.item_id
                    WHERE o.status = 'done' AND o.direct = 0{cond}""", OFFLINE_PROFILES if cond else ())
    out = []
    for r in rows:
        target = out_dir(r["profile"])
        if r["path"] and not _in_dir(r["path"], target) and os.path.exists(r["path"]):
            out.append({**r, "target": target})
    return out


def offline_elsewhere() -> list[dict]:
    return files_elsewhere("offline")


def move_status() -> dict:
    """Per group: how many files lie outside the current folder, how big, where they would go - and the running move."""
    out = {**_move}
    for g in GROUPS:
        rest = files_elsewhere(g)
        out[g] = {"elsewhere": len(rest), "elsewhere_size": sum(r["size"] or 0 for r in rest),
                  "target": str(out_dir(OFFLINE_PROFILES[0] if g == "offline" else None))}
    return out


def move_offline_status() -> dict:
    """The offline view's shape (elsewhere/elsewhere_size/target at the top)."""
    st = move_status()
    return {**{k: v for k, v in st.items() if k not in GROUPS}, **st["offline"]}


def move_start(group: str | None = None) -> dict:
    """Start moving (runs in a thread); group None = both. Raises ValueError (German) when it cannot start."""
    what = {"offline": "Offline-Kopien", "optimized": "optimierten Versionen"}.get(group or "", "Dateien")
    with _move_lock:
        if _move["running"]:
            raise ValueError("Es werden bereits Dateien verschoben – bitte warten, bis das fertig ist")
        rows = files_elsewhere(group)
        if not rows:
            raise ValueError(f"Alle {what} liegen schon im aktuellen Ordner")
        need: dict[str, float] = {}
        for r in rows:
            t = r["target"]
            try:
                t.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                raise ValueError(f"Ordner nicht anlegbar: {t} ({e.strerror or e})")
            # files on the same drive only get renamed and need no room; for the others the brake must still hold afterwards
            if not _same_drive(r["path"], t):
                need[str(t)] = need.get(str(t), 0) + (r["size"] or 0) / 2 ** 30
        for t, gb in need.items():
            prof = OFFLINE_PROFILES[0] if any(r["profile"] in OFFLINE_PROFILES and str(r["target"]) == t for r in rows) else None
            free, keep = free_gb(Path(t)), min_free_gb(prof)
            if free - gb < keep:
                raise ValueError(f"Zu wenig Platz in {t}: {gb:.1f} GB nötig, {free:.1f} GB frei, Mindestwert {keep:g} GB muss frei bleiben")
        _move.update(running=True, total=len(rows), done=0, failed=0, bytes=0, current="", error="", finished_at=0, group=group or "")
    threading.Thread(target=_move_all, args=(rows, what), daemon=True, name="laterna-files-move").start()
    return move_status()


def move_offline_start() -> dict:
    move_start("offline")
    return move_offline_status()


def _same_drive(path: str, target: Path) -> bool:
    try:
        return os.stat(path).st_dev == os.stat(target).st_dev
    except OSError:
        return False


def _move_one(r: dict, target: Path) -> None:
    import shutil
    old = r["path"]
    new = target / os.path.basename(old)
    tmp = new.with_name(new.stem + ".move.part.mp4")  # *.part.mp4: cleaned up like an interrupted conversion
    tmp.unlink(missing_ok=True)
    linked = False
    if _same_drive(old, target):  # same drive: a second name for the file, nothing to copy; the old name stays readable
        try:
            os.link(old, tmp)
            linked = True
        except OSError:
            pass
    if not linked:
        shutil.copyfile(old, tmp)
        if os.path.getsize(tmp) != os.path.getsize(old):
            tmp.unlink(missing_ok=True)
            raise OSError("Kopie unvollständig")
    os.replace(tmp, new)
    # deleted (or made again) by someone in the meantime: do not bring it back
    if not db.q1("SELECT 1 FROM optimized WHERE id = ? AND path = ? AND status = 'done'", (r["id"], old)):
        if not db.q1("SELECT 1 FROM optimized WHERE path = ?", (str(new),)):
            new.unlink(missing_ok=True)
        return
    db.ex("UPDATE optimized SET path = ? WHERE id = ? AND path = ?", (str(new), r["id"], old))
    if os.path.exists(old):
        try:
            os.remove(old)
        except OSError as e:  # e.g. a share that refuses to delete a file still being read: the copy works anyway
            log.warning("Alte Datei nicht löschbar (%s): %s", old, e)


def _move_all(rows: list[dict], what: str = "Dateien") -> None:
    events.record("convert", f"{what} verschieben: {len(rows)} in den neuen Ordner")
    try:
        for r in rows:
            target = r["target"]
            _move["current"] = r["title"] or os.path.basename(r["path"])
            prof = OFFLINE_PROFILES[0] if r["profile"] in OFFLINE_PROFILES else None
            if not _same_drive(r["path"], target) and free_gb(target) - (r["size"] or 0) / 2 ** 30 < min_free_gb(prof):
                _move["error"] = f"Abgebrochen: zu wenig Platz in {target}"
                break
            try:
                _move_one(r, target)
                _move["done"] += 1
                _move["bytes"] += r["size"] or 0
            except OSError as e:
                _move["failed"] += 1
                _move["error"] = f"{_move['current']}: {e.strerror or e}"
                log.warning("Datei nicht verschoben (%s): %s", r["path"], e)
    finally:
        _move.update(running=False, current="", finished_at=int(time.time()))
        msg = f"{what} verschoben: {_move['done']} von {_move['total']}" + (f", {_move['failed']} fehlgeschlagen" if _move["failed"] else "")
        log.info(msg)
        events.record("error" if _move["failed"] or _move["error"] else "convert", msg + (f" – {_move['error']}" if _move["error"] else ""))


def best_for(item_id: int) -> dict | None:
    rows = db.q(f"SELECT * FROM optimized WHERE item_id = ? AND status = 'done' AND profile NOT IN ({','.join('?' * len(OFFLINE_PROFILES))})",
                (item_id, *OFFLINE_PROFILES))
    rows = [r for r in rows if r["path"] and os.path.exists(r["path"])]
    order = {"original": 0, "tv": 1, "mobile": 2}
    return sorted(rows, key=lambda r: order.get(r["profile"], 9))[0] if rows else None


def _claim_fast() -> dict | None:
    """Nächste wartende Offline-Kopie, deren Bild nicht neu kodiert werden muss (siehe offline_plan)."""
    with _claim_lock:
        if not space_ok(OFFLINE_PROFILES[0]):
            return None
        ph = ",".join("?" * len(OFFLINE_PROFILES))
        for row in db.q(f"SELECT * FROM optimized WHERE status = 'queued' AND profile IN ({ph}) ORDER BY created_at LIMIT 300", OFFLINE_PROFILES):
            item = db.q1("SELECT id, path, media_info FROM items WHERE id = ?", (row["item_id"],))
            if item and offline_plan(item, row["profile"])["fast"]:
                db.ex("UPDATE optimized SET status = 'running', progress = 0 WHERE id = ?", (row["id"],))
                return row
        return None


def _claim() -> dict | None:
    with _claim_lock:
        # the brake: queued items simply wait until there is room again - per target folder, so a full offline
        # folder does not hold up the other conversions (and the other way round)
        ph = ",".join("?" * len(OFFLINE_PROFILES))
        row = None
        if not offline_dir_set():
            row = db.q1("SELECT * FROM optimized WHERE status = 'queued' ORDER BY created_at LIMIT 1")
            if row and not space_ok():
                return None
        else:
            cond = []
            if space_ok():
                cond.append(f"profile NOT IN ({ph})")
            if space_ok(OFFLINE_PROFILES[0]):
                cond.append(f"profile IN ({ph})")
            if cond:
                params = [p for c in cond for p in OFFLINE_PROFILES]
                row = db.q1(f"SELECT * FROM optimized WHERE status = 'queued' AND ({' OR '.join(cond)}) ORDER BY created_at LIMIT 1", params)
        if row:
            db.ex("UPDATE optimized SET status = 'running', progress = 0 WHERE id = ?", (row["id"],))
        return row


_claim_lock = threading.Lock()


_last_offline_cleanup = 0.0


def _loop(fast: bool = False) -> None:
    global _last_offline_cleanup
    while True:
        if fast:
            row = _claim_fast()
            if not row:
                _wake_fast.wait(30)
                _wake_fast.clear()
                continue
            try:
                _convert(row)
            except Exception as e:  # noqa: BLE001
                log.exception("Offline-Kopie (umpacken) fehlgeschlagen")
                db.ex("UPDATE optimized SET status = 'error', error = ? WHERE id = ?", (str(e)[:300], row["id"]))
            continue
        if time.time() - _last_offline_cleanup > 3600:  # offline copies only need to live until the device has them
            _last_offline_cleanup = time.time()
            try:
                n = cleanup_offline()
                if n:
                    log.info("%d Offline-Kopien nach dem Herunterladen entfernt", n)
            except Exception:  # noqa: BLE001
                log.exception("Aufräumen der Offline-Kopien fehlgeschlagen")
        row = _claim()
        if not row:
            _wake.wait(30)
            _wake.clear()
            continue
        try:
            _convert(row)
        except Exception as e:  # noqa: BLE001
            log.exception("Optimierung fehlgeschlagen")
            db.ex("UPDATE optimized SET status = 'error', error = ? WHERE id = ?", (str(e)[:300], row["id"]))


def _reusable_video(item_id: int, src_h: int, max_h: int | None) -> str | None:
    """Eine fertige optimierte Version („Mobil“, „TV“, „Originalauflösung“) mit genau der Bildhöhe, die die
    Offline-Kopie bekäme: ihr Bild (H.264, 8 Bit) wird übernommen statt das Original noch einmal zu kodieren."""
    if not src_h:
        return None
    want = min(src_h, max_h or src_h)
    best = None
    for r in db.q("SELECT profile, path FROM optimized WHERE item_id = ? AND status = 'done'", (item_id,)):
        p = PROFILES.get(r["profile"])
        if not p or r["profile"] in OFFLINE_PROFILES or not r["path"] or not os.path.exists(r["path"]):
            continue
        if min(src_h, p[1] or src_h) == want and (best is None or p[2] < best[0]):  # bei gleicher Höhe die bessere Qualität
            best = (p[2], r["path"])
    return best[1] if best else None


DIRECT_CONTAINERS = ("mov", "mp4", "m4v", "matroska")  # ffprobe format_name, z. B. "mov,mp4,m4a,3gp,3g2,mj2" / "matroska,webm"
DIRECT_AUDIO = ("aac", "mp3")


def direct_ok(item: dict, profile: str) -> bool:
    """Offline ohne eigene Kopie: das Original spielt die App schon so ab und ist nicht größer als die gewählte
    Qualität (8-Bit-H.264/HEVC ohne HDR, MP4 oder MKV, nur AAC/MP3-Ton, die bevorzugte Sprache als erste Tonspur).
    Dann lädt das Gerät die Originaldatei - umgewandelt wird nur, wenn am Server eine bessere Version liegt (z. B. 4K
    für 1080p) oder Bild/Ton nicht passen (AC3/DTS, 10 Bit, HDR)."""
    from . import serverconf
    if profile not in OFFLINE_PROFILES or not item or not item.get("path"):
        return False
    _, max_h, _ = PROFILES[profile]
    media = db.item_media_info(item)
    fmt = (item.get("container") or media.get("container") or "").lower()
    if not any(c in fmt.split(",") for c in DIRECT_CONTAINERS):
        return False
    streams = media.get("streams", [])
    vids = [x for x in streams if x["type"] == "video" and x.get("codec") not in ("mjpeg", "png")]
    auds = [x for x in streams if x["type"] == "audio"]
    if len(vids) != 1 or not auds:
        return False
    v = vids[0]
    if v.get("codec") not in ("h264", "hevc") or v.get("bit_depth") not in (None, "8") or "10" in (v.get("pix_fmt") or "") \
            or v.get("hdr") or v.get("dovi") or not v.get("height") or v["height"] > max_h:
        return False
    if any(a.get("codec") not in DIRECT_AUDIO or (a.get("channels") or 2) > 6 for a in auds):
        return False
    if len(auds) > 1:  # der Player beginnt mit der ersten Tonspur: die bevorzugte Sprache muss vorne stehen
        pref = (serverconf.get("default_audio_lang") or "ger").lower()
        if (auds[0].get("language") or "").lower() not in {pref, pref[:2], "deu" if pref == "ger" else pref}:
            return False
    return True


def offer_original(item_id: int, profile: str) -> bool:
    """Passt das Original (direct_ok), wird es als fertige Offline-„Kopie“ eingetragen (direct = 1, path = Original)."""
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item or item["missing"] or not direct_ok(dict(item), profile) or not os.path.exists(item["path"]):
        return False
    size = item["size"] or os.path.getsize(item["path"])
    db.ex("""INSERT INTO optimized(item_id, profile, status, progress, path, size, created_at, finished_at, direct)
             VALUES(?,?, 'done', 100, ?, ?, ?, ?, 1)
             ON CONFLICT(item_id, profile) DO UPDATE SET status = 'done', progress = 100, error = NULL, path = excluded.path,
             size = excluded.size, finished_at = excluded.finished_at, direct = 1""",
          (item_id, profile, item["path"], size, db.now(), db.now()))
    return True


def offline_plan(item: dict, profile: str) -> dict:
    """Offline copy: every audio track as stereo AAC, the preferred language first and marked default (the app's player
    can switch tracks). The picture is never encoded again when it can be avoided:
    - phones play the original picture anyway (8-bit H.264/HEVC within the size): copied untouched,
    - otherwise a finished optimised version of the same height exists: its picture is taken (second input),
    which turns an hour of encoding into a minute of copying ("fast"). Audio tracks that are already stereo AAC are
    copied as well. Returns {"video", "audio", "video_input" (path or None), "fast"}."""
    from . import serverconf
    _, max_h, crf = PROFILES[profile]
    media = db.item_media_info(item)
    streams = media.get("streams", [])
    v = next((x for x in streams if x["type"] == "video"), {})
    vf = ["-vf", f"scale=-2:'min({max_h},ih)'"] if max_h else []
    video = ["-c:v", "libx264", "-preset", serverconf.get("background_preset"), "-crf", str(crf), "-pix_fmt", "yuv420p", *vf]
    video_input, fast = None, False
    # phones and tablets decode H.264 and 8-bit HEVC in hardware (HEVC gets the hvc1 tag Android/iOS players expect)
    if v.get("codec") in ("h264", "hevc") and v.get("bit_depth") in (None, "8") and "10" not in (v.get("pix_fmt") or "") and not v.get("hdr") and (v.get("height") or 9999) <= max_h:
        video, fast = ["-c:v", "copy"] + (["-tag:v", "hvc1"] if v.get("codec") == "hevc" else []), True
    else:
        video_input = _reusable_video(item["id"], v.get("height") or 0, max_h)
        if video_input:
            video, fast = ["-c:v", "copy"], True
    pref = (serverconf.get("default_audio_lang") or "ger").lower()
    want = {pref, pref[:2], "deu" if pref == "ger" else pref}
    auds = [x for _, x in sorted(enumerate(x for x in streams if x["type"] == "audio"),
                                 key=lambda p: (0 if (p[1].get("language") or "").lower() in want else 1, p[0]))]
    audio = []
    for a in auds:
        audio += ["-map", f"0:{a['index']}"]
    if auds:
        if all(a.get("codec") == "aac" and (a.get("channels") or 0) in (1, 2) for a in auds):
            audio += ["-c:a", "copy"]  # schon Stereo-AAC: nicht neu kodieren
        else:
            audio += ["-c:a", "aac", "-b:a", "160k", "-ac", "2"]
        for n, a in enumerate(auds):
            audio += [f"-disposition:a:{n}", "default" if n == 0 else "0"]
    return {"video": video, "audio": audio, "video_input": video_input, "fast": fast}


def _convert(row: dict) -> None:
    from . import serverconf
    item = db.q1("SELECT id, title, path, duration, media_info FROM items WHERE id = ?", (row["item_id"],))
    label, max_h, crf = PROFILES[row["profile"]]
    out = out_dir(row["profile"]) / f"{item['id']}-{row['profile']}.mp4"  # offline copies: their own folder when set
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    vf = ["-vf", f"scale=-2:'min({max_h},ih)'"] if max_h else []
    video = ["-c:v", "libx264", "-preset", serverconf.get("background_preset"), "-crf", str(crf), "-pix_fmt", "yuv420p", *vf]
    audio = ["-map", "0:a:0?", "-c:a", "aac", "-b:a", "192k", "-ac", "2"]
    inputs, vmap, how = ["-i", item["path"]], "0:v:0", ""
    if row["profile"] in OFFLINE_PROFILES and offer_original(item["id"], row["profile"]):
        return  # schon wartende Kopien: das Original passt, keine eigene Datei
    if row["profile"] in OFFLINE_PROFILES:
        plan = offline_plan(item, row["profile"])
        video, audio = plan["video"], plan["audio"]
        if plan["video_input"]:  # Bild aus der vorhandenen optimierten Version, Ton aus dem Original (alle Sprachen)
            inputs, vmap, how = inputs + ["-i", plan["video_input"]], "1:v:0", " – Bild aus der vorhandenen optimierten Version"
        elif plan["fast"]:
            how = " – nur umgepackt"
    cmd = [config.FFMPEG_PATH, "-hide_banner", "-nostdin", "-y", *inputs, "-map", vmap, *audio, *video,
           "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(tmp)]
    events.record("convert", f"Optimierung gestartet: {item['title']} ({label}){how}")
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    _procs[row["id"]] = proc
    dur = item["duration"] or 0
    last = last_space = 0.0
    no_space = None
    for line in proc.stdout:
        m = re.match(r"out_time_ms=(\d+)", line)
        if m and dur and time.time() - last > 2:
            last = time.time()
            db.ex("UPDATE optimized SET progress = ? WHERE id = ?", (min(99.0, int(m.group(1)) / 1e6 / dur * 100), row["id"]))
        if time.time() - last_space > 20:  # the brake also stops a running conversion before the drive is full
            last_space = time.time()
            st = space_status(row["profile"])
            if not st["ok"]:
                no_space = f"Zu wenig freier Speicher auf {st['dir']}: {st['free_gb']} GB frei, Mindestwert {st['min_free_gb']} GB"
                proc.kill()
                break
    proc.wait()
    _procs.pop(row["id"], None)
    if no_space:
        tmp.unlink(missing_ok=True)
        db.ex("UPDATE optimized SET status = 'error', error = ? WHERE id = ?", (no_space, row["id"]))
        events.record("error", f"Optimierung abgebrochen: {item['title']} – {no_space}")
        space_ok(row["profile"])
        return
    if not db.q1("SELECT 1 FROM optimized WHERE id = ?", (row["id"],)):  # removed while running
        tmp.unlink(missing_ok=True)
        return
    if proc.returncode != 0:
        err = (proc.stderr.read() or "")[-300:]
        tmp.unlink(missing_ok=True)
        db.ex("UPDATE optimized SET status = 'error', error = ? WHERE id = ?", (err.strip() or f"rc={proc.returncode}", row["id"]))
        events.record("error", f"Optimierung fehlgeschlagen: {item['title']}")
        return
    tmp.replace(out)
    db.ex("UPDATE optimized SET status = 'done', progress = 100, direct = 0, path = ?, size = ?, finished_at = ? WHERE id = ?",
          (str(out), out.stat().st_size, db.now(), row["id"]))
    events.record("convert", f"Optimierung fertig: {item['title']} ({label})")
