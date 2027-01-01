"""Intro and credits detection for series ("Intro überspringen", "Abspann überspringen").

Episodes of one season share the same opening and closing music. ffmpeg's chromaprint muxer turns the first and
the last minutes of every episode into an audio fingerprint (one 32-bit value per ~0.124 s); two episodes are then
compared: the longest stretch of near-identical fingerprints at the start is the intro, at the end the credits.
Results are kept in the 'segments' table and handed to the players with the item."""
import json
import logging
import os
import re
import struct
import subprocess
import threading
import time

from . import db

log = logging.getLogger("laterna.segments")
STEP = 0.1238  # seconds per fingerprint value (chromaprint: 4096-sample frames, 1365-sample hop at 11025 Hz)
INTRO_WINDOW = 600.0  # analysed seconds at the start / end of an episode (capped at a quarter of the runtime)
CREDITS_WINDOW = 480.0
INTRO_MIN, INTRO_MAX = 15.0, 200.0  # plausible intro length
CREDITS_MIN = 20.0
_lock = threading.Lock()
state = {"running": False, "show": None, "done": 0, "total": 0}
_asked: list[tuple[int, int]] = []  # "Neu erkennen": (ticket, show id), done before everything else
_asked_lock = threading.Lock()
_results: dict[int, dict] = {}  # show id -> outcome of the last "Neu erkennen", for the page
_ticket = 0


def _window(duration: float, want: float) -> float:
    return max(60.0, min(want, duration / 4))


def fingerprint(path: str, start: float, length: float, audio_index: int | None = None) -> list[int]:
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error"]
    if length > 1200:  # a whole episode (recap detection): read gently, a stream from the same NAS keeps its bandwidth
        cmd += ["-readrate", "30"]
    cmd += ["-ss", f"{start:.2f}", "-t", f"{length:.2f}", "-i", path]
    if audio_index is not None:
        cmd += ["-map", f"0:{audio_index}"]
    cmd += ["-vn", "-sn", "-dn", "-ac", "1", "-ar", "11025", "-f", "chromaprint", "-fp_format", "raw", "-"]
    try:
        # a window of a 4K file means gigabytes over the network (the picture is read along): 5 minutes were too short
        out = subprocess.run(cmd, capture_output=True, timeout=1800 if length > 1200 else max(300, int(length * 2))).stdout
    except (subprocess.SubprocessError, OSError) as e:
        log.warning("Fingerabdruck fehlgeschlagen für %s: %s", path, e)
        return []
    n = len(out) // 4
    return list(struct.unpack(f"<{n}I", out[:n * 4])) if n else []


def _cached(item_id: int, part: str, start: float, length: float, path: str, audio_index: int | None = None) -> list[int]:
    row = db.q1("SELECT data FROM fingerprints WHERE item_id = ? AND part = ? AND ABS(length - ?) < 1", (item_id, part, length))
    if row:
        n = len(row["data"]) // 4
        return list(struct.unpack(f"<{n}I", row["data"][:n * 4]))
    if not os.path.exists(path):  # share not mounted: do not start ffmpeg for thousands of missing files
        return []
    fp = fingerprint(path, start, length, audio_index)
    if fp:
        db.ex("INSERT OR REPLACE INTO fingerprints(item_id, part, length, data) VALUES(?,?,?,?)", (item_id, part, length, struct.pack(f"<{len(fp)}I", *fp)))
    return fp


def _longest_run(a: list[int], b: list[int], shift: int, max_gap: int = 10) -> tuple[int, int, float] | None:
    """Longest stretch (in A indices) where A[i] and B[i+shift] differ in at most 6 bits, tolerating short gaps."""
    lo, hi = max(0, -shift), min(len(a), len(b) - shift)
    best = None
    run_start, last_hit, hits = None, None, 0
    for i in range(lo, hi):
        if ((a[i] ^ b[i + shift]).bit_count()) <= 6:
            if run_start is None:
                run_start, hits = i, 0
            last_hit = i; hits += 1
        elif run_start is not None and i - last_hit > max_gap:
            length = last_hit - run_start + 1
            if length > 0 and hits / length >= 0.6 and (best is None or length > best[1] - best[0]):
                best = (run_start, last_hit + 1, hits / length)
            run_start = None
    if run_start is not None:
        length = last_hit - run_start + 1
        if hits / length >= 0.6 and (best is None or length > best[1] - best[0]):
            best = (run_start, last_hit + 1, hits / length)
    return best


def common(a: list[int], b: list[int], min_seconds: float) -> tuple[int, int, int] | None:
    """(start, end, shift): the longest common stretch of two fingerprints, in A indices; None if shorter than
    min_seconds. Candidate offsets are found by voting with exact matches, then verified bit by bit."""
    if not a or not b:
        return None
    pos: dict[int, list[int]] = {}
    for i, v in enumerate(a):
        pos.setdefault(v, []).append(i)
    votes: dict[int, int] = {}
    flips = [1 << k for k in range(32)]
    for j, v in enumerate(b):
        # exact values and values one bit apart: the same music from another release (other codec / mix) rarely gives
        # identical 32-bit values, but mostly ones that differ in a single bit
        for w in [v] + [v ^ f for f in flips]:
            hits = pos.get(w)
            if hits and len(hits) <= 40:  # frequent values (silence) carry no information
                for i in hits:
                    votes[j - i] = votes.get(j - i, 0) + 1
    best = None
    for shift, _ in sorted(votes.items(), key=lambda x: -x[1])[:15]:
        run = _longest_run(a, b, shift)
        if run and (best is None or run[1] - run[0] > best[1] - best[0]):
            best = (run[0], run[1], shift)
    if best and (best[1] - best[0]) * STEP >= min_seconds:
        return best
    return None


def _save(item_id: int, kind: str, start: float | None, end: float | None) -> None:
    db.ex("INSERT OR REPLACE INTO segments(item_id, kind, start, end, source, updated_at) VALUES(?,?,?,?,'auto',?)", (item_id, kind, start, end, db.now()))


_CH_RECAP = re.compile(r"recap|previously|zuvor bei|bisher geschah|was bisher|r(?:ü|ue|ã¼)ckblick|zusammenfassung", re.I)
_CH_INTRO = re.compile(r"^(?:intro|opening|opening credits|opening titles|vorspann|titelsequenz|title sequence|opencreditstart|main titles?)$", re.I)
_CH_CREDITS = re.compile(r"^(?:credits|end credits|closing credits|endcredits|abspann|ending|outro)$", re.I)


def from_chapters(media: dict, duration: float) -> dict:
    """Recap / intro / credits from chapter names the release brings along ("Recap", "Vorspann", "Credits", "Abspann" ...)."""
    ch = sorted(media.get("chapters") or [], key=lambda c: float(c.get("start") or 0))
    out: dict = {}
    for i, c in enumerate(ch):
        title = (c.get("title") or "").strip()
        start = float(c.get("start") or 0)
        end = float(ch[i + 1].get("start") or 0) if i + 1 < len(ch) else duration
        if duration:
            end = min(end, duration)
        # cut releases sometimes keep the chapters of the longer source: a "Credits" chapter after the end of the file
        # would hide the detected credits (and the next-episode card would only come in the last seconds)
        if not title or end <= start or (duration and start >= duration - 1):
            continue
        if "recap" not in out and _CH_RECAP.search(title) and 5 <= end - start <= 420 and start < 600:
            out["recap"] = {"start": round(start, 1), "end": round(end, 1)}
        elif "intro" not in out and _CH_INTRO.match(title) and 5 <= end - start <= 240 and start < 900:
            out["intro"] = {"start": round(start, 1), "end": round(end, 1)}
        elif "credits" not in out and _CH_CREDITS.match(title) and duration and start > duration * 0.5:
            out["credits"] = {"start": round(start, 1), "end": round(duration, 1)}
    return out


def for_item(item_id: int) -> dict:
    """Skip marks for the players: chapters of the file first (set by the release, exact), then the audio detection."""
    item = db.q1("SELECT media_info, duration, type, parent_id FROM items WHERE id = ?", (item_id,))
    out = from_chapters(db.item_media_info(item), float(item["duration"] or 0)) if item else {}
    for r in db.q("SELECT kind, start, end FROM segments WHERE item_id = ? AND kind IN ('intro','credits','recap')", (item_id,)):
        out.setdefault(r["kind"], {"start": r["start"], "end": r["end"]})
    if item and "credits" not in out and item["type"] == "episode" and item["parent_id"]:
        est = _credits_estimate(item["parent_id"], float(item["duration"] or 0))
        if est:
            out["credits"] = est
    return out


CREDITS_EST_SPREAD = 8.0  # the other episodes must agree within this many seconds


def _credits_estimate(season_id: int, duration: float) -> dict | None:
    """No credits mark for this episode (another release, other credits music): in most seasons the credits are the same
    length everywhere, so they are assumed at the same distance from the end as in the episodes where they were found.
    Marked "estimated" - the players show the next-episode card there, but only jump at the real end of the file."""
    if duration < 300:
        return None
    rows = db.q("SELECT i.duration, s.start FROM segments s JOIN items i ON i.id = s.item_id WHERE i.parent_id = ? "
                "AND s.kind = 'credits' AND s.start IS NOT NULL AND i.duration > 0", (season_id,))
    tails = sorted(r["duration"] - r["start"] for r in rows if 10 <= r["duration"] - r["start"] <= 240)
    if len(tails) < 2 or tails[-1] - tails[0] > CREDITS_EST_SPREAD:
        return None
    return {"start": round(duration - tails[len(tails) // 2], 1), "end": duration, "estimated": True}


def detect_season(season_id: int, force: bool = False) -> dict:
    eps = db.q("SELECT * FROM items WHERE parent_id = ? AND type = 'episode' AND missing = 0 AND path IS NOT NULL AND duration > 120 ORDER BY episode_number", (season_id,))
    if len(eps) < 2:
        return {"episodes": len(eps), "intro": 0, "credits": 0}
    if not force:
        done = {r["item_id"] for r in db.q(f"SELECT item_id FROM segments WHERE item_id IN ({','.join('?' * len(eps))})", [e["id"] for e in eps])}
        if all(e["id"] in done for e in eps):
            return {"episodes": len(eps), "skipped": True}
    found = {"intro": 0, "credits": 0, "unread": 0}
    # compare the SAME audio language in every episode: a season assembled from different releases often has another
    # default track per file (Czech first in one, German in the next) and the fingerprints would never match
    def norm(lang):
        lang = (lang or "und").lower()[:3]
        return {"deu": "ger", "en": "eng", "de": "ger"}.get(lang, lang)
    tracks = {e["id"]: [st for st in db.item_media_info(e).get("streams", []) if st["type"] == "audio"] for e in eps}
    shared = set.intersection(*[{norm(st.get("language")) for st in tracks[e["id"]]} or {"und"} for e in eps])
    lang = next((x for x in ("ger", "eng") if x in shared), sorted(shared)[0] if shared else None)
    amap = {e["id"]: next((st["index"] for st in tracks[e["id"]] if norm(st.get("language")) == lang), None) for e in eps}
    for kind, want, min_len in (("intro", INTRO_WINDOW, INTRO_MIN), ("credits", CREDITS_WINDOW, CREDITS_MIN)):
        fps = {}
        for e in eps:
            win = _window(e["duration"], want)
            start = 0.0 if kind == "intro" else max(0.0, e["duration"] - win)
            part = f"{kind}:{lang}" if lang and amap[e["id"]] is not None else kind
            fps[e["id"]] = (start, _cached(e["id"], part, start, win, e["path"], amap[e["id"]] if part != kind else None))
            state["step"] = state.get("step", 0) + 1  # progress within the show (page "Intro & Abspann")
        # a file that could not be read (share not mounted, file renamed) has no fingerprint: nothing may be marked
        # "analysed, nothing found" then - its neighbours lack a partner too - so the season is tried again next time
        unread = [e for e in eps if not fps[e["id"]][1]]
        found["unread"] = max(found["unread"], len(unread))
        if unread:
            log.warning("Intro/Abspann: %d Datei(en) nicht lesbar, Staffel bleibt offen (z. B. %s)", len(unread), unread[0]["path"])
        results: dict[int, tuple[float, float]] = {}
        for i, e in enumerate(eps):
            # compare with the next episodes; the best (longest) stretch wins
            for other in eps[i + 1:i + 4]:
                a_start, a = fps[e["id"]]; b_start, b = fps[other["id"]]
                run = common(a, b, min_len)
                if not run:
                    continue
                for item, base, s, t in ((e, a_start, run[0], run[1]), (other, b_start, run[0] + run[2], run[1] + run[2])):
                    seg = (base + s * STEP, base + t * STEP)
                    if kind == "intro" and (seg[1] - seg[0] > INTRO_MAX or seg[0] > 480):
                        continue
                    if kind == "credits":
                        seg = (seg[0], item["duration"])  # the credits run to the end of the file
                    cur = results.get(item["id"])
                    if cur is None or seg[1] - seg[0] > cur[1] - cur[0]:
                        results[item["id"]] = seg
        for e in eps:
            seg = results.get(e["id"])
            if seg:
                _save(e["id"], kind, round(seg[0], 1), round(seg[1], 1)); found[kind] += 1
            elif not unread and not db.q1("SELECT 1 FROM segments WHERE item_id = ? AND kind = ?", (e["id"], kind)):
                _save(e["id"], f"no_{kind}", None, None)  # analysed, nothing found: not tried again until forced
    try:
        found["recap"] = detect_recaps(eps, lang, amap, force)
    except Exception:  # noqa: BLE001
        log.exception("Rückblick-Erkennung fehlgeschlagen")
    return {"episodes": len(eps), **found}


RECAP_SEARCH = 360.0   # a recap ("Was bisher geschah") lies in the first six minutes ...
RECAP_MAX_START = 60.0  # ... and begins within the first minute
CLIP_MIN = 20           # fingerprint values (~2.5 s): shortest clip that counts


def _cached_any(item_id: int, kind: str) -> list[int]:
    """A fingerprint that was made earlier for this window (with or without language part)."""
    row = db.q1("SELECT data FROM fingerprints WHERE item_id = ? AND (part = ? OR part LIKE ?) ORDER BY part DESC", (item_id, kind, kind + ":%"))
    if not row:
        return []
    n = len(row["data"]) // 4
    return list(struct.unpack(f"<{n}I", row["data"][:n * 4]))


def _clips(a: list[int], b: list[int], limit: int) -> list[tuple[int, int]]:
    """All stretches (A indices, starting before `limit`) of at least CLIP_MIN values that also occur somewhere in B -
    a recap is a row of short scenes from earlier episodes, each at its own offset."""
    if not a or not b:
        return []
    pos: dict[int, list[int]] = {}
    for j, v in enumerate(b):
        pos.setdefault(v, []).append(j)
    flips = [1 << k for k in range(32)]
    votes: dict[int, int] = {}
    for i in range(min(limit, len(a))):
        for w in [a[i]] + [a[i] ^ f for f in flips]:
            hits = pos.get(w)
            if hits and len(hits) <= 20:
                for j in hits:
                    votes[j - i] = votes.get(j - i, 0) + 1
    out = []
    for shift, n in sorted(votes.items(), key=lambda x: -x[1])[:120]:
        if n < 6:
            break
        run = _longest_run(a[:limit + CLIP_MIN * 4], b, shift)
        if run and run[1] - run[0] >= CLIP_MIN and run[0] < limit:
            out.append((run[0], run[1]))
    out.sort()
    merged: list[list[int]] = []
    for s0, e0 in out:
        if merged and s0 <= merged[-1][1] + 8:
            merged[-1][1] = max(merged[-1][1], e0)
        else:
            merged.append([s0, e0])
    return [(m[0], m[1]) for m in merged]


def detect_recaps(eps: list[dict], lang: str | None, amap: dict, force: bool = False) -> int:
    """'Was bisher geschah': scenes of the previous episodes at the start. Cheap first: the opening of the episode against
    the end of the previous one (the cliffhanger is nearly always in the recap) - only with a hit are the two previous
    episodes read completely to find all scenes and the exact end of the recap."""
    found = 0
    limit = int(RECAP_SEARCH / STEP)
    for k in range(1, len(eps)):
        e = eps[k]
        if not force and db.q1("SELECT 1 FROM segments WHERE item_id = ? AND kind IN ('recap','no_recap')", (e["id"],)):
            continue
        a = _cached_any(e["id"], "intro")
        if not a:
            continue
        intro = db.q1("SELECT start, end FROM segments WHERE item_id = ? AND kind = 'intro'", (e["id"],))
        def usable(clips):  # the opening theme is shared by all episodes - it is not a recap
            if not intro:
                return clips
            lo, hi = (intro["start"] - 2) / STEP, (intro["end"] + 2) / STEP
            return [c for c in clips if c[1] <= lo or c[0] >= hi]
        prev = eps[k - 1]
        prev_end = _cached_any(prev["id"], "credits")
        if not prev_end:  # previous episode not readable: try again next time instead of "no recap"
            continue
        if not usable(_clips(a, prev_end, limit)):
            _save(e["id"], "no_recap", None, None)
            continue
        clips: list[tuple[int, int]] = []
        for p in eps[max(0, k - 2):k]:
            part = f"full:{lang}" if lang and amap.get(p["id"]) is not None else "full"
            full = _cached(p["id"], part, 0.0, float(p["duration"]), p["path"], amap.get(p["id"]) if part != "full" else None)
            if not full:
                break
            clips += usable(_clips(a, full, limit))
        else:
            full = True
        if not full:
            continue
        clips.sort()
        if clips:
            start, end = clips[0][0] * STEP, max(c[1] for c in clips) * STEP
            total = sum(c[1] - c[0] for c in clips) * STEP
            if start <= RECAP_MAX_START and 15 <= end - start <= RECAP_SEARCH and total >= 8:
                _save(e["id"], "recap", round(0.0 if start < 12 else start, 1), round(end, 1))  # the voice-over comes before the first scene
                found += 1
                continue
        _save(e["id"], "no_recap", None, None)
    return found


def detect_show(show_id: int, force: bool = False) -> dict:
    total = {"seasons": 0, "intro": 0, "credits": 0, "recap": 0, "episodes": 0, "unread": 0}
    # steps for the progress: start and end of every episode in seasons with something to compare
    n = db.q1("""SELECT COALESCE(SUM(c), 0) AS n FROM (SELECT COUNT(*) AS c FROM items e JOIN items s ON s.id = e.parent_id
                 WHERE s.parent_id = ? AND s.type = 'season' AND e.type = 'episode' AND e.missing = 0 AND e.path IS NOT NULL
                   AND e.duration > 120 GROUP BY s.id HAVING COUNT(*) >= 2)""", (show_id,))["n"]
    state.update({"step": 0, "steps": n * 2})
    for s in db.q("SELECT id FROM items WHERE parent_id = ? AND type = 'season' ORDER BY season_number", (show_id,)):
        r = detect_season(s["id"], force)
        total["seasons"] += 1; total["intro"] += r.get("intro", 0); total["credits"] += r.get("credits", 0); total["recap"] += r.get("recap", 0)
        total["episodes"] += r["episodes"]; total["unread"] += r.get("unread", 0)
    return total


def pending_shows(library_id: int | None = None) -> list[dict]:
    """Shows with episodes that were never analysed (an episode alone in its season has nothing to be compared with)."""
    lib = " AND e.library_id = ?" if library_id else ""
    return db.q(f"""SELECT DISTINCT sh.id, sh.title FROM items e JOIN items s ON s.id = e.parent_id JOIN items sh ON sh.id = s.parent_id
                    WHERE e.type = 'episode' AND e.missing = 0 AND e.path IS NOT NULL AND e.duration > 120{lib}
                      AND NOT EXISTS (SELECT 1 FROM segments g WHERE g.item_id = e.id) AND {_PEERS} >= 2""", (library_id,) if library_id else ())


# analysable episodes in the same season as e: detect_season compares within a season and needs at least two
_PEERS = """(SELECT COUNT(*) FROM items x WHERE x.parent_id = e.parent_id AND x.type = 'episode' AND x.missing = 0
             AND x.path IS NOT NULL AND x.duration > 120)"""


def overview() -> dict:
    """For the page "Intro & Abspann": per show how many episodes were analysed and what was found."""
    rows = db.q(f"""SELECT sh.id, sh.title, COUNT(*) AS episodes,
                         SUM(EXISTS(SELECT 1 FROM segments g WHERE g.item_id = e.id AND g.kind = 'intro')) AS intro,
                         SUM(EXISTS(SELECT 1 FROM segments g WHERE g.item_id = e.id AND g.kind = 'credits')) AS credits,
                         SUM(EXISTS(SELECT 1 FROM segments g WHERE g.item_id = e.id AND g.kind = 'recap')) AS recap,
                         SUM(NOT EXISTS(SELECT 1 FROM segments g WHERE g.item_id = e.id) AND {_PEERS} >= 2) AS open,
                         SUM(NOT EXISTS(SELECT 1 FROM segments g WHERE g.item_id = e.id) AND {_PEERS} < 2) AS single,
                         MAX((SELECT MAX(g.updated_at) FROM segments g WHERE g.item_id = e.id)) AS checked, MIN(e.path) AS sample
                  FROM items e JOIN items s ON s.id = e.parent_id JOIN items sh ON sh.id = s.parent_id
                  WHERE e.type = 'episode' AND e.missing = 0 AND e.path IS NOT NULL AND e.duration > 120
                  GROUP BY sh.id ORDER BY sh.sort_title, sh.title""")
    from . import shares
    bad = shares.broken()
    for r in rows:  # on a share that is not connected: nothing can be analysed now
        r["blocked"] = shares.blocked_by(r.pop("sample"), bad)
    tot = {k: sum(r[k] or 0 for r in rows) for k in ("episodes", "intro", "credits", "recap", "open", "single")}
    return {"state": {**state, "asked": [s for _, s in list(_asked)]}, "totals": {**tot, "shows": len(rows), "open_shows": sum(1 for r in rows if r["open"])}, "shows": rows}


def _sample_path(show_id: int) -> str | None:
    r = db.q1("""SELECT MIN(e.path) AS p FROM items e JOIN items s ON s.id = e.parent_id
                 WHERE s.parent_id = ? AND e.type = 'episode' AND e.missing = 0""", (show_id,))
    return r["p"] if r else None


def blocked(show_id: int) -> str | None:
    from . import shares
    return shares.blocked_by(_sample_path(show_id))


def resume() -> None:
    """After a restart: continue an interrupted detection with the shows it had not finished (the fingerprints made so
    far are kept, so the show it was in goes on quickly)."""
    raw = db.get_setting(RESUME_KEY)
    if not raw or state.get("running"):
        return
    try:
        d = json.loads(raw)
        ids = [int(x) for x in d.get("ids") or []]
    except (ValueError, TypeError):
        db.set_setting(RESUME_KEY, None)
        return
    if ids:
        log.info("Intro/Abspann: unterbrochene Erkennung wird fortgesetzt (%d Serie(n))", len(ids))
        detect_async(show_ids=ids, force=bool(d.get("force")))
    else:
        db.set_setting(RESUME_KEY, None)


def _marks(show_id: int) -> set:
    return {(r["item_id"], r["kind"], r["start"], r["end"]) for r in db.q(
        """SELECT g.item_id, g.kind, g.start, g.end FROM segments g JOIN items e ON e.id = g.item_id JOIN items s ON s.id = e.parent_id
           WHERE s.parent_id = ? AND g.kind IN ('intro', 'credits', 'recap')""", (show_id,))}


def ask(show_id: int) -> int:
    """"Neu erkennen" for one show: next in line, also while a detection is running. The ticket finds the result in result()."""
    global _ticket
    with _asked_lock:
        _ticket += 1
        ticket = _ticket
        if all(s != show_id for _, s in _asked):
            _asked.append((ticket, show_id))
        else:
            ticket = next(t for t, s in _asked if s == show_id)
    detect_async(show_ids=[])
    return ticket


def _do_asked() -> None:
    """All shows asked for by hand."""
    while True:
        with _asked_lock:
            if not _asked:
                return
            ticket, show_id = _asked[0]
        sh = db.q1("SELECT id, title FROM items WHERE id = ?", (show_id,))
        res = {"ticket": ticket, "title": sh["title"] if sh else "", "error": None}
        before = {k: state.get(k) for k in ("running", "show", "step", "steps")}
        try:
            old = _marks(show_id)
            state.update({"running": True, "show": res["title"]})
            t0 = time.time()
            r = detect_show(show_id, True)
            log.info("Intro/Abspann für %s neu erkannt: %s (%.0f s)", res["title"], r, time.time() - t0)
            new = _marks(show_id)
            count = {k: sum(1 for m in new if m[1] == k) for k in ("intro", "credits", "recap")}
            res.update(count, same=old == new, unread=r["unread"], episodes=r["episodes"])
        except Exception as e:  # noqa: BLE001
            log.exception("Intro-Erkennung fehlgeschlagen")
            res["error"] = str(e) or type(e).__name__
        finally:
            with _asked_lock:
                _results[show_id] = res
                _asked.pop(0)
            state.update(before)


def result(show_id: int, ticket: int) -> dict | None:
    """Outcome of ask(), None = not finished yet."""
    with _asked_lock:
        r = _results.get(show_id)
        if r and r["ticket"] >= ticket:
            return r
        if any(s == show_id for _, s in _asked):
            return None
    return {"ticket": ticket, "error": "Der Server wurde inzwischen neu gestartet – bitte noch einmal starten."}


def reopen_unread() -> int:
    """"Nothing found" without a fingerprint means the file could not be read back then (share missing): such episodes
    are open again, so the next run looks at them."""
    n = 0
    for kind in ("intro", "credits"):
        with db.cursor() as conn:
            n += conn.execute(f"""DELETE FROM segments WHERE kind = 'no_{kind}' AND NOT EXISTS
                (SELECT 1 FROM fingerprints f WHERE f.item_id = segments.item_id AND (f.part = '{kind}' OR f.part LIKE '{kind}:%'))""").rowcount
    if n:
        log.info("Intro/Abspann: %d Ergebnisse ohne gelesene Datei verworfen, die Folgen werden erneut untersucht", n)
    return n


RESUME_KEY = "segments_resume"


def detect_async(library_id: int | None = None, show_id: int | None = None, force: bool = False, show_ids: list[int] | None = None) -> bool:
    """Analyse in the background, one show after the other (runs after library scans). The shows still to do are kept
    in the settings: a restart or update in between continues with them (resume())."""
    def run():
        if not _lock.acquire(blocking=False):
            return
        try:
            _do_asked()
            if show_ids == []:  # only what was asked for by hand
                return
            reopen_unread()
            ids = show_ids or ([show_id] if show_id else None)
            shows = (db.q(f"SELECT id, title FROM items WHERE id IN ({','.join('?' * len(ids))})", ids) if ids
                     else pending_shows(library_id))
            from . import shares
            bad = shares.broken()
            if bad:  # shows on a share that is not connected wait until it is back
                shows = [sh for sh in shows if not shares.blocked_by(_sample_path(sh["id"]), bad)]
            state.update({"running": True, "done": 0, "total": len(shows)})
            for i, sh in enumerate(shows):
                _do_asked()  # by hand goes first
                db.set_setting(RESUME_KEY, json.dumps({"ids": [x["id"] for x in shows[i:]], "force": force}))
                state["show"] = sh["title"]
                t0 = time.time()
                r = detect_show(sh["id"], force)
                log.info("Intro/Abspann für %s: %s (%.0f s)", sh["title"], r, time.time() - t0)
                state["done"] += 1
        except Exception:  # noqa: BLE001
            log.exception("Intro-Erkennung fehlgeschlagen")
        finally:
            if show_ids != []:
                db.set_setting(RESUME_KEY, None)  # finished (a restart never gets here: then resume() continues)
            state.update({"running": False, "show": None})
            _lock.release()
            if _asked:  # asked for in the last moment, when this thread no longer looked
                detect_async(show_ids=[])
    threading.Thread(target=run, daemon=True, name="laterna-segments").start()
    return True
