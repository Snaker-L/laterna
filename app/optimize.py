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
    db.ex("""INSERT INTO optimized(item_id, profile, status, created_at) VALUES(?,?, 'queued', ?)
             ON CONFLICT(item_id, profile) DO UPDATE SET status = 'queued', progress = 0, error = NULL""", (item_id, profile, db.now()))
    _wake.set()
    return db.q1("SELECT id FROM optimized WHERE item_id = ? AND profile = ?", (item_id, profile))["id"]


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
    if row["path"] and os.path.exists(row["path"]):
        os.remove(row["path"])
    db.ex("DELETE FROM optimized WHERE id = ?", (opt_id,))


def cleanup_offline() -> int:
    """Offline copies only exist to be downloaded by the app: drop them the set number of days after the last download."""
    n = 0
    keep = offline_keep_seconds()
    if not keep:  # 0 days: the admin keeps them for good
        return 0
    cut = db.now() - keep
    for r in db.q(f"SELECT id FROM optimized WHERE profile IN ({','.join('?' * len(OFFLINE_PROFILES))}) AND status IN ('done','error') "
                  "AND COALESCE(finished_at, created_at) < ?", (*OFFLINE_PROFILES, cut)):
        remove(r["id"])
        n += 1
    return n


def best_for(item_id: int) -> dict | None:
    rows = db.q(f"SELECT * FROM optimized WHERE item_id = ? AND status = 'done' AND profile NOT IN ({','.join('?' * len(OFFLINE_PROFILES))})",
                (item_id, *OFFLINE_PROFILES))
    rows = [r for r in rows if r["path"] and os.path.exists(r["path"])]
    order = {"original": 0, "tv": 1, "mobile": 2}
    return sorted(rows, key=lambda r: order.get(r["profile"], 9))[0] if rows else None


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


def _loop() -> None:
    global _last_offline_cleanup
    while True:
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


def _offline_args(item: dict, max_h: int, video: list) -> tuple[list, list]:
    """Offline copy: every audio track as stereo AAC, the preferred language first and marked default (the app's player
    can switch tracks). The picture is copied untouched when phones play it anyway (8-bit H.264 within the size),
    which turns an hour of encoding into a minute of copying."""
    from . import serverconf
    media = db.item_media_info(item)
    streams = media.get("streams", [])
    v = next((x for x in streams if x["type"] == "video"), {})
    # phones and tablets decode H.264 and 8-bit HEVC in hardware (HEVC gets the hvc1 tag Android/iOS players expect)
    if v.get("codec") in ("h264", "hevc") and v.get("bit_depth") in (None, "8") and "10" not in (v.get("pix_fmt") or "") and not v.get("hdr") and (v.get("height") or 9999) <= max_h:
        video = ["-c:v", "copy"] + (["-tag:v", "hvc1"] if v.get("codec") == "hevc" else [])
    pref = (serverconf.get("default_audio_lang") or "ger").lower()
    want = {pref, pref[:2], "deu" if pref == "ger" else pref}
    auds = [x for _, x in sorted(enumerate(x for x in streams if x["type"] == "audio"),
                                 key=lambda p: (0 if (p[1].get("language") or "").lower() in want else 1, p[0]))]
    if not auds:
        return video, []
    audio = []
    for a in auds:
        audio += ["-map", f"0:{a['index']}"]
    audio += ["-c:a", "aac", "-b:a", "160k", "-ac", "2"]
    for n, a in enumerate(auds):
        audio += [f"-disposition:a:{n}", "default" if n == 0 else "0"]
    return video, audio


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
    if row["profile"] in OFFLINE_PROFILES:
        video, audio = _offline_args(item, max_h, video)
    cmd = [config.FFMPEG_PATH, "-hide_banner", "-nostdin", "-y", "-i", item["path"], "-map", "0:v:0", *audio, *video,
           "-movflags", "+faststart", "-progress", "pipe:1", "-nostats", str(tmp)]
    events.record("convert", f"Optimierung gestartet: {item['title']} ({label})")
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
    db.ex("UPDATE optimized SET status = 'done', progress = 100, path = ?, size = ?, finished_at = ? WHERE id = ?",
          (str(out), out.stat().st_size, db.now(), row["id"]))
    events.record("convert", f"Optimierung fertig: {item['title']} ({label})")
