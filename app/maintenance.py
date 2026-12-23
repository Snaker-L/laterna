"""Geplante Aufgaben: nightly maintenance inside the configured time window."""
import json
import logging
import shutil
import sqlite3
import threading
import time
from pathlib import Path

from . import config, db, events, serverconf

log = logging.getLogger("laterna.maintenance")
_lock = threading.Lock()
TASKS = {"auto_optimize": "Automatisch optimieren (nicht direkt abspielbare Dateien einreihen)", 
    "backup": "Sicherungskopie der Datenbank (alle 3 Tage)",
    "optimize_db": "Datenbank optimieren (wöchentlich)",
    "clean_packages": "Alte Pakete entfernen (wöchentlich)",
    "clean_cache": "Alte Cache-Dateien entfernen (wöchentlich)",
    "analyze": "Medienanalyse nachholen",
    "refresh_meta": "Fehlende Metadaten erneut laden",
    "scan_all": "Alle Mediatheken aktualisieren",
}


def _last() -> dict:
    try:
        return json.loads(db.get_setting("maint_last") or "{}")
    except ValueError:
        return {}


def _mark(task: str) -> None:
    d = _last()
    d[task] = int(time.time())
    db.set_setting("maint_last", json.dumps(d))


def _due(task: str, days: float) -> bool:
    return time.time() - _last().get(task, 0) > days * 86400


def backup_db() -> Path:
    d = Path(serverconf.get("backup_dir"))
    d.mkdir(parents=True, exist_ok=True)
    target = d / f"laterna-{time.strftime('%Y%m%d-%H%M%S')}.db"
    src = sqlite3.connect(str(config.DB_PATH))
    dst = sqlite3.connect(str(target))
    src.backup(dst)
    dst.close(), src.close()
    for old in sorted(d.glob("laterna-*.db"))[:-max(1, serverconf.get("backup_keep"))]:
        old.unlink(missing_ok=True)
    return target


def optimize_db() -> None:
    conn = sqlite3.connect(str(config.DB_PATH), timeout=60)
    try:
        conn.execute("PRAGMA optimize")
        conn.execute("ANALYZE")
        conn.execute("VACUUM")
    finally:
        conn.close()


def clean_packages() -> int:
    """Metadata folders (posters, frame grabs) of items that no longer exist."""
    ids = {r["id"] for r in db.q("SELECT id FROM items")}
    n = 0
    if config.METADATA_DIR.exists():
        for p in config.METADATA_DIR.iterdir():
            if p.is_dir() and p.name.isdigit() and int(p.name) not in ids:
                shutil.rmtree(p, ignore_errors=True)
                n += 1
    return n


def clean_cache() -> int:
    n = 0
    week = time.time() - 7 * 86400
    for f in config.METADATA_DIR.glob("*/thumb.failed") if config.METADATA_DIR.exists() else []:
        if f.stat().st_mtime < week:  # retry failed frame grabs after a week
            f.unlink(missing_ok=True)
            n += 1
    if config.TRANSCODE_DIR.exists():
        for f in config.TRANSCODE_DIR.iterdir():
            try:
                if f.stat().st_mtime < time.time() - 86400:
                    shutil.rmtree(f, ignore_errors=True) if f.is_dir() else f.unlink(missing_ok=True)
                    n += 1
            except OSError:
                pass
    from . import optimize
    for d in optimize.all_out_dirs():  # optimised versions and (if set) the offline copies' own folder
        try:
            for f in d.glob("*.part.mp4") if d.exists() else []:
                if f.stat().st_mtime < time.time() - 86400:
                    f.unlink(missing_ok=True)
                    n += 1
        except OSError:
            pass
    n += optimize.cleanup_offline()
    return n


def analyze(limit_seconds: int = 3600) -> int:
    from . import ffmpeg
    start, n = time.time(), 0
    for r in db.q("SELECT id, path FROM items WHERE path IS NOT NULL AND type IN ('movie','episode','video','track') AND missing = 0 AND (media_info IS NULL OR media_info = '{}') LIMIT 500"):
        if time.time() - start > limit_seconds or _past_window():
            break
        probe = ffmpeg.probe(r["path"])
        if probe:
            db.ex("UPDATE items SET duration = ?, container = ?, video_codec = ?, audio_codec = ?, width = ?, height = ?, bitrate = ?, media_info = ? WHERE id = ?",
                  (probe["duration"], probe["container"], probe["video_codec"], probe["audio_codec"], probe["width"], probe["height"],
                   probe["bitrate"], json.dumps({"streams": probe["streams"], "chapters": probe["chapters"], "tags": probe.get("tags", {})}), r["id"]))
            n += 1
    return n


def _past_window() -> bool:
    h = time.localtime().tm_hour
    s, e = serverconf.get("maint_start"), serverconf.get("maint_end")
    return not (s <= h < e if s < e else (h >= s or h < e))


def run(force: bool = False) -> dict:
    if not _lock.acquire(blocking=False):
        return {"error": "Wartung läuft bereits"}
    done = {}
    try:
        events.record("server", "Geplante Wartung gestartet")
        if serverconf.get("backup_db") and (force or _due("backup", 3)):
            done["backup"] = str(backup_db()); _mark("backup")
        if serverconf.get("optimize_db_weekly") and (force or _due("optimize_db", 7)):
            optimize_db(); done["optimize_db"] = True; _mark("optimize_db")
        if serverconf.get("clean_packages_weekly") and (force or _due("clean_packages", 7)):
            done["clean_packages"] = clean_packages(); _mark("clean_packages")
        if serverconf.get("clean_cache_weekly") and (force or _due("clean_cache", 7)):
            done["clean_cache"] = clean_cache(); _mark("clean_cache")
        if serverconf.get("maint_analyze"):
            done["analyze"] = analyze(); _mark("analyze")
        if serverconf.get("maint_auto_optimize"):
            from . import optimize
            done["auto_optimize"] = optimize.auto_enqueue(); _mark("auto_optimize")
        if serverconf.get("maint_refresh_meta") and (force or _due("refresh_meta", 3)):
            from . import metadata, scanner
            for lib in db.q("SELECT * FROM libraries WHERE type IN ('movie','tv')"):
                if scanner.library_options(lib)["agent"] == "tmdb":
                    db.ex("UPDATE items SET metadata_fetched = 0 WHERE library_id = ? AND tmdb_id IS NULL AND type IN ('movie','show')", (lib["id"],))
                    metadata.refresh_library(lib["id"])
            done["refresh_meta"] = True; _mark("refresh_meta")
        if serverconf.get("maint_scan_all"):
            from . import scanner
            scanner.scan_async(scheduled=True); done["scan_all"] = True; _mark("scan_all")
        _mark("run")
        events.record("server", "Geplante Wartung abgeschlossen: " + ", ".join(TASKS[k].split(" (")[0] for k in done))
        return done
    except Exception as e:  # noqa: BLE001
        log.exception("Wartung fehlgeschlagen")
        events.record("error", f"Wartung fehlgeschlagen: {e}")
        return {"error": str(e), **done}
    finally:
        _lock.release()


def tick() -> None:
    """Called every minute by the scheduler: start once per day inside the window."""
    if _past_window():
        return
    if time.strftime("%Y-%m-%d", time.localtime(_last().get("run", 0))) == time.strftime("%Y-%m-%d"):
        return
    threading.Thread(target=run, daemon=True, name="laterna-maintenance").start()


def status() -> dict:
    return {"tasks": TASKS, "last": _last(), "running": _lock.locked(),
            "backups": [{"name": p.name, "size": p.stat().st_size, "mtime": int(p.stat().st_mtime)}
                        for p in sorted(Path(serverconf.get("backup_dir")).glob("laterna-*.db"), reverse=True)]
            if Path(serverconf.get("backup_dir")).exists() else []}
