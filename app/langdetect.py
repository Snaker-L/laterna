"""Spoken / written language of audio and subtitle tracks that carry no language tag.

Most releases tag their tracks ("ger", "eng"); some don't, and then the posters show no flag and the players can't pick
the preferred language. Only files without any flag (audio) or without any subtitle language are checked, and in them
only the untagged tracks:
- audio: five 30-second excerpts spread over the file go through Whisper's language detection (faster-whisper, "base"
  model, CPU). A language is taken when at least 3 excerpts name it with >= 80 % and at most one names another one
  confidently (a radio or TV playing English in a German film must not turn the track English).
- text subtitles (SRT/ASS/VTT): the text of the first 20 minutes goes through py3langid (>= 95 %, at least 300 letters).
- picture subtitles (PGS/DVD) would need OCR - not done.
The result is written into the stream entry of items.media_info ("language" plus "lang_check" with method and
confidence), so flags, track names and the automatic language choice use it like a real tag. The file is not touched.
A track that was checked without a clear result gets "lang_check" too and is not checked again; a new file (rescan
after a change) is probed again and therefore checked again.
The work runs in a separate low-priority process ("nice"), so the model's memory is freed afterwards and playback
keeps its CPU."""
import json
import logging
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections import Counter

from . import config, db, langs

log = logging.getLogger("laterna.langdetect")
MODEL_DIR = os.environ.get("LATERNA_WHISPER_MODEL", "/opt/whisper/base")
TEXT_SUBS = {"subrip", "ass", "ssa", "webvtt", "mov_text", "text"}
UNTAGGED = {"", "und", "unk", "mis", "zxx"}
SAMPLES = (0.15, 0.3, 0.5, 0.7, 0.85)
SAMPLE_LEN = 30
AUDIO_SURE, AUDIO_MIN_VOTES = 0.8, 3
TEXT_SURE, TEXT_MIN_LETTERS = 0.95, 300
# ISO 639-1 (what the detectors return) -> ISO 639-2/B (what the files and the players use)
TO3 = {"de": "ger", "en": "eng", "ja": "jpn", "fr": "fre", "es": "spa", "it": "ita", "pl": "pol", "hu": "hun", "pt": "por",
       "cs": "cze", "ru": "rus", "zh": "chi", "tr": "tur", "nl": "dut", "ko": "kor", "sv": "swe", "da": "dan", "no": "nor",
       "nn": "nor", "fi": "fin", "el": "gre", "ar": "ara", "he": "heb", "th": "tha", "hi": "hin", "te": "tel", "ta": "tam",
       "uk": "ukr"}
_lock = threading.Lock()
state = {"running": False, "done": 0, "total": 0, "found": 0}


def available() -> bool:
    return os.path.isdir(MODEL_DIR)


def _jobs() -> list[dict]:
    jobs = []
    audio_ok = available()
    for r in db.q("SELECT id, path, duration, media_info FROM items WHERE type IN ('movie','episode','video') AND missing = 0 "
                  "AND path IS NOT NULL AND media_info LIKE '%\"streams\"%'"):
        try:
            streams = json.loads(r["media_info"]).get("streams") or []
        except (ValueError, TypeError):
            continue
        # only files without any flag (no audio language, also none from the release name) / without any subtitle language
        no_flag = not langs.file_langs({"streams": streams}, r["path"])
        no_sub_lang = all((s.get("language") or "").strip().lower() in UNTAGGED for s in streams if s.get("type") == "subtitle")
        for s in streams:
            if "lang_check" in s or (s.get("language") or "").strip().lower() not in UNTAGGED:
                continue
            if s.get("type") == "audio" and no_flag and audio_ok and (r["duration"] or 0) > 60:
                jobs.append({"item": r["id"], "path": r["path"], "index": s["index"], "kind": "audio", "duration": r["duration"]})
            elif s.get("type") == "subtitle" and no_sub_lang and s.get("codec") in TEXT_SUBS:
                jobs.append({"item": r["id"], "path": r["path"], "index": s["index"], "kind": "text"})
    return jobs


def _apply(res: dict) -> None:
    row = db.q1("SELECT media_info FROM items WHERE id = ?", (res["item"],))
    if not row or not row["media_info"]:
        return
    mi = json.loads(row["media_info"])
    for s in mi.get("streams") or []:
        if s.get("index") == res["index"] and (s.get("language") or "").strip().lower() in UNTAGGED:
            s["lang_check"] = {"m": res["method"], "lang": res.get("lang"), "p": res.get("p"), "at": int(time.time())}
            if res.get("lang"):
                s["language"] = res["lang"]
                state["found"] += 1
            db.ex("UPDATE items SET media_info = ? WHERE id = ?", (json.dumps(mi), res["item"]))
            return


def detect_async() -> bool:
    """Check all untagged tracks in the background (after library scans). Returns False when already running."""
    if _lock.locked():
        return False

    def run():
        if not _lock.acquire(blocking=False):
            return
        jf = None
        try:
            jobs = _jobs()
            if not jobs:
                return
            state.update({"running": True, "done": 0, "total": len(jobs), "found": 0})
            log.info("Sprachen erkennen: %d Spuren ohne Sprachangabe", len(jobs))
            fd, jf = tempfile.mkstemp(prefix="langjobs-", suffix=".json", dir=str(config.TRANSCODE_DIR))
            with os.fdopen(fd, "w") as f:
                json.dump(jobs, f)
            proc = subprocess.Popen(["nice", "-n", "15", sys.executable, "-m", "app.langdetect", jf], stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True, cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
            for line in proc.stdout:
                try:
                    res = json.loads(line)
                except ValueError:
                    continue
                state["done"] += 1
                if res.get("method") == "error":
                    continue  # file not readable right now (NAS): try again after the next scan
                _apply(res)
            proc.wait()
            conn = db.connect()
            try:
                langs.refresh_all(conn)
            finally:
                conn.close()
            log.info("Sprachen erkannt: %d von %d Spuren", state["found"], state["total"])
        except Exception:  # noqa: BLE001
            log.exception("Spracherkennung fehlgeschlagen")
        finally:
            if jf:
                try:
                    os.unlink(jf)
                except OSError:
                    pass
            state["running"] = False
            _lock.release()
    threading.Thread(target=run, daemon=True, name="laterna-langdetect").start()
    return True


# ------------------------------------------------------------------ worker process (python -m app.langdetect jobs.json)

def _ffmpeg(args: list[str], timeout: int) -> bytes:
    return subprocess.run([config.FFMPEG_PATH, "-hide_banner", "-loglevel", "error", "-nostdin", *args],
                          capture_output=True, timeout=timeout).stdout


def _audio(model, job: dict) -> dict:
    import numpy as np
    votes, sure = [], Counter()
    for f in SAMPLES:
        raw = _ffmpeg(["-ss", f"{job['duration'] * f:.1f}", "-i", job["path"], "-map", f"0:{job['index']}", "-t", str(SAMPLE_LEN),
                       "-vn", "-sn", "-dn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], 180)
        if len(raw) < 16000 * 2 * 5:  # less than 5 s of sound
            continue
        audio = np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0
        try:
            _, info = model.transcribe(audio, beam_size=1, vad_filter=True, without_timestamps=True)
        except Exception:  # noqa: BLE001 - nothing left after the voice filter etc.
            continue
        votes.append((info.language, round(float(info.language_probability), 3)))
        if info.language_probability >= AUDIO_SURE:
            sure[info.language] += 1
    if not votes:
        return {"method": "error"}
    lang, n = sure.most_common(1)[0] if sure else (None, 0)
    others = sum(sure.values()) - n
    ok = lang in TO3 and n >= AUDIO_MIN_VOTES and others <= 1
    p = round(sum(v[1] for v in votes if v[0] == lang) / len(votes), 3) if lang else 0
    return {"method": "whisper", "lang": TO3[lang] if ok else None, "p": p, "votes": votes}


def _text(ident, job: dict) -> dict:
    import re
    raw = _ffmpeg(["-t", "1200", "-i", job["path"], "-map", f"0:{job['index']}", "-f", "srt", "-"], 600).decode("utf-8", "replace")
    lines = [ln for ln in raw.splitlines() if ln.strip() and "-->" not in ln and not ln.strip().isdigit()]
    text = re.sub(r"<[^>]+>|\{[^}]*\}", " ", "\n".join(lines))
    letters = sum(ch.isalpha() for ch in text)
    if letters < TEXT_MIN_LETTERS:
        return {"method": "text", "lang": None, "p": 0, "letters": letters}
    lang, p = ident.classify(text)
    p = round(float(p), 3)
    return {"method": "text", "lang": TO3.get(lang) if p >= TEXT_SURE else None, "p": p, "guess": lang}


def _worker(path: str) -> None:
    with open(path) as f:
        jobs = json.load(f)
    model = ident = None
    for job in jobs:
        try:
            if job["kind"] == "audio":
                if model is None:
                    from faster_whisper import WhisperModel
                    model = WhisperModel(MODEL_DIR, device="cpu", compute_type="int8", cpu_threads=2)
                res = _audio(model, job)
            else:
                if ident is None:
                    from py3langid.langid import MODEL_FILE, LanguageIdentifier
                    ident = LanguageIdentifier.from_pickled_model(MODEL_FILE, norm_probs=True)
                res = _text(ident, job)
        except Exception as e:  # noqa: BLE001
            res = {"method": "error", "error": str(e)[:200]}
        res.update({"item": job["item"], "index": job["index"]})
        print(json.dumps(res), flush=True)


if __name__ == "__main__":
    _worker(sys.argv[1])
