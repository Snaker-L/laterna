"""The language check of the page "Erkannte Sprachen": queue, background thread and results.

Tracks without a tag: app/langdetect.py says which and how. This module adds the audio tracks with a WRONG language tag:
it listens to tagged tracks too and compares with the tag.

Some releases tag an English track as "ger". Then flags, track names and the automatic language choice are wrong.
Tracks tagged German come first, then the others. Judged far more strictly than untagged tracks (app/langdetect.py):
- the tag is confirmed as soon as two excerpts say so (most files: two or three short reads, done);
- it is overruled only after 15 excerpts, when at least 8 are clear, 90 % of them name the same other language and at
  most one the tagged one - and the larger "small" model comes to the same result on all of them;
- music, hardly any speech, two languages, easily confused languages (Norwegian/Danish …): the file's tag stays.
Results are kept in lang_verify by size + modification time + stream, so they survive rescans, renames and a rebuilt
entry; every file is checked once. The stream entry in items.media_info gets the heard language as "language" and the
file's own tag as "lang_tag"; the video file is never touched here (only app/langfix.py does, when an admin asks for it:
state "fixed", the track then says itself what was heard).
Untagged tracks, new/changed files and those an admin asked for are checked at any time, the existing collection inside
the maintenance window - or at once after "Jetzt prüfen" (start_all, goes on after a restart). "Anhalten" (stop_all)
stops everything until the next start by hand or the next maintenance window. One track after the other, never while somebody is watching (a running check is stopped at once and
done again later). With the switch "Auch prüfen, während jemand schaut" (PLAY_KEY) it goes on gently - one core, a break after
every track - and only pauses while a video is being converted."""
import json
import logging
import os
import select
import signal
import subprocess
import sys
import threading
import time
from collections import Counter

from . import db, langdetect, langs, serverconf, shares

log = logging.getLogger("laterna.langverify")
# tags langs.CODES does not know (no flag), but Whisper does: confirmable, so they are not "another language"
MORE_CODES = {"hrv": "hr", "scr": "hr", "srp": "sr", "scc": "sr", "bos": "bs", "slv": "sl", "slk": "sk", "slo": "sk", "bul": "bg",
              "rum": "ro", "ron": "ro", "cat": "ca", "glg": "gl", "est": "et", "lav": "lv", "lit": "lt", "ice": "is", "isl": "is",
              "vie": "vi", "ind": "id", "may": "ms", "msa": "ms", "per": "fa", "fas": "fa", "urd": "ur", "mac": "mk", "mkd": "mk",
              "bel": "be", "nno": "no", "lat": "la", "ben": "bn", "mal": "ml", "kan": "kn", "mar": "mr"}
CONFUSED = ({"no", "da", "sv", "nn", "is"}, {"hr", "sr", "bs", "sl", "mk", "bg"}, {"cs", "sk"}, {"ru", "uk", "be"}, {"es", "pt", "gl", "ca"},
            {"hi", "ur", "mr"}, {"id", "ms"}, {"ta", "te", "ml", "kn"})
SURE = langdetect.AUDIO_SURE
MIN_SURE, SHARE = 8, 0.9
MIN_DURATION = 240      # shorter: the 15 excerpts would be the same seconds again and again
IDLE_AFTER = 120        # nobody watching since this many seconds
JOB_LIMIT = 2400        # whole subtitles of a large file take a while
RETRY_AFTER = 6 * 3600  # file not readable right now
RUN_KEY, HOLD_KEY, PLAY_KEY = "lang_verify_run", "lang_verify_hold", "lang_verify_while_watching"
BREAK = 5               # seconds between two tracks while somebody watches
state = {"running": False, "paused": False, "title": None, "key": None}
_todo: list[dict] | None = None  # the queue as the thread has it, None = not built yet
_retry = threading.Event()
_dirty = threading.Event()
_dirty.set()


def code(tag: str | None) -> str | None:
    t = (tag or "").strip().lower()
    return langs.CODES.get(t) or MORE_CODES.get(t)


def confusable(a: str | None, b: str | None) -> bool:
    return any(a in g and b in g for g in CONFUSED)


def judge(votes: list, tag: str) -> dict:
    """votes [(language, probability)] of all excerpts, tag = two-letter code of the file's own tag.
    {"state": "ok" | "wrong" | "unsure", ...}"""
    votes = [("no" if lang == "nn" else lang, p) for lang, p in votes]
    sure = Counter(lang for lang, p in votes if p >= SURE)
    total, mine = sum(sure.values()), sure.get(tag, 0)
    lang, n = sure.most_common(1)[0] if sure else (None, 0)
    res = {"heard": dict(sure.most_common(4)), "n": len(votes), "lang": None,
           "p": round(sum(p for x, p in votes if x == lang) / len(votes), 3) if votes else 0}
    if lang == tag:
        return {**res, "state": "ok"} if n >= 2 or total == 1 else {**res, "state": "unsure", "why": "kaum Sprache (Musik/Geräusche)"}
    if total < MIN_SURE:
        return {**res, "state": "unsure", "why": "kaum Sprache (Musik/Geräusche)"}
    if n < total * SHARE or mine > 1:
        return {**res, "state": "unsure", "why": "zwei Sprachen"}
    if lang not in langdetect.TO3 or confusable(lang, tag):
        return {**res, "state": "unsure", "why": "leicht zu verwechselnde Sprachen"}
    return {**res, "state": "wrong", "lang": langdetect.TO3[lang]}


# ------------------------------------------------------------------ results -> stream entries

def apply_to(media: dict, size: int | None, mtime: int | None, rows: list[dict] | None = None) -> bool:
    """Put the stored results into the stream entries (after every probe and after a new result). True if changed."""
    if rows is None:
        rows = db.q("SELECT * FROM lang_verify WHERE size = ? AND mtime = ?", (size or 0, mtime or 0))
    by = {r["idx"]: r for r in rows}
    changed = False
    for s in media.get("streams") or []:
        r = by.get(s.get("index"))
        if s.get("type") != "audio" or not r:
            continue
        tag = s.get("lang_tag") or s.get("language")
        if r["state"] == "wrong" and r["tag"] == tag:
            new = {"language": r["lang"], "lang_tag": tag,
                   "lang_check": {"m": "whisper", "lang": r["lang"], "p": r["p"], "at": r["at"], "v": langdetect.STAGE_VERSION}}
            if any(s.get(k) != v for k, v in new.items()):
                s.update(new)
                changed = True
        elif s.get("lang_tag"):
            s["language"] = s.pop("lang_tag")
            s.pop("lang_check", None)
            changed = True
    return changed


def _update_items(size: int, mtime: int) -> bool:
    changed = False
    for it in db.q("SELECT id, media_info FROM items WHERE size = ? AND mtime = ? AND media_info IS NOT NULL", (size, mtime)):
        mi = db.item_media_info(it)
        if apply_to(mi, size, mtime):
            db.ex("UPDATE items SET media_info = ? WHERE id = ?", (json.dumps(mi), it["id"]))
            changed = True
    return changed


def refresh_flags() -> None:
    conn = db.connect()
    try:
        langs.refresh_all(conn)
    finally:
        conn.close()


def store(job: dict, res: dict) -> bool:
    """Save a result. True if an entry of the library changed (flags have to be computed again)."""
    db.ex("""INSERT INTO lang_verify(size, mtime, idx, path, tag, lang, state, p, n, heard, why, at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
             ON CONFLICT(size, mtime, idx) DO UPDATE SET path = excluded.path, tag = excluded.tag, lang = excluded.lang, state = excluded.state,
             p = excluded.p, n = excluded.n, heard = excluded.heard, why = excluded.why, at = excluded.at WHERE lang_verify.state NOT IN ('keep', 'fixed')""",
          (job["size"], job["mtime"], job["index"], job["path"], job["tag"], res.get("lang"), res["state"], res.get("p"), res.get("n"),
           json.dumps(res.get("heard") or {}), res.get("why"), int(time.time())))
    return _update_items(job["size"], job["mtime"])


def set_keep(row_id: int, keep: bool) -> bool:
    """Admin: "Angabe der Datei behalten" (never overruled again) or back to the heard language."""
    r = db.q1("SELECT * FROM lang_verify WHERE id = ? AND state IN ('wrong', 'keep') AND lang IS NOT NULL", (row_id,))
    if not r:
        return False
    db.ex("UPDATE lang_verify SET state = ? WHERE id = ?", ("keep" if keep else "wrong", row_id))
    if _update_items(r["size"], r["mtime"]):
        refresh_flags()
    return True


def _track_numbers(rows: list[dict]) -> list[dict]:
    """"Tonspur 1, 2 …" as in the player (counted among the audio tracks) instead of the stream index."""
    for r in rows:
        streams = [s for s in db.item_media_info(r).get("streams") or [] if s.get("type") == "audio"]
        r.pop("media_info", None)
        r["track"] = next((n for n, s in enumerate(streams, 1) if s.get("index") == r["idx"]), r["idx"])
    return rows


_EPISODE = """i.id AS item_id, i.type, i.title, i.year, i.season_number, i.episode_number, i.media_info,
              CASE WHEN json_valid(i.extra) THEN json_extract(i.extra, '$.episode_end') END AS episode_end"""


def mislabelled() -> list[dict]:
    return _track_numbers(db.q(f"""SELECT v.id, v.idx, v.tag, v.lang, v.p, v.n, v.state, v.at, lower(i.path) LIKE '%.mkv' AS mkv, {_EPISODE}, COALESCE(sh.id, i.id) AS key, sh.title AS show_title
                   FROM lang_verify v JOIN items i ON i.size = v.size AND i.mtime = v.mtime AND i.missing = 0 AND i.type IN ('movie','episode','video')
                   LEFT JOIN items se ON se.id = i.parent_id AND i.type = 'episode' LEFT JOIN items sh ON sh.id = se.parent_id
                   WHERE v.state IN ('wrong', 'keep', 'fixed') AND v.lang IS NOT NULL
                   ORDER BY COALESCE(sh.title, i.title) COLLATE NOCASE, i.season_number, i.episode_number, v.idx"""))


def overview() -> dict:
    """For the page "Erkannte Sprachen": one entry per show/film, summed up here (some ten thousand tracks)."""
    todo = _todo
    todo = jobs() if todo is None or _dirty.is_set() else list(todo)
    names = {r["id"]: r for r in db.q(TITLES)}
    groups: dict[int, dict] = {}
    files: dict[int, set] = {}

    def group(item: int) -> dict:
        t = names[item]
        files.setdefault(t["key"], set()).add(item)
        return groups.setdefault(t["key"], {"id": t["key"], "type": t["kind"], "title": t["name"], "year": t["year"], "checked": 0, "open": 0, "open_subs": 0,
                                            "wrong": 0, "unclear": 0, "untagged": 0, "asked": 0, "why": {}, "tags": {}, "audio": {}, "subs": {}, "min_p": None, "at": 0})

    def count(d: dict, k: str) -> None:
        d[k] = d.get(k, 0) + 1

    def result(g: dict, kind: str, lang: str | None, tag: str | None, why: str | None, p: float | None, at: int | None) -> None:
        """One checked track; why is set when there was no clear result."""
        g["checked"] += 1
        g["at"] = max(g["at"], at or 0)
        if lang:
            count(g[kind], lang)
        if why:
            g["unclear"] += 1
            count(g["why"], why)
            count(g["tags"], tag or "")
        elif p is not None:
            g["min_p"] = p if g["min_p"] is None else min(g["min_p"], p)
    pending, sample = set(), {}
    for j in todo:
        if j["item"] not in names:
            continue
        g = group(j["item"])
        g["open"] += 1
        g["open_subs"] += j["kind"] == "text"
        g["asked"] += j["forced"]
        pending.add((j["item"], j["index"]))
        sample.setdefault(g["id"], j["path"])
    for r in db.q("""SELECT i.id, i.path, v.idx, v.state, v.tag, v.lang, v.why, v.p, v.at FROM lang_verify v
                     JOIN items i ON i.size = v.size AND i.mtime = v.mtime AND i.missing = 0 AND i.type IN ('movie','episode','video')"""):
        if (r["id"], r["idx"]) in pending:  # asked for again: open until the new result is there
            continue
        g = group(r["id"])
        sample.setdefault(g["id"], r["path"])
        result(g, "audio", r["lang"] if r["state"] in ("wrong", "fixed") else r["tag"], r["tag"], (r["why"] or "unsicher") if r["state"] == "unsure" else None, r["p"], r["at"])
        g["wrong"] += r["state"] == "wrong"
    for r in db.q("""SELECT id, path, media_info FROM items WHERE type IN ('movie','episode','video') AND missing = 0
                     AND media_info LIKE '%"lang_check"%'"""):
        for s in db.item_media_info(r).get("streams") or []:
            if not langdetect.own_result(s) or (r["id"], s.get("index")) in pending:
                continue
            lc, g = s["lang_check"], group(r["id"])
            sample.setdefault(g["id"], r["path"])
            result(g, "audio" if s.get("type") == "audio" else "subs", lc.get("lang"), None, None if lc.get("lang") else lc.get("why") or "unsicher", lc.get("p"), lc.get("at"))
            g["untagged"] += 1
    bad = shares.broken()
    for k, g in groups.items():
        g["files"] = len(files[k])
        g["blocked"] = shares.blocked_by(sample.get(k), bad)
    titles = sorted(groups.values(), key=lambda g: g["title"].lower())
    tot = {k: sum(g[k] for g in titles) for k in ("checked", "open", "open_subs", "wrong", "unclear")}
    return {"available": langdetect.available(),
            "state": {**state, "manual": bool(db.get_setting(RUN_KEY)) and bool(todo), "held": bool(db.get_setting(HOLD_KEY)),
                      "while_watching": bool(db.get_setting(PLAY_KEY)), "watching": watching(),
                      "waiting": sum(j["forced"] for j in todo)},
            "night": [serverconf.get("maint_start"), serverconf.get("maint_end")],
            "totals": {**tot, "titles": len(titles), "open_titles": sum(1 for g in titles if g["open"])}, "titles": titles, "wrong": mislabelled()}


def unclear(key: int) -> list[dict]:
    """Every track of a show/film without a clear result, with the reason (the row opened on the page)."""
    out = []
    for r in db.q(f"""SELECT {_EPISODE}, i.size, i.mtime FROM items i LEFT JOIN items se ON se.id = i.parent_id AND i.type = 'episode'
                     WHERE i.type IN ('movie','episode','video') AND i.missing = 0 AND (i.id = ? OR se.parent_id = ?)
                     ORDER BY i.season_number, i.episode_number, i.sort_title""", (key, key)):
        streams = db.item_media_info(r).get("streams") or []
        known = {v["idx"]: v for v in db.q("SELECT idx, tag, why, at FROM lang_verify WHERE size = ? AND mtime = ? AND state = 'unsure'", (r["size"] or 0, r["mtime"] or 0))}
        ep = {k: r[k] for k in ("item_id", "type", "title", "season_number", "episode_number", "episode_end")}
        for kind in ("audio", "subtitle"):
            for n, s in enumerate((s for s in streams if s.get("type") == kind), 1):
                lc, v = s.get("lang_check") or {}, known.get(s.get("index")) if kind == "audio" else None
                if v or (langdetect.own_result(s) and not lc.get("lang")):
                    out.append({**ep, "kind": kind, "track": n, "tag": v["tag"] if v else None, "why": (v or lc).get("why") or "unsicher", "at": (v or lc).get("at")})
    return out


# ------------------------------------------------------------------ what is to be checked

def request(item: dict) -> int:
    """"Tonsprache prüfen" / "Neu prüfen": film, episode, season or show. Number of files queued (kept after a restart)."""
    ids = [item["id"]] if item["type"] in ("movie", "episode", "video") else [r["id"] for r in db.q(
        "SELECT id FROM items WHERE type = 'episode' AND missing = 0 AND path IS NOT NULL AND "
        + ("parent_id = ?" if item["type"] == "season" else "parent_id IN (SELECT id FROM items WHERE parent_id = ? AND type = 'season')"), (item["id"],))]
    with db.cursor() as conn:
        conn.executemany("INSERT OR IGNORE INTO lang_queue(item_id, at) VALUES(?, ?)", [(i, int(time.time())) for i in ids])
    db.set_setting(HOLD_KEY, None)
    _retry.set()
    _dirty.set()
    return len(ids)


def start_all() -> None:
    """"Jetzt prüfen": everything that is open, also outside the maintenance window."""
    db.set_setting(HOLD_KEY, None)
    db.set_setting(RUN_KEY, "1")
    _retry.set()  # wakes the thread; the queue itself is unchanged


def stop_all() -> None:
    """"Anhalten": nothing runs until the next start by hand or the next maintenance window. Results and queue stay."""
    db.set_setting(RUN_KEY, None)
    db.set_setting(HOLD_KEY, "1")


def kick() -> None:
    """After a scan: look for new and changed files."""
    _dirty.set()


# every film/episode/video with the title it is listed under: the show, else itself
TITLES = """SELECT i.id, COALESCE(sh.id, i.id) AS key, COALESCE(sh.title, i.title) AS name, CASE WHEN sh.id IS NULL THEN i.type ELSE 'show' END AS kind,
                   CASE WHEN sh.id IS NULL THEN i.year ELSE sh.year END AS year
            FROM items i LEFT JOIN items se ON se.id = i.parent_id AND i.type = 'episode' LEFT JOIN items sh ON sh.id = se.parent_id
            WHERE i.type IN ('movie','episode','video') AND i.missing = 0"""


def jobs() -> list[dict]:
    since = int(db.get_setting("lang_verify_since") or 0)
    if not since:
        since = int(time.time())
        db.set_setting("lang_verify_since", str(since))
    known = {(r["size"], r["mtime"], r["idx"]): r["state"] for r in db.q("SELECT size, mtime, idx, state FROM lang_verify")}
    asked = {r["item_id"]: r["at"] for r in db.q("SELECT item_id, at FROM lang_queue")}
    done_at = {(r["size"], r["mtime"], r["idx"]): r["at"] for r in db.q("SELECT size, mtime, idx, at FROM lang_verify")} if asked else {}
    out, seen, open_items = [], set(), set()
    names = {r["id"]: r for r in db.q(TITLES)}
    for j in langdetect._jobs(asked):  # no tag in the file
        t = names[j["item"]]
        if j["forced"]:
            open_items.add(j["item"])
        out.append({**j, "key": t["key"], "title": t["name"], "new": True, "code": None})
    for r in db.q("""SELECT id, path, size, mtime, duration, added_at, media_info FROM items WHERE type IN ('movie','episode','video')
                     AND missing = 0 AND path IS NOT NULL AND size > 0 AND duration >= ? AND media_info LIKE '%"streams"%'""",
                  (MIN_DURATION,)) if langdetect.available() else []:
        for s in db.item_media_info(r).get("streams") or []:
            if s.get("type") != "audio" or (s.get("lang_check") and not s.get("lang_tag")):  # no tag in the file: langdetect's
                continue
            tag = s.get("lang_tag") or s.get("language")
            key = (r["size"], r["mtime"] or 0, s.get("index"))
            forced = r["id"] in asked and known.get(key) not in ("keep", "fixed") and done_at.get(key, 0) < asked[r["id"]]
            if not code(tag) or key in seen or (key in known and not forced):
                continue
            seen.add(key)
            if forced:
                open_items.add(r["id"])
            out.append({"item": r["id"], "kind": "tagged", "key": names[r["id"]]["key"], "title": names[r["id"]]["name"], "path": r["path"], "size": key[0], "mtime": key[1], "index": key[2], "tag": tag,
                        "code": code(tag), "duration": r["duration"], "forced": forced, "new": max(r["added_at"] or 0, r["mtime"] or 0) > since})
    finished = [(i,) for i in asked if i not in open_items]
    if finished:
        with db.cursor() as conn:
            conn.executemany("DELETE FROM lang_queue WHERE item_id = ?", finished)
    out.sort(key=lambda j: (not j["forced"], not j["new"], j["code"] != "de"))
    return out


def watching() -> bool:
    from . import streaming  # noqa: PLC0415
    now = time.time()
    return any(s["active"] or now - s["last_seen"] < IDLE_AFTER for s in streaming.active_sessions()) \
        or streaming.CountedFile.running > 0 or now - streaming.CountedFile.last < IDLE_AFTER \
        or bool(db.q1("SELECT 1 FROM progress WHERE updated_at > ? LIMIT 1", (int(now) - IDLE_AFTER,)))


def converting() -> bool:
    """A video is being converted for a viewer (not only repackaged): that needs the processor itself."""
    from . import streaming  # noqa: PLC0415
    now = time.time()
    return any(s["method"] == "transcode" and s["hw"] != "copy" and (s["active"] or now - s["last_seen"] < IDLE_AFTER) for s in streaming.active_sessions())


def must_pause() -> bool:
    return watching() and (not db.get_setting(PLAY_KEY) or converting())


def set_while_watching(on: bool) -> None:
    db.set_setting(PLAY_KEY, "1" if on else None)
    _retry.set()  # wakes the thread


def night() -> bool:
    h, s, e = time.localtime().tm_hour, serverconf.get("maint_start"), serverconf.get("maint_end")
    return s <= h < e if s < e else (h >= s or h < e)


# ------------------------------------------------------------------ background thread

class _Worker:
    """The listening process (low priority, own process group): gets one job per line, can be stopped at any moment."""

    def __init__(self):
        self.proc, self.gentle = None, False

    def run(self, job: dict, stop, gentle: bool = False) -> dict | None:
        """The result; None = stopped: somebody started watching, "Anhalten" or the server stops. gentle: with one core only."""
        if gentle != self.gentle:
            self.close()
            self.gentle = gentle
        if not self.proc or self.proc.poll() is not None:
            self.proc = subprocess.Popen(["nice", "-n", "15", sys.executable, "-m", "app.langverify"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, start_new_session=True, env={**os.environ, "LATERNA_LISTEN_THREADS": "1" if gentle else "2"}, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.proc.stdin.write((json.dumps(job) + "\n").encode())
        self.proc.stdin.flush()
        end = time.time() + JOB_LIMIT
        while time.time() < end:
            if select.select([self.proc.stdout], [], [], 2)[0]:
                line = self.proc.stdout.readline()
                if not line:
                    break
                try:
                    return json.loads(line)
                except ValueError:
                    continue
            if stop.is_set() or must_pause() or db.get_setting(HOLD_KEY):
                self.close()
                return None
        self.close()
        return {"state": "error", "why": "abgebrochen"}

    def close(self) -> None:
        if self.proc:
            try:
                os.killpg(self.proc.pid, signal.SIGKILL)  # with its ffmpeg
            except OSError:
                pass
            self.proc.wait()
            self.proc.stdin.close()
            self.proc.stdout.close()
            self.proc = None


def _nap(stop: threading.Event, seconds: int) -> None:
    """Wait, but notice a click ("Jetzt prüfen", "Neu prüfen") or a finished scan within two seconds."""
    end = time.time() + seconds
    while time.time() < end and not (stop.wait(2) or _dirty.is_set() or _retry.is_set()):
        pass


def _changed(job: dict) -> bool:
    """The file is not the one in the library any more: the tag to compare with has to be read again first."""
    it = db.q1("SELECT size, mtime FROM items WHERE id = ?", (job["item"],))
    try:
        st = os.stat(job["path"])
    except OSError:
        return False  # the check itself finds out and tries again later
    return bool(it) and (st.st_size, int(st.st_mtime)) != (it["size"], it["mtime"] or 0)


def _idle(worker: _Worker, paused: bool = False) -> None:
    worker.close()
    state.update(running=False, paused=paused, title=None, key=None)


def loop(stop: threading.Event) -> None:
    global _todo
    stop.wait(60)  # shares connect first
    worker, failed, errors, flags_due, was_night = _Worker(), {}, 0, 0.0, night()
    reread: dict[int, float] = {}
    while not stop.is_set():
        try:
            if _dirty.is_set() or _todo is None:
                _dirty.clear()
                _todo = None  # building takes a moment: the page must not show the old queue meanwhile
                _todo = jobs()
            if _retry.is_set():
                _retry.clear()
                failed, errors = {}, 0
            now, dark = time.time(), night()
            if dark and not was_night:  # "Anhalten" holds until the next maintenance window
                db.set_setting(HOLD_KEY, None)
            was_night = dark
            failed = {k: t for k, t in failed.items() if now - t < RETRY_AFTER}
            held, run, bad = bool(db.get_setting(HOLD_KEY)), bool(db.get_setting(RUN_KEY)), shares.broken()
            job = None if held else next((j for j in _todo if (j["forced"] or j["new"] or dark or run) and (j["path"], j["index"]) not in failed
                                          and not shares.blocked_by(j["path"], bad)), None)
            if run and job is None and not bad:  # all done (or not readable now): the next night goes on with the rest
                db.set_setting(RUN_KEY, None)
            busy = job is not None and must_pause()
            if flags_due and (job is None or busy or now > flags_due):
                refresh_flags()
                flags_due = 0.0
            if job is None or busy:
                _idle(worker, paused=busy)
                _nap(stop, 10 if busy else 30)
                continue
            if _changed(job):
                if time.time() - reread.get(job["item"], 0) < 600:  # still being written
                    failed[(job["path"], job["index"])] = time.time()
                    continue
                reread[job["item"]] = time.time()
                from . import scanner  # noqa: PLC0415
                scanner.reread(job["item"])
                refresh_flags()
                _dirty.set()
                continue
            state.update(running=True, paused=False, title=job["title"], key=job["key"])
            gentle = watching()
            res = worker.run(job, stop, gentle)
            if gentle and res is not None:
                stop.wait(BREAK)
            if res is None:
                continue
            if "error" in (res.get("state"), res.get("method")):  # NAS gone, file just being replaced …: later again
                failed[(job["path"], job["index"])] = time.time()
                errors += 1
                if errors >= 5:
                    errors = 0
                    _idle(worker)
                    _nap(stop, 600)
                continue
            errors = 0
            if job["kind"] == "tagged":
                changed = store(job, res)
                if res["state"] == "wrong":
                    log.info("Tonspur falsch beschriftet: %s, Spur %s: Datei sagt %s, gesprochen wird %s (%s)", job["path"], job["index"], job["tag"],
                             res["lang"], res.get("heard"))
            else:
                changed = langdetect._apply({**res, "item": job["item"], "index": job["index"]})
            _todo.remove(job)
            if changed:
                flags_due = flags_due or (time.time() + (0 if job["forced"] else 120))
            if job["forced"] and not any(j["item"] == job["item"] and j["forced"] for j in _todo):
                db.ex("DELETE FROM lang_queue WHERE item_id = ?", (job["item"],))
        except Exception:  # noqa: BLE001
            log.exception("Prüfung der Tonsprache fehlgeschlagen")
            _idle(worker)
            stop.wait(60)
            _dirty.set()
    worker.close()


# ------------------------------------------------------------------ worker process (python -m app.langverify, jobs on stdin)

def check(job: dict, models: dict) -> dict:
    """First up to five excerpts, until two confirm the tag; the other ten only when they name another language."""
    tag, clips, votes = job["code"], [], []
    with open(job["path"], "rb") as f:  # raises (= try again later) while the share is not connected
        f.read(1)

    def listen(points, clip) -> bool:
        for x in points:
            c = clip(job, x)
            if c is None:
                continue
            clips.append(c)
            votes.extend(langdetect._vote(models["base"](), [c]))
            sure = Counter(lang for lang, p in votes if p >= SURE)
            if sure.get(tag, 0) >= 2 and sure[tag] * 2 > sum(sure.values()):
                return True
        return False
    if listen(langdetect.SAMPLES, langdetect._clip):
        return judge([v for v in votes if v[0] == tag], tag)
    if not clips and listen(langdetect.FIXED_SECONDS, langdetect._clip_at):  # stated length wrong (DVD .VOB)
        return judge([v for v in votes if v[0] == tag], tag)
    if not clips:
        return {"state": "unsure", "why": "Ton nicht lesbar", "n": 0}
    other = Counter(lang for lang, p in votes if p >= SURE and lang != tag)
    if not other or other.most_common(1)[0][1] < 2:
        return judge(votes, tag)
    if len(clips) <= len(langdetect.SAMPLES) and listen(langdetect.MORE_SAMPLES, langdetect._clip):
        return judge([v for v in votes if v[0] == tag], tag)
    res = judge(votes, tag)
    if res["state"] == "wrong" and os.path.isdir(langdetect.BIG_MODEL_DIR):
        second = judge(langdetect._vote(models["small"](), clips), tag)
        if second["state"] != "wrong" or second["lang"] != res["lang"]:
            return {**res, "state": "unsure", "lang": None, "why": "unsicher (größeres Modell ist anderer Meinung)"}
    return res


def _worker() -> None:
    loaded: dict = {}

    def get(path: str):
        if path not in loaded:
            from faster_whisper import WhisperModel  # noqa: PLC0415
            loaded[path] = WhisperModel(path, device="cpu", compute_type="int8", cpu_threads=int(os.environ.get("LATERNA_LISTEN_THREADS") or 2))
        return loaded[path]
    ident: list = []

    def text(job: dict) -> dict:
        if not ident:
            from py3langid.langid import MODEL_FILE, LanguageIdentifier  # noqa: PLC0415
            ident.append(LanguageIdentifier.from_pickled_model(MODEL_FILE, norm_probs=True))
        return langdetect._text(ident[0], job)
    models = {"base": lambda: get(langdetect.MODEL_DIR), "small": lambda: get(langdetect.BIG_MODEL_DIR)}
    for line in sys.stdin:
        try:
            job = json.loads(line)
            with open(job["path"], "rb") as f:  # raises (= try again later) while the share is not connected
                f.read(1)
            res = check(job, models) if job["kind"] == "tagged" else text(job) if job["kind"] == "text" else langdetect._audio(models, job)
        except Exception as e:  # noqa: BLE001
            res = {"state": "error", "why": str(e)[:200]}
        print(json.dumps(res), flush=True)


if __name__ == "__main__":
    _worker()
