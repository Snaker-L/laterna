"""Abspiel-Check: welche Dateien der Mediatheken sich nicht (richtig) abspielen lassen.

Schnell (sofort, aus den Daten des Scanners): Disc-Abbilder (ISO/IMG), Dateien, die ffprobe nicht lesen konnte, ohne
Bild- oder Tonspur, leer oder ohne Laufzeit.
Gründlich (im Hintergrund, eine Datei nach der anderen): ffmpeg dekodiert Anfang und Ende jeder Datei und misst, wo Bild und
Ton wirklich enden - so fallen abgebrochene Downloads und beschädigte Dateien auf, deren Kopf noch in Ordnung ist. Ergebnisse in der Tabelle
playcheck; eine Datei wird erst wieder geprüft, wenn sie sich geändert hat (Größe/Änderungszeit)."""
import json
import logging
import os
import re
import subprocess
import threading
import time

from . import config, db, services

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
    "tail": ("Ende ohne Bild", "Nur ganz am Schluss fehlt das Bild, der Ton läuft weiter – meist im Abspann."),
    "unchecked": ("Nicht prüfbar", "Die Prüfung selbst ist gescheitert (Server ausgelastet, NAS zu langsam) – das sagt nichts über die Datei."),
}
# Was der Admin tun kann, je Problem (in der Tabelle sichtbar, nicht nur als Tooltip)
TODO = {
    "disc": "Über Radarr/Sonarr neu laden, oder die ISO mit z. B. MakeMKV in eine MKV umwandeln und danach entfernen.",
    "unreadable": "Über Radarr/Sonarr neu laden. Liegt die Datei auf einem NAS, vorher prüfen, ob sie dort vollständig ist.",
    "novideo": "Vermutlich falsch heruntergeladen (z. B. nur Ton) – über Radarr/Sonarr neu laden.",
    "noaudio": "Erst abspielen und hören: manche Dateien sind absichtlich ohne Ton. Sonst über Radarr/Sonarr neu laden.",
    "empty": "Abgebrochener Download – über Radarr/Sonarr neu laden.",
    "noduration": "Erst kurz abspielen. Bricht sie ab, über Radarr/Sonarr neu laden.",
    "damaged": "Mit dem Knopf an der gemeldeten Stelle abspielen. Laufen Bild und Ton dort sauber, „✓ In Ordnung“ drücken – sonst über Radarr/Sonarr neu laden.",
    "tail": "Meist harmlos. Das Ende kurz ansehen: Fehlt nichts Wichtiges, „✓ In Ordnung“ drücken – sonst über Radarr/Sonarr neu laden.",
    "unchecked": "„Erneut prüfen“ – meist war der Server gerade ausgelastet oder das NAS langsam. Die nächste gründliche Prüfung versucht es auch von selbst wieder.",
}
# Meldungen, die keinen Defekt bedeuten: der Null-Ausgang der Prüfung beschwert sich über Zeitstempel, die ein Player
# ohnehin selbst ordnet ("non monotonically increasing dts to muxer") - die Datei spielt normal
# Dolby Vision: ffmpeg versteht die Zusatzdaten (RPU) mancher Dateien nicht - das Bild selbst ist normal
# "Last message repeated N times": nur noch in alten Ergebnissen (seit -v repeat fasst ffmpeg nichts mehr zusammen) - neu prüfen
_HARMLESS = re.compile(r"^\[null @|non monoton|Timestamps are unset|Past duration .* too large|RPU validation|dovi|Dolby Vision|"
                       r"Last message repeated", re.I)
# Die Prüfung selbst ist gescheitert (Zeitüberschreitung, ffmpeg von außen beendet, Datei weg) - kein Befund über die Datei
_UNCHECKED = re.compile(r"^(\[skip\] |Zeitüberschreitung|ffmpeg rc=-\d|ffmpeg nicht startbar|Datei nicht gefunden)")
_NOMEM = re.compile(r"Cannot allocate memory|Out of memory|ENOMEM", re.I)
RETRY_MISSING = (2, 5)   # Sekunden Wartezeit, bevor eine Datei als nicht gefunden gilt
MEM_LIMIT = 3 * 2 ** 30  # Obergrenze je Prüf-ffmpeg: lieber „nicht prüfbar“ als den ganzen Server in den Speichermangel treiben


def _limit_memory() -> None:  # pragma: no cover - läuft im Kindprozess
    try:
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (MEM_LIMIT, MEM_LIMIT))
    except (ImportError, ValueError, OSError):
        pass


def harmless(line: str | None) -> bool:
    return bool(line) and bool(_HARMLESS.search(line))


# ffmpeg-Meldung -> was das für den Zuschauer bedeutet (erste passende Regel gilt)
_EXPLAIN = [
    (r"moov atom not found|Truncat|partial file|End of file|unexpected end|Packet corrupt.*EOF|Invalid EBML|EBML header parsing failed",
     "Die Datei hört mittendrin auf – der Download ist vermutlich unvollständig. Beim Abspielen bricht sie an dieser Stelle ab."),
    (r"^\[(aac|ac3|eac3|dca|dts|truehd|mlp|opus|mp3\w*|flac|vorbis|pcm\w*) @",
     "Der Ton ist an dieser Stelle fehlerhaft – Knacken, Aussetzer oder kurz gar kein Ton sind möglich."),
    (r"Invalid data found when processing input|could not find codec parameters|no frame",
     "Die Datei lässt sich an dieser Stelle nicht lesen – sie ist beschädigt oder unvollständig. Der Player bricht hier vermutlich ab."),
    (r"^\[(h264|hevc|h265|mpeg2video|mpeg4|vc1|av1|vp9|libdav1d) @|error while decoding|concealing|corrupt|NAL unit|gray chroma|missing picture|decode_slice|POC|reference picture|mb \d|slice",
     "Das Bild ist an dieser Stelle fehlerhaft – Klötzchen, Schlieren oder ein kurzes Standbild sind möglich."),
]
_EXPLAIN_SKIP = [
    (r"Datei nicht gefunden", "Die Datei liegt nicht mehr dort, wo Laterna sie kennt (verschoben oder gelöscht). Der nächste Scan räumt den Eintrag auf."),
    (r"Zeitüberschreitung", "Die Datei ließ sich nicht schnell genug lesen – der Server oder das NAS war gerade zu langsam. Über die Datei selbst sagt das nichts."),
    (r"Signal|rc=-\d|Arbeitsspeicher", "Die Prüfung wurde abgebrochen, vermutlich weil der Server gerade zu wenig Arbeitsspeicher hatte. Über die Datei selbst sagt das nichts."),
    (r"nicht startbar", "Die Prüfung konnte nicht starten (ffmpeg fehlt oder ist nicht aufrufbar)."),
]


def explain(kind: str | None, msg: str) -> str:
    """Verständlicher Satz für den Admin; die Originalmeldung bleibt als „technische Meldung“ daneben."""
    if kind == "tail" or (msg or "").startswith(("Das Bild endet bei", "Bild und Ton enden bei")):
        return msg  # selbst gemessen und schon verständlich
    for pat, text in (_EXPLAIN_SKIP if kind == "unchecked" else _EXPLAIN):
        if re.search(pat, msg or "", re.I):
            return text
    return ("Die Prüfung ist gescheitert – über die Datei selbst sagt das nichts." if kind == "unchecked" else
            "Beim Anspielen gibt es an dieser Stelle Lesefehler – Bild- oder Tonfehler sind möglich, vielleicht bricht die Wiedergabe ab.")


def classify(problem: str | None) -> tuple[str | None, int | None, str]:
    """Gespeichertes Ergebnis -> (Art, Stelle in Sekunden, Meldung). Art None = in Ordnung."""
    if not problem or harmless(problem):
        return None, None, ""
    if _UNCHECKED.match(problem):
        return "unchecked", None, problem.removeprefix("[skip] ")
    m = re.match(r"^\[(err |bad |tail )?at=(\d+)\] (.*)$", problem, re.S)  # ohne Art: von der alten Prüfung (bis 1.4.48)
    if m:
        return ("tail" if m.group(1) == "tail " else "damaged", int(m.group(2)), m.group(3)) if not harmless(m.group(3)) else (None, None, "")
    return "damaged", None, problem
_state = {"running": False, "total": 0, "done": 0, "skipped": 0, "current": "", "started_at": 0, "finished_at": 0, "stop": False}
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


MISSING = 10      # so viele Sekunden am Ende dürfen fehlen, bevor es gemeldet wird
LONG_GAP = 60     # so lange ohne Bild ist ein Defekt, darunter nur ein Hinweis ("tail")
SETTLE = 10       # nach dem Springen: Meldungen der ersten Sekunden sind fehlende Bezugsbilder, kein Defekt


def clock(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}"


def _span(s: float) -> str:
    s = int(round(s))
    return f"{s} Sekunden" if s < 90 else f"{s // 60}:{s % 60:02d} Minuten"


def _last_packets(path: str, duration: float) -> dict[str, float]:
    """Wo Bild und Ton wirklich enden: Zeit des letzten Pakets je Art. Gelesen wird vom letzten Schlüsselbild vor dem Ende an,
    endet das Bild früher, also schon von dort."""
    cmd = [config.FFPROBE_PATH, "-v", "error", "-read_intervals", f"{max(0, int(duration) - 30)}%",
           "-show_entries", "packet=codec_type,pts_time", "-of", "csv=p=0", path]
    # viel Zeit: fehlt das Inhaltsverzeichnis (abgebrochener Download), liest ffprobe die Datei am Stück
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=1200)
    last: dict[str, float] = {}
    for line in r.stdout.splitlines():
        kind, _, t = line.strip().strip(",").partition(",")
        try:
            last[kind] = max(last.get(kind, 0.0), float(t))
        except ValueError:
            continue
    return last


def _ending(last: dict[str, float], duration: float) -> str | None:
    """Vergleicht das Ende von Bild und Ton miteinander und mit der angegebenen Laufzeit."""
    v, a = last.get("video"), last.get("audio")
    if v is None:
        return None
    if a is not None and a - v > MISSING:
        if a - v > LONG_GAP:
            return f"[bad at={max(0, int(v) - 10)}] Das Bild endet bei {clock(v)}, der Ton läuft bis {clock(a)} weiter – es fehlen {_span(a - v)} Bild."
        return f"[tail at={max(0, int(v) - 10)}] Die letzten {_span(a - v)} haben kein Bild, der Ton läuft weiter. Der Rest der Datei ist davon nicht betroffen."
    end = max(v, a or 0)
    if duration - end > LONG_GAP:
        return f"[bad at={max(0, int(end) - 10)}] Bild und Ton enden bei {clock(end)}, laut Datei dauert sie {clock(duration)} – es fehlen {_span(duration - end)}."
    return None


def _decode(path: str, start: int, length: int, after: float = 0, seen: list | None = None) -> tuple[str | None, list[str], int]:
    """Ein Stück dekodieren: (Abbruchgrund der Prüfung, Fehlermeldungen, Rückgabewert). after: Meldungen zählen erst, wenn so
    viele Sekunden Bild gezeigt wurden; in seen landen dann die Zeiten aller Bilder, die sich dekodieren ließen."""
    # Speicher: ffmpeg hält entpackte Bilder fest, bis der Ton aufholt (Ton beginnt später / Zeitstempel springen) - bei 4K
    # ~12 MB je Bild, gemessen 4,4 GB für 15 s. Auf 320 px verkleinert bleiben ~150 MB; Fehler beim Entpacken fallen
    # trotzdem auf, weil vor dem Verkleinern jedes Bild ganz dekodiert wird.
    # -v repeat: gleiche Meldungen nicht zu "Last message repeated N times" zusammenfassen - jede Zeile wird einzeln bewertet
    cmd = [config.FFMPEG_PATH, "-hide_banner", "-nostdin", "-nostats", "-v", "repeat+level+info" if after else "repeat+error", "-threads", "2",
           *(["-ss", str(start)] if start else []), "-i", path, "-t", str(length),
           "-map", "0:v:0?", "-map", "0:a:0?", "-vf", "scale=320:-2" + (",showinfo=checksum=0" if after else ""), "-f", "null", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=300, preexec_fn=_limit_memory if os.name == "posix" else None)
    except subprocess.TimeoutExpired:
        return "[skip] Zeitüberschreitung beim Lesen (Datei/NAS zu langsam oder hängt)", [], 0
    except OSError as e:
        return f"[skip] ffmpeg nicht startbar: {e}", [], 0
    if r.returncode < 0:  # von außen beendet (z. B. zu wenig Arbeitsspeicher) - kein Befund über die Datei
        return f"[skip] Prüfung abgebrochen (Signal {-r.returncode}, z. B. zu wenig Arbeitsspeicher)", [], 0
    if _NOMEM.search(r.stderr or ""):
        return "[skip] Prüfung abgebrochen: zu wenig Arbeitsspeicher (mehr als 3 GB nötig)", [], 0
    err, shown, first = [], 0.0, None
    for x in (r.stderr or "").splitlines():
        x = x.strip()
        if after:
            m = re.search(r"Parsed_showinfo.* pts_time:\s*(-?[\d.]+)", x)
            if m:
                first = float(m.group(1)) if first is None else first
                shown = float(m.group(1)) - first
                if seen is not None:
                    seen.append(start + float(m.group(1)))
                continue
            if not re.search(r"\[(error|fatal|panic)\]", x) or shown < after:
                continue
            x = re.sub(r"\[(error|fatal|panic)\] ?", "", x)
        if x and not harmless(x):
            err.append(x)
    return None, err, r.returncode


def deep_check(path: str, duration: float | None) -> str | None:
    """Anfang und Ende dekodieren (je ~15 s) und messen, wo Bild und Ton enden. Gibt den Befund zurück, None = in Ordnung."""
    for wait in (0, *RETRY_MISSING):  # beim Ersetzen durch Sonarr/Radarr oder wenn das NAS aufwacht, ist sie kurz nicht da
        time.sleep(wait)
        if os.path.exists(path):
            break
    else:
        return "[skip] Datei nicht gefunden"
    skip, err, rc = _decode(path, 0, 15)
    if skip:
        return skip
    if rc != 0 or len(err) >= 10:  # einzelne Meldungen sind kein Defekt
        return "[err at=0] " + (err[0] if err else f"ffmpeg rc={rc}")[:300]
    if not duration or duration <= 60:
        return None
    try:
        last = _last_packets(path, duration)
    except subprocess.TimeoutExpired:
        return "[skip] Zeitüberschreitung beim Lesen (Datei/NAS zu langsam oder hängt)"
    except OSError as e:
        return f"[skip] ffmpeg nicht startbar: {e}"
    found = _ending(last, duration)
    if found and found.startswith("[bad"):
        return found
    # das Ende des Bildes, nicht der Datei: hinter dem letzten Bild gibt es nichts zu dekodieren, ffmpeg meldet dort Fehler
    at = max(0, int(min(duration, last.get("video", duration))) - 20)
    skip, err, rc = _decode(path, at, 15)
    if skip:
        return skip
    if rc != 0 or len(err) >= 10:
        # Springt man mitten hinein, fehlen dem Dekoder manchmal Bezugsbilder: noch einmal mit Anlauf, und gleich bis zum Ende
        run, seen = min(at, LONG_GAP + 10), []
        skip, err, rc = _decode(path, at - run, run + 60, after=min(SETTLE, run), seen=seen)
        if skip:
            return skip
        if rc != 0 or len(err) >= 10:
            # Sind die Bilddaten nur am Schluss unlesbar, zählt das letzte Bild, das sich noch dekodieren ließ
            end = max(last.values(), default=duration)
            if seen and max(seen) - min(seen) >= SETTLE and end - max(seen) > MISSING:
                return _ending({"video": max(seen), "audio": end}, duration)
            return f"[err at={at}] " + (err[0] if err else f"ffmpeg rc={rc}")[:300]
    return found


def report() -> dict:
    """Alle gefundenen Probleme (schnell + gründlich), nach Titel."""
    deep = {r["item_id"]: r for r in db.q("SELECT * FROM playcheck")}
    out, ok_deep = [], 0
    rows = _videos()
    arr = {"movie": bool(services.of_type("radarr")), "episode": bool(services.of_type("sonarr"))}
    for r in rows:
        probs = [{"kind": k} for k in quick_problems(r)]
        d = deep.get(r["id"])
        fresh = d and d["size"] == r["size"] and d["mtime"] == r["mtime"]
        kind, at, msg = classify(d["problem"]) if fresh else (None, None, "")
        if fresh and kind and not any(p["kind"] in ("disc", "unreadable", "empty") for p in probs):
            text = explain(kind, msg)
            probs.append({"kind": kind, "detail": msg if msg != text else "", "at": at, "text": text})
        if fresh and (not kind or d["ignored"]):
            ok_deep += 1
        if probs:
            out.append({"id": r["id"], "type": r["type"], "title": r["title"], "show_title": r["show_title"], "season_number": r["season_number"],
                        "episode_number": r["episode_number"], "library": r["library_name"], "path": r["path"], "size": r["size"],
                        "ignored": bool(fresh and d["ignored"]), "checked_at": d["checked_at"] if fresh else None, "arr": "Radarr" if r["type"] == "movie" and arr["movie"] else
                        "Sonarr" if r["type"] == "episode" and arr["episode"] else None,
                        "problems": [{**p, "label": REASONS[p["kind"]][0], "hint": REASONS[p["kind"]][1], "todo": TODO[p["kind"]]} for p in probs]})
    out.sort(key=lambda x: ((x["show_title"] or x["title"] or "").lower(), x["season_number"] or 0, x["episode_number"] or 0))
    return {"items": out, "total": len(rows), "deep_checked": sum(1 for r in rows if r["id"] in deep and deep[r["id"]]["size"] == r["size"]
                                                                  and deep[r["id"]]["mtime"] == r["mtime"]),
            "deep_ok": ok_deep, "reasons": {k: v[0] for k, v in REASONS.items()}, "deep": status(), "rechecks": rechecks()}


def status() -> dict:
    return dict(_state)


def start_deep(only_new: bool = True) -> dict:
    with _lock:
        if _state["running"]:
            raise ValueError("Die gründliche Prüfung läuft bereits")
        _state.update(running=True, total=0, done=0, skipped=0, current="", started_at=int(time.time()), finished_at=0, stop=False)
    db.set_setting("playcheck_resume", "1")  # übersteht einen Neustart: resume() macht dann weiter
    threading.Thread(target=_run_deep, args=(only_new,), daemon=True, name="laterna-playcheck").start()
    return status()


def stop_deep() -> None:
    _state["stop"] = True
    db.set_setting("playcheck_resume", None)


def resume() -> None:
    """Nach einem Neustart: eine unterbrochene gründliche Prüfung fortsetzen - schon geprüfte Dateien werden übersprungen."""
    if not _state["running"] and db.get_setting("playcheck_resume") == "1":
        log.info("Abspiel-Check: unterbrochene Prüfung wird fortgesetzt")
        try:
            start_deep(only_new=True)
        except ValueError:
            pass


def _run_deep(only_new: bool) -> None:
    try:
        known = {r["item_id"]: (r["size"], r["mtime"]) for r in db.q("SELECT item_id, size, mtime FROM playcheck")}
        known = {k: v for k, v in known.items() if k not in _stale_harmless()}  # früher fälschlich als beschädigt gemeldet: neu prüfen
        todo = [r for r in _videos() if not quick_problems(r) or quick_problems(r) == ["noaudio"]]
        if only_new:
            todo = [r for r in todo if known.get(r["id"]) != (r["size"], r["mtime"])]
        _state["skipped"] = len(_videos()) - len(todo)
        _state["total"] = len(todo)
        for r in todo:
            if _state["stop"]:
                break
            _state["current"] = r["show_title"] and f"{r['show_title']} – {r['title']}" or r["title"]
            problem = deep_check(r["path"], r["duration"])
            if not (problem == "[skip] Datei nicht gefunden" and not os.path.isdir(os.path.dirname(r["path"]))):
                _save(r, problem)  # ist der ganze Ordner weg, fehlt die Freigabe: kein Ergebnis, bleibt ungeprüft
            _state["done"] += 1
    except Exception:  # noqa: BLE001
        log.exception("Abspiel-Check fehlgeschlagen")
    finally:
        if not _state["stop"]:
            db.set_setting("playcheck_resume", None)
        _state.update(running=False, current="", finished_at=int(time.time()))
        log.info("Abspiel-Check: %d von %d Dateien geprüft", _state["done"], _state["total"])


def _stale_harmless() -> set[int]:
    """Neu zu prüfen: früher fälschlich als beschädigt gemeldet, oder die Prüfung selbst war gescheitert."""
    return {r["item_id"] for r in db.q("SELECT item_id, problem FROM playcheck WHERE problem IS NOT NULL AND ignored = 0")
            if classify(r["problem"])[0] not in ("damaged", "tail") or not r["problem"].startswith(("[err ", "[bad ", "[tail "))}  # alte Prüfung: viele Fehlalarme


def _save(r, problem: str | None) -> None:
    """Ergebnis der gründlichen Prüfung speichern; ein „ausgeblendet“ gilt nur, solange die Datei gleich bleibt."""
    db.ex("""INSERT INTO playcheck(item_id, problem, size, mtime, checked_at) VALUES(?,?,?,?,?)
             ON CONFLICT(item_id) DO UPDATE SET problem = excluded.problem, checked_at = excluded.checked_at,
             ignored = CASE WHEN playcheck.size IS excluded.size AND playcheck.mtime IS excluded.mtime THEN playcheck.ignored ELSE 0 END,
             size = excluded.size, mtime = excluded.mtime""", (r["id"], problem, r["size"], r["mtime"], db.now()))


def _video(item_id: int):
    r = next((x for x in _videos() if x["id"] == item_id), None)
    if not r:
        raise LookupError("Titel nicht gefunden")
    return r


def recheck(item_id: int) -> dict:
    """Eine Datei sofort noch einmal gründlich prüfen (z. B. nachdem sie ersetzt wurde)."""
    r = _video(item_id)
    old = db.q1("SELECT problem FROM playcheck WHERE item_id = ?", (item_id,))
    try:
        st = os.stat(r["path"])
        if (st.st_size, int(st.st_mtime)) != (r["size"], int(r["mtime"] or 0)):  # ersetzt, aber noch nicht gescannt: Laufzeit und Spuren neu lesen
            from . import scanner
            scanner.reread(item_id)
            r = _video(item_id)
    except OSError:
        pass  # deep_check sagt, was los ist
    problem = None if quick_problems(r) and quick_problems(r) != ["noaudio"] else deep_check(r["path"], r["duration"])
    _save(r, problem)
    kind, _at, msg = classify(problem)
    left = quick_problems(r) + ([kind] if kind else [])
    return {"ok": not left, "problem": problem, "same": bool(old) and classify(old["problem"])[0] == kind,
            "message": "In Ordnung – die Datei lässt sich abspielen" if not left else
            "Noch immer: " + ", ".join(REASONS[k][0] for k in left) + (f" ({msg[:120]})" if msg else "")}


_rechecks: dict[int, dict] = {}  # „Erneut prüfen“: wartet / läuft / Ergebnis, für die Seite (bis zum Neustart)
_re_lock = threading.Lock()
_re_busy = [False]


def recheck_async(item_id: int) -> dict:
    """„Erneut prüfen“ im Hintergrund, eine Datei nach der anderen - auf einem langsamen NAS dauert das Minuten."""
    r = _video(item_id)
    name = f"{r['show_title']} S{r['season_number'] or 0:02d}E{r['episode_number'] or 0:02d}" if r["show_title"] else r["title"]
    with _re_lock:
        if (_rechecks.get(item_id) or {}).get("state") not in ("waiting", "running"):
            _rechecks.pop(item_id, None)
            _rechecks[item_id] = {"state": "waiting", "name": name, "since": time.time(), "ok": None, "same": False, "message": ""}
        start, _re_busy[0] = not _re_busy[0], True
    if start:
        threading.Thread(target=_run_rechecks, daemon=True, name="laterna-recheck").start()
    return {"message": f"{name} wird geprüft …"}


def _run_rechecks() -> None:
    while True:
        with _re_lock:
            item_id = next((k for k, v in _rechecks.items() if v["state"] == "waiting"), None)
            if item_id is None:
                _re_busy[0] = False
                return
            _rechecks[item_id].update(state="running", since=time.time())
        try:
            res = recheck(item_id)
        except LookupError as e:
            res = {"ok": False, "message": str(e)}
        except Exception as e:  # noqa: BLE001
            log.exception("Erneut prüfen fehlgeschlagen")
            res = {"ok": False, "message": f"Die Prüfung ist gescheitert: {e}"}
        with _re_lock:
            _rechecks[item_id].update(state="done", since=time.time(), ok=res["ok"], same=res.get("same", False), message=res["message"])


def rechecks() -> dict[int, dict]:
    with _re_lock:
        return {k: {**v, "seconds": int(time.time() - v["since"])} for k, v in _rechecks.items() if v["state"] != "done" or time.time() - v["since"] < 3600}


def set_ignored(item_id: int, ignored: bool) -> None:
    """Als in Ordnung merken (oder das zurücknehmen). Ändert sich die Datei, wird sie wieder geprüft und gezeigt."""
    r = _video(item_id)
    db.ex("""INSERT INTO playcheck(item_id, problem, size, mtime, checked_at, ignored) VALUES(?,NULL,?,?,?,?)
             ON CONFLICT(item_id) DO UPDATE SET ignored = excluded.ignored, size = excluded.size, mtime = excluded.mtime""",
          (r["id"], r["size"], r["mtime"], db.now(), 1 if ignored else 0))


def _same_file(arr_rel: str | None, path: str) -> bool:
    return bool(arr_rel) and os.path.basename(arr_rel.replace("\\", "/")) == os.path.basename(path)


def redownload(item_id: int) -> str:
    """Kaputte Datei über Radarr (Film) bzw. Sonarr (Folge) löschen und gleich einen neuen Download suchen lassen.
    Nur wenn Radarr/Sonarr genau diese Datei führen (gleicher Dateiname) - sonst wird nichts gelöscht."""
    from . import arr
    from .completeness import _norm
    r = _video(item_id)
    maps = arr._maps()
    if r["type"] == "movie":
        rec = (maps.get("movies") or {}).get(_norm(os.path.basename(os.path.dirname(r["path"]))))
        if not rec:
            raise LookupError("Radarr führt diesen Film nicht (anderer Ordner?) – bitte in Radarr selbst neu laden")
        svc, mf = rec["_svc"], rec.get("movieFile") or {}
        if mf.get("id") and not _same_file(mf.get("relativePath"), r["path"]):
            raise LookupError(f"{svc.get('name')} führt eine andere Datei für diesen Film ({mf.get('relativePath')}) – es wird nichts gelöscht")
        if mf.get("id"):
            services.send_json(svc, "DELETE", f"/api/v3/moviefile/{mf['id']}")
        services.send_json(svc, "POST", "/api/v3/command", {"name": "MoviesSearch", "movieIds": [rec["id"]]})
    elif r["type"] == "episode":
        show = db.q1("SELECT s.folder FROM items e JOIN items se ON se.id = e.parent_id JOIN items s ON s.id = se.parent_id WHERE e.id = ?", (item_id,))
        rec = (maps.get("series") or {}).get(_norm(os.path.basename(((show or {})["folder"] if show else "") or "")))
        if not rec:
            raise LookupError("Sonarr führt diese Serie nicht (anderer Ordner?) – bitte in Sonarr selbst neu laden")
        svc = rec["_svc"]
        eps = services.get_json(svc, f"/api/v3/episode?seriesId={rec['id']}", timeout=60) or []
        ep = next((e for e in eps if e.get("seasonNumber") == r["season_number"] and e.get("episodeNumber") == r["episode_number"]), None)
        if not ep:
            raise LookupError(f"{svc.get('name')} kennt S{r['season_number'] or 0:02d}E{r['episode_number'] or 0:02d} nicht")
        if ep.get("episodeFileId"):
            ef = services.get_json(svc, f"/api/v3/episodefile/{ep['episodeFileId']}") or {}
            if not _same_file(ef.get("relativePath"), r["path"]):
                raise LookupError(f"{svc.get('name')} führt eine andere Datei für diese Folge ({ef.get('relativePath')}) – es wird nichts gelöscht")
            services.send_json(svc, "DELETE", f"/api/v3/episodefile/{ep['episodeFileId']}")
        if not ep.get("monitored"):
            services.send_json(svc, "PUT", "/api/v3/episode/monitor", {"episodeIds": [ep["id"]], "monitored": True})
        services.send_json(svc, "POST", "/api/v3/command", {"name": "EpisodeSearch", "episodeIds": [ep["id"]]})
    else:
        raise LookupError("Nur Filme und Serienfolgen lassen sich über Radarr/Sonarr neu laden")
    arr.invalidate()
    return f"{svc.get('name')} hat die Datei entfernt und sucht einen neuen Download"
