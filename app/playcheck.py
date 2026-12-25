"""Abspiel-Check: welche Dateien der Mediatheken sich nicht (richtig) abspielen lassen.

Schnell (sofort, aus den Daten des Scanners): Disc-Abbilder (ISO/IMG), Dateien, die ffprobe nicht lesen konnte, ohne
Bild- oder Tonspur, leer oder ohne Laufzeit.
Gründlich (im Hintergrund, eine Datei nach der anderen): ffmpeg dekodiert Anfang und Ende jeder Datei - so fallen
abgebrochene Downloads und beschädigte Dateien auf, deren Kopf noch in Ordnung ist. Ergebnisse in der Tabelle
playcheck; eine Datei wird erst wieder geprüft, wenn sie sich geändert hat (Größe/Änderungszeit)."""
import json
import logging
import os
import subprocess
import threading
import time

from . import config, db

log = logging.getLogger("laterna.playcheck")

DISC_EXT = (".iso", ".img", ".bin", ".nrg", ".mdf")
REASONS = {
    "disc": ("Disc-Abbild (ISO)", "Ein Abbild einer DVD/Blu-ray ist kein Video, das ein Player öffnen kann. Mit z. B. MakeMKV in eine MKV-Datei umwandeln und die ISO danach entfernen."),
    "unreadable": ("Nicht lesbar", "ffprobe konnte die Datei nicht öffnen – beschädigt, unvollständig oder kein Video."),
    "novideo": ("Keine Bildspur", "Die Datei enthält kein Video."),
    "noaudio": ("Keine Tonspur", "Die Datei enthält keinen Ton."),
    "empty": ("Leer oder winzig", "Die Datei ist (fast) leer – vermutlich ein abgebrochener Download."),
    "noduration": ("Keine Laufzeit", "Die Laufzeit ist unbekannt oder unter 30 Sekunden – oft ein abgebrochener Download."),
    "damaged": ("Beschädigt", "Beim Anspielen meldet ffmpeg Fehler – die Datei bricht beim Abspielen ab oder zeigt Bildfehler."),
}
_state = {"running": False, "total": 0, "done": 0, "current": "", "started_at": 0, "finished_at": 0, "stop": False}
_lock = threading.Lock()


def _media(row) -> dict:
    try:
        return json.loads(row["media_info"] or "{}") or {}
    except ValueError:
        return {}


def quick_problems(row) -> list[str]:
    """Probleme, die schon aus den Daten des Scanners folgen."""
    path = row["path"] or ""
    if path.lower().endswith(DISC_EXT):
        return ["disc"]
    if (row["size"] or 0) < 1024 * 1024:
        return ["empty"]
    m = _media(row)
    streams = m.get("streams") or []
    if not streams:
        return ["unreadable"]
    out = []
    if not any(s.get("type") == "video" and s.get("codec") not in ("mjpeg", "png") for s in streams):
        out.append("novideo")
    if not any(s.get("type") == "audio" for s in streams):
        out.append("noaudio")
    if not row["duration"] or row["duration"] < 30:
        out.append("noduration")
    return out


def _videos():
    return db.q("""SELECT i.id, i.type, i.title, i.path, i.size, i.mtime, i.duration, i.media_info, i.library_id, i.season_number,
                          i.episode_number, l.name AS library_name, s.title AS show_title
                   FROM items i JOIN libraries l ON l.id = i.library_id
                   LEFT JOIN items se ON se.id = i.parent_id AND i.type = 'episode' LEFT JOIN items s ON s.id = se.parent_id
                   WHERE i.type IN ('movie','episode','video') AND i.missing = 0 AND i.path IS NOT NULL""")


def deep_check(path: str, duration: float | None) -> str | None:
    """Anfang und Ende dekodieren (je ~15 s). Gibt die erste Fehlermeldung zurück, None = in Ordnung."""
    if not os.path.exists(path):
        return "Datei nicht gefunden"
    parts = [[]]  # Anfang
    if duration and duration > 60:
        parts.append(["-ss", str(max(0, int(duration) - 20))])  # Ende: hier fallen abgebrochene Downloads auf
    for seek in parts:
        cmd = [config.FFMPEG_PATH, "-hide_banner", "-nostdin", "-v", "error", *seek, "-i", path, "-t", "15", "-map", "0:v:0?", "-map", "0:a:0?",
               "-f", "null", "-"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
        except subprocess.TimeoutExpired:
            return "Zeitüberschreitung beim Lesen (Datei/NAS zu langsam oder hängt)"
        except OSError as e:
            return f"ffmpeg nicht startbar: {e}"
        err = [x.strip() for x in (r.stderr or "").splitlines() if x.strip()]
        if r.returncode != 0 or len(err) >= 10:  # einzelne Meldungen (z. B. nach dem Springen bis zum nächsten Schlüsselbild) sind kein Defekt
            return (err[0] if err else f"ffmpeg rc={r.returncode}")[:300]
    return None


def report() -> dict:
    """Alle gefundenen Probleme (schnell + gründlich), nach Titel."""
    deep = {r["item_id"]: r for r in db.q("SELECT * FROM playcheck")}
    out, ok_deep = [], 0
    rows = _videos()
    for r in rows:
        probs = [{"kind": k} for k in quick_problems(r)]
        d = deep.get(r["id"])
        fresh = d and d["size"] == r["size"] and d["mtime"] == r["mtime"]
        if fresh and d["problem"] and not any(p["kind"] in ("disc", "unreadable", "empty") for p in probs):
            probs.append({"kind": "damaged", "detail": d["problem"]})
        elif fresh and not d["problem"]:
            ok_deep += 1
        if probs:
            out.append({"id": r["id"], "type": r["type"], "title": r["title"], "show_title": r["show_title"], "season_number": r["season_number"],
                        "episode_number": r["episode_number"], "library": r["library_name"], "path": r["path"], "size": r["size"],
                        "problems": [{**p, "label": REASONS[p["kind"]][0], "hint": REASONS[p["kind"]][1]} for p in probs]})
    out.sort(key=lambda x: ((x["show_title"] or x["title"] or "").lower(), x["season_number"] or 0, x["episode_number"] or 0))
    return {"items": out, "total": len(rows), "deep_checked": sum(1 for r in rows if r["id"] in deep and deep[r["id"]]["size"] == r["size"]
                                                                  and deep[r["id"]]["mtime"] == r["mtime"]),
            "deep_ok": ok_deep, "reasons": {k: v[0] for k, v in REASONS.items()}, "deep": status()}


def status() -> dict:
    return dict(_state)


def start_deep(only_new: bool = True) -> dict:
    with _lock:
        if _state["running"]:
            raise ValueError("Die gründliche Prüfung läuft bereits")
        _state.update(running=True, total=0, done=0, current="", started_at=int(time.time()), finished_at=0, stop=False)
    threading.Thread(target=_run_deep, args=(only_new,), daemon=True, name="laterna-playcheck").start()
    return status()


def stop_deep() -> None:
    _state["stop"] = True


def _run_deep(only_new: bool) -> None:
    try:
        known = {r["item_id"]: (r["size"], r["mtime"]) for r in db.q("SELECT item_id, size, mtime FROM playcheck")}
        todo = [r for r in _videos() if not quick_problems(r) or quick_problems(r) == ["noaudio"]]
        if only_new:
            todo = [r for r in todo if known.get(r["id"]) != (r["size"], r["mtime"])]
        _state["total"] = len(todo)
        for r in todo:
            if _state["stop"]:
                break
            _state["current"] = r["show_title"] and f"{r['show_title']} – {r['title']}" or r["title"]
            problem = deep_check(r["path"], r["duration"])
            db.ex("""INSERT INTO playcheck(item_id, problem, size, mtime, checked_at) VALUES(?,?,?,?,?)
                     ON CONFLICT(item_id) DO UPDATE SET problem = excluded.problem, size = excluded.size, mtime = excluded.mtime,
                     checked_at = excluded.checked_at""", (r["id"], problem, r["size"], r["mtime"], db.now()))
            _state["done"] += 1
    except Exception:  # noqa: BLE001
        log.exception("Abspiel-Check fehlgeschlagen")
    finally:
        _state.update(running=False, current="", finished_at=int(time.time()))
        log.info("Abspiel-Check: %d von %d Dateien geprüft", _state["done"], _state["total"])
