"""Audio tracks with a WRONG language tag: listens to tagged tracks too and compares with the tag.

Some releases tag an English track as "ger". Then flags, track names and the automatic language choice are wrong.
Tracks tagged German come first, then the others. Judged far more strictly than untagged tracks (app/langdetect.py):
- the tag is confirmed as soon as two excerpts say so (most files: two or three short reads, done);
- it is overruled only after 15 excerpts, when at least 8 are clear, 90 % of them name the same other language and at
  most one the tagged one - and the larger "small" model comes to the same result on all of them;
- music, hardly any speech, two languages, easily confused languages (Norwegian/Danish …): the file's tag stays.
Results are kept in lang_verify by size + modification time + stream, so they survive rescans, renames and a rebuilt
entry; every file is checked once. The stream entry in items.media_info gets the heard language as "language" and the
file's own tag as "lang_tag"; the video file is never touched.
New/changed files and those an admin asked for are checked at any time, the existing collection only inside the
maintenance window - one track after the other, never while somebody is watching (a running check is stopped at once and
done again later)."""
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

from . import db, langdetect, langs, serverconf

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
JOB_LIMIT = 1200
RETRY_AFTER = 6 * 3600  # file not readable right now
state = {"running": False, "paused": False, "title": None, "pending": None, "waiting": 0, "done": 0, "found": 0}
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
             p = excluded.p, n = excluded.n, heard = excluded.heard, why = excluded.why, at = excluded.at WHERE lang_verify.state != 'keep'""",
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


def mislabelled() -> list[dict]:
    return db.q("""SELECT v.id, v.idx, v.tag, v.lang, v.p, v.n, v.state, v.heard, v.at, i.id AS item_id, i.type, i.title, i.year, i.season_number,
                          i.episode_number, CASE WHEN json_valid(i.extra) THEN json_extract(i.extra, '$.episode_end') END AS episode_end, sh.title AS show_title
                   FROM lang_verify v JOIN items i ON i.size = v.size AND i.mtime = v.mtime AND i.missing = 0 AND i.type IN ('movie','episode','video')
                   LEFT JOIN items se ON se.id = i.parent_id AND i.type = 'episode' LEFT JOIN items sh ON sh.id = se.parent_id
                   WHERE v.state IN ('wrong', 'keep') AND v.lang IS NOT NULL
                   ORDER BY COALESCE(sh.title, i.title) COLLATE NOCASE, i.season_number, i.episode_number, v.idx""")


# ------------------------------------------------------------------ what is to be checked

def request(item: dict) -> int:
    """Admin button "Tonsprache prüfen": film, episode, season or show. Number of files queued (kept after a restart)."""
    ids = [item["id"]] if item["type"] in ("movie", "episode", "video") else [r["id"] for r in db.q(
        "SELECT id FROM items WHERE type = 'episode' AND missing = 0 AND path IS NOT NULL AND "
        + ("parent_id = ?" if item["type"] == "season" else "parent_id IN (SELECT id FROM items WHERE parent_id = ? AND type = 'season')"), (item["id"],))]
    with db.cursor() as conn:
        conn.executemany("INSERT OR IGNORE INTO lang_queue(item_id, at) VALUES(?, ?)", [(i, int(time.time())) for i in ids])
    _dirty.set()
    return len(ids)


def kick() -> None:
    """After a scan: look for new and changed files."""
    _dirty.set()


def jobs() -> list[dict]:
    since = int(db.get_setting("lang_verify_since") or 0)
    if not since:
        since = int(time.time())
        db.set_setting("lang_verify_since", str(since))
    known = {(r["size"], r["mtime"], r["idx"]): r["state"] for r in db.q("SELECT size, mtime, idx, state FROM lang_verify")}
    asked = {r["item_id"]: r["at"] for r in db.q("SELECT item_id, at FROM lang_queue")}
    done_at = {(r["size"], r["mtime"], r["idx"]): r["at"] for r in db.q("SELECT size, mtime, idx, at FROM lang_verify")} if asked else {}
    out, seen, open_items = [], set(), set()
    for r in db.q("""SELECT id, title, path, size, mtime, duration, added_at, media_info FROM items WHERE type IN ('movie','episode','video')
                     AND missing = 0 AND path IS NOT NULL AND size > 0 AND duration >= ? AND media_info LIKE '%"streams"%'""", (MIN_DURATION,)):
        for s in db.item_media_info(r).get("streams") or []:
            if s.get("type") != "audio" or (s.get("lang_check") and not s.get("lang_tag")):  # no tag in the file: langdetect's
                continue
            tag = s.get("lang_tag") or s.get("language")
            key = (r["size"], r["mtime"] or 0, s.get("index"))
            forced = r["id"] in asked and known.get(key) != "keep" and done_at.get(key, 0) < asked[r["id"]]
            if not code(tag) or key in seen or (key in known and not forced):
                continue
            seen.add(key)
            if forced:
                open_items.add(r["id"])
            out.append({"item": r["id"], "title": r["title"], "path": r["path"], "size": key[0], "mtime": key[1], "index": key[2], "tag": tag,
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


def night() -> bool:
    h, s, e = time.localtime().tm_hour, serverconf.get("maint_start"), serverconf.get("maint_end")
    return s <= h < e if s < e else (h >= s or h < e)


# ------------------------------------------------------------------ background thread

class _Worker:
    """The listening process (low priority, own process group): gets one job per line, can be stopped at any moment."""

    def __init__(self):
        self.proc = None

    def run(self, job: dict, stop) -> dict | None:
        """The result; None = stopped because somebody started watching (or the server stops)."""
        if not self.proc or self.proc.poll() is not None:
            self.proc = subprocess.Popen(["nice", "-n", "15", sys.executable, "-m", "app.langverify"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                         stderr=subprocess.DEVNULL, start_new_session=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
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
            if stop.is_set() or watching():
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


def loop(stop: threading.Event) -> None:
    if not langdetect.available():
        return
    stop.wait(60)
    worker, todo, failed, errors, flags_due = _Worker(), [], {}, 0, 0.0
    while not stop.is_set():
        try:
            if _dirty.is_set() or state["pending"] is None:
                _dirty.clear()
                todo = jobs()
            now = time.time()
            failed = {k: t for k, t in failed.items() if now - t < RETRY_AFTER}
            ready = [j for j in todo if (j["path"], j["index"]) not in failed]
            job = next((j for j in ready if j["forced"] or j["new"] or night()), None)
            state.update(pending=len(todo), waiting=sum(j["forced"] for j in todo), paused=False)
            busy = job is not None and (watching() or langdetect.state["running"] and not job["forced"])
            if flags_due and (job is None or busy or now > flags_due):
                refresh_flags()
                flags_due = 0.0
            if job is None or busy:
                worker.close()
                state.update(running=False, title=None, paused=busy)
                for _ in range(15):  # a click on "Tonsprache prüfen" is noticed within two seconds
                    if stop.wait(2) or (_dirty.is_set() and not busy):
                        break
                continue
            state.update(running=True, title=job["title"])
            res = worker.run(job, stop)
            if res is None:
                continue
            if res["state"] == "error":  # NAS gone, file just being replaced …: later again
                failed[(job["path"], job["index"])] = time.time()
                errors += 1
                if errors >= 5:
                    worker.close()
                    state.update(running=False, title=None)
                    stop.wait(600)
                continue
            errors = 0
            todo.remove(job)
            state["done"] += 1
            if res["state"] == "wrong":
                state["found"] += 1
                log.info("Tonspur falsch beschriftet: %s, Spur %s: Datei sagt %s, gesprochen wird %s (%s)", job["path"], job["index"], job["tag"],
                         res["lang"], res.get("heard"))
            if store(job, res):
                flags_due = flags_due or (time.time() + (0 if job["forced"] else 120))
            if job["forced"] and not any(j["item"] == job["item"] for j in todo):
                db.ex("DELETE FROM lang_queue WHERE item_id = ?", (job["item"],))
        except Exception:  # noqa: BLE001
            log.exception("Prüfung der Tonsprache fehlgeschlagen")
            worker.close()
            state.update(running=False, title=None)
            stop.wait(300)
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
            loaded[path] = WhisperModel(path, device="cpu", compute_type="int8", cpu_threads=2)
        return loaded[path]
    models = {"base": lambda: get(langdetect.MODEL_DIR), "small": lambda: get(langdetect.BIG_MODEL_DIR)}
    for line in sys.stdin:
        try:
            res = check(json.loads(line), models)
        except Exception as e:  # noqa: BLE001
            res = {"state": "error", "why": str(e)[:200]}
        print(json.dumps(res), flush=True)


if __name__ == "__main__":
    _worker()
