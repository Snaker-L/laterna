"""Correct a wrong language tag in the file itself ("In der Datei korrigieren" on the page "Erkannte Sprachen").

The only place where Laterna changes a video file, and only when an admin confirms it for one track. mkvpropedit (MKVToolNix)
rewrites the track header of an MKV file in place: picture and sound are not touched, nothing is encoded again.
- Before: the track in the file must still be the one that was checked; nobody may be watching or downloading it.
- After: the file is read again, every track must be the same as before except for the new language and name.
- The old values are kept in lang_verify.orig (state "fixed"), so "Rückgängig" puts them back.
- Size and modification time change. Everything that recognises the file by them moves along, otherwise the next scan
  would take it for a new file and drop intro/credits marks and the language results."""
import json
import logging
import os
import re
import shutil
import subprocess
import threading
import time

from . import db, ffmpeg, langdetect, langverify, mover, shares, streaming

log = logging.getLogger("laterna.langfix")
_lock = threading.Lock()
SETTLE = 1.5  # seconds; the SMB mounts cache times for one second and close files one second late
# language words in track names ("Deutsch AC3" -> "Englisch AC3"): German, English
WORDS = {"de": ("Deutsch", "German"), "en": ("Englisch", "English"), "ja": ("Japanisch", "Japanese"), "fr": ("Französisch", "French"),
         "es": ("Spanisch", "Spanish"), "it": ("Italienisch", "Italian"), "pl": ("Polnisch", "Polish"), "hu": ("Ungarisch", "Hungarian"),
         "pt": ("Portugiesisch", "Portuguese"), "cs": ("Tschechisch", "Czech"), "ru": ("Russisch", "Russian"), "zh": ("Chinesisch", "Chinese"),
         "tr": ("Türkisch", "Turkish"), "nl": ("Niederländisch", "Dutch"), "ko": ("Koreanisch", "Korean"), "sv": ("Schwedisch", "Swedish"),
         "da": ("Dänisch", "Danish"), "no": ("Norwegisch", "Norwegian"), "fi": ("Finnisch", "Finnish"), "el": ("Griechisch", "Greek"),
         "ar": ("Arabisch", "Arabic"), "he": ("Hebräisch", "Hebrew"), "th": ("Thailändisch", "Thai"), "hi": ("Hindi", "Hindi"),
         "te": ("Telugu", "Telugu"), "ta": ("Tamil", "Tamil"), "uk": ("Ukrainisch", "Ukrainian")}


class Refused(Exception):
    """Cannot be done (now); the text is shown to the admin."""


def available() -> bool:
    return bool(shutil.which("mkvpropedit") and shutil.which("mkvmerge"))


def is_mkv(path: str | None) -> bool:
    return (path or "").lower().endswith(".mkv")


def new_name(name: str | None, old: str | None, new: str | None) -> str | None:
    """The track name with the language word replaced; unchanged when it does not name the old language or names both."""
    if not name or old not in WORDS or new not in WORDS or any(re.search(rf"\b{w}\b", name, re.I) for w in WORDS[new]):
        return name
    for a, b in zip(WORDS[old], WORDS[new]):
        name = re.sub(rf"\b{a}\b", b, name, flags=re.I)
    return name


def _tracks(path: str) -> list[dict]:
    try:
        r = subprocess.run(["mkvmerge", "-J", path], capture_output=True, text=True, timeout=120, env={**os.environ, "LC_ALL": "C.UTF-8"})
        data = json.loads(r.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as e:
        raise Refused("Die Datei ist gerade nicht lesbar.") from e
    c = data.get("container") or {}
    if r.returncode == 2 or not c.get("recognized") or c.get("type") != "Matroska":
        raise Refused("Die Datei ist kein lesbares MKV – hier kann Laterna nichts korrigieren.")
    return data.get("tracks") or []


def _busy(path: str) -> str | None:
    ids = {r["id"] for r in db.q("SELECT id FROM items WHERE path = ?", (path,))}
    now = time.time()
    if any(s["item_id"] in ids and (s["active"] or now - s["last_seen"] < langverify.IDLE_AFTER) for s in streaming.active_sessions()) or any(
            db.q1("SELECT 1 FROM progress WHERE item_id = ? AND updated_at > ?", (i, int(now) - langverify.IDLE_AFTER)) for i in ids):
        return "Dieser Titel wird gerade angesehen – bitte etwa zwei Minuten nach dem Ende noch einmal versuchen."
    if streaming.CountedFile.running > 0:
        return "Gerade wird eine Datei abgespielt oder heruntergeladen – bitte danach noch einmal versuchen."
    if mover.status().get("running"):
        return "Gerade werden Medien verschoben – bitte danach noch einmal versuchen."
    return None


def _not_writable(path: str) -> str:
    for s in db.q("SELECT name, slug FROM shares"):
        mp = str(shares.mount_point(s))
        if path.startswith(mp + "/"):
            return (f"Laterna darf auf der Freigabe „{s['name']}“ nicht schreiben. Unter Netzwerk & Freigaben „nur lesen“ ausschalten "
                    "und prüfen, ob der Benutzer auf dem NAS Schreibrechte hat.")
    return "Laterna darf in diesem Ordner nicht schreiben (nur lesbar eingebunden oder keine Schreibrechte)."


def _settled(path: str) -> os.stat_result:
    """Size and time as they stay. A NAS sets the new time only after the file was really closed: asked right after writing it
    still gives the old one, and the next scan would take the file for a new one. So wait, set the time, wait until it stays."""
    time.sleep(SETTLE * 2)
    try:
        os.utime(path)
    except OSError:
        pass  # not the owner: the time the NAS sets itself is fine too
    last = None
    for _ in range(10):
        time.sleep(SETTLE)
        st = os.stat(path)
        if last and (st.st_size, int(st.st_mtime)) == (last.st_size, int(last.st_mtime)):
            break
        last = st
    return st


def _row(row_id: int, undo: bool) -> dict:
    r = db.q1("SELECT * FROM lang_verify WHERE id = ? AND state = ? AND lang IS NOT NULL", (row_id, "fixed" if undo else "wrong"))
    if not r:
        raise Refused("Dieser Eintrag ist nicht mehr aktuell – bitte die Seite neu laden.")
    item = db.q1("SELECT path FROM items WHERE size = ? AND mtime = ? AND missing = 0 AND type IN ('movie','episode','video') ORDER BY path = ? DESC",
                 (r["size"], r["mtime"], r["path"]))
    if not item:
        raise Refused("Die Datei gibt es so nicht mehr.")
    return {**r, "path": item["path"]}


def plan(row_id: int, undo: bool = False) -> dict:
    """What would be written. Raises Refused with the reason when it is not possible."""
    if not available():
        raise Refused("In diesem Image fehlt MKVToolNix – bitte Laterna aktualisieren.")
    r = _row(row_id, undo)
    path = r["path"]
    if not is_mkv(path):
        raise Refused("Das geht nur bei MKV-Dateien.")
    name = shares.blocked_by(path)
    if name:
        raise Refused(shares.blocked_message(name))
    try:
        st = os.stat(path)
    except OSError as e:
        raise Refused("Die Datei ist gerade nicht lesbar.") from e
    if (st.st_size, int(st.st_mtime)) != (r["size"], r["mtime"]):
        raise Refused("Die Datei wurde inzwischen geändert – bitte zuerst die Mediathek scannen.")
    if not os.access(path, os.W_OK):
        raise Refused(_not_writable(path))
    busy = _busy(path)
    if busy:
        raise Refused(busy)
    item = db.q1("SELECT media_info FROM items WHERE path = ?", (path,))
    audio = [s for s in db.item_media_info(item).get("streams") or [] if s.get("type") == "audio"]
    tracks = _tracks(path)
    mine = [t for t in tracks if t["type"] == "audio"]
    n = next((i for i, s in enumerate(audio) if s.get("index") == r["idx"]), None)
    if n is None or len(mine) != len(audio):
        raise Refused("Die Tonspuren der Datei passen nicht zum Eintrag in der Mediathek – bitte zuerst neu scannen.")
    p = mine[n]["properties"]
    now = {"language": p.get("language") or "und", "ietf": p.get("language_ietf"), "name": p.get("track_name")}
    old, new = langverify.code(r["tag"]), langverify.code(r["lang"])
    if langverify.code(now["language"]) != (new if undo else old):
        raise Refused("Die Sprachangabe in der Datei ist inzwischen eine andere – bitte zuerst neu scannen.")
    want = json.loads(r["orig"]) if undo else {"language": langdetect.TO3[new], "ietf": new, "name": new_name(now["name"], old, new)}
    return {"row": r, "uid": p["uid"], "track": n + 1, "now": now, "want": want, "links": st.st_nlink, "tracks": tracks}


def _same(before: list[dict], after: list[dict], uid: int, want: dict) -> bool:
    """Nothing but language and name of this one track may have changed."""
    def strip(t):
        drop = ("language", "language_ietf", "track_name") if t["properties"].get("uid") == uid else ()
        return {**t, "properties": {k: v for k, v in t["properties"].items() if k not in drop}}
    mine = next((t["properties"] for t in after if t["properties"].get("uid") == uid), {})
    return [strip(t) for t in before] == [strip(t) for t in after] and langverify.code(mine.get("language")) == langverify.code(want["language"]) \
        and (mine.get("track_name") or None) == (want["name"] or None)


def write(row_id: int, undo: bool = False, links: bool = False) -> dict:
    """Write the heard language into the file (undo: the old values again). links: several hard links are fine."""
    if not _lock.acquire(blocking=False):
        raise Refused("Es wird gerade schon eine Datei korrigiert – bitte kurz warten.")
    try:
        p = plan(row_id, undo)
        r, want, now = p["row"], p["want"], p["now"]
        if p["links"] > 1 and not links:
            raise Refused("Die Datei hat noch weitere Hardlinks – bitte noch einmal bestätigen.")
        cmd = ["mkvpropedit", "--disable-language-ietf", r["path"], "--edit", f"track:={p['uid']}", "--set", f"language={want['language']}"]
        if want["ietf"]:
            cmd += ["--set", f"language-ietf={want['ietf']}"]
        elif now["ietf"]:
            cmd += ["--delete", "language-ietf"]
        if (want["name"] or None) != (now["name"] or None):
            cmd += ["--set", f"name={want['name']}"] if want["name"] else ["--delete", "name"]
        # no timeout: never kill it in the middle of writing
        res = subprocess.run(cmd, capture_output=True, text=True, env={**os.environ, "LC_ALL": "C.UTF-8"}, stdin=subprocess.DEVNULL, check=False)
        if res.returncode == 2:
            log.error("Sprachangabe nicht geschrieben: %s: %s", r["path"], (res.stdout + res.stderr).strip()[-400:])
            if _tracks(r["path"]) == p["tracks"]:
                raise Refused("Die Datei ließ sich nicht ändern, sie ist unverändert. " + _not_writable(r["path"]))
        if not _same(p["tracks"], _tracks(r["path"]), p["uid"], want):
            log.error("Sprachangabe geschrieben, aber die Prüfung danach passt nicht: %s", r["path"])
            raise Refused("Nach dem Schreiben passt die Datei nicht zur Erwartung – bitte kurz hineinschauen, ob sie richtig abspielt. Näheres steht im Protokoll.")
        _moved(r, _settled(r["path"]), undo, want, now)
    finally:
        _lock.release()
    langverify.refresh_flags()
    langverify.kick()  # the queue still has the old size/time of the other tracks
    log.info("Sprachangabe in der Datei %s: %s, Tonspur %s: %s -> %s", "zurückgestellt" if undo else "korrigiert", r["path"], p["track"],
             now["language"], want["language"])
    return {"track": p["track"], "language": want["language"], "name": want["name"]}


def _moved(r: dict, st: os.stat_result, undo: bool, want: dict, now: dict) -> None:
    """Same film, new size and time: library entry and everything kept by size + time follow at once."""
    old, new = (r["size"], r["mtime"]), (st.st_size, int(st.st_mtime))
    probe = ffmpeg.probe(r["path"])
    tag = next((s["language"] for s in (probe or {}).get("streams") or [] if s["index"] == r["idx"]), None) or want["language"]
    with db.cursor() as conn:
        if old != new:
            conn.execute("DELETE FROM lang_verify WHERE size = ? AND mtime = ?", new)
            conn.execute("UPDATE lang_verify SET size = ?, mtime = ? WHERE size = ? AND mtime = ?", (*new, *old))
            conn.execute("UPDATE playcheck SET size = ?, mtime = ? WHERE size = ? AND mtime = ? AND item_id IN (SELECT id FROM items WHERE path = ?)",
                         (*new, *old, r["path"]))
        conn.execute("UPDATE lang_verify SET state = ?, orig = ?, tag = ?, path = ? WHERE id = ?",
                     ("wrong", None, tag, r["path"], r["id"]) if undo else ("fixed", json.dumps(now), r["tag"], r["path"], r["id"]))
    for it in db.q("SELECT id, media_info FROM items WHERE path = ?", (r["path"],)):
        mi = db.item_media_info(it)
        for s in mi.get("streams") or []:
            if s.get("index") == r["idx"]:
                s.pop("lang_tag", None)
                s.pop("lang_check", None)
                s.update(language=tag, title=want["name"] or "")
        langverify.apply_to(mi, *new)
        db.ex("UPDATE items SET size = ?, mtime = ?, media_info = ? WHERE id = ?", (*new, json.dumps(mi), it["id"]))
