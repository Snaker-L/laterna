"""Spoken / written language of audio and subtitle tracks that carry no language tag.

Most releases tag their tracks ("ger", "eng"); some don't, and then the posters show no flag and the players can't pick
the preferred language. Only files without any flag (audio) or without any subtitle language are checked, and in them
only the untagged tracks:
- audio: five 30-second excerpts spread over the file go through Whisper's language detection (faster-whisper, "base"
  model, CPU). A language is taken when at least 3 excerpts name it with >= 80 % and at most one names another one
  confidently (a radio or TV playing English in a German film must not turn the track English).
  Unclear tracks go up in stages: ten more excerpts (15 in all, rule scaled), then the larger "small" model on all 15.
- text subtitles (SRT/ASS/VTT): the text of the first 20 minutes goes through py3langid (>= 95 %, at least 300 letters);
  unclear ones are read completely (>= 99 % already from 100 letters).
Whatever is still unclear after the last stage keeps a reason ("kaum Sprache", "zwei Sprachen", ...) and is not checked
again ("v": STAGE_VERSION in lang_check).
- picture subtitles (PGS/DVD) would need OCR - not done.
The result is written into the stream entry of items.media_info ("language" plus "lang_check" with method and
confidence), so flags, track names and the automatic language choice use it like a real tag. The file is not touched.
A track that was checked without a clear result gets "lang_check" too and is not checked again; a new file (rescan
after a change) is probed again and therefore checked again.
The queue, the background thread and the low-priority process are in app/langverify.py (tracks with and without a tag
share one queue: one "Jetzt prüfen", one "Anhalten", a pause while somebody is watching)."""
import json
import os
import subprocess
import time
from collections import Counter

from . import config, db, langs

MODEL_DIR = os.environ.get("LATERNA_WHISPER_MODEL", "/opt/whisper/base")
BIG_MODEL_DIR = os.environ.get("LATERNA_WHISPER_MODEL_BIG", "/opt/whisper/small")
STAGE_VERSION = 2  # unclear results below this version are checked again with the further stages
TEXT_SUBS = {"subrip", "ass", "ssa", "webvtt", "mov_text", "text"}
UNTAGGED = {"", "und", "unk", "mis", "zxx"}
SAMPLES = (0.15, 0.3, 0.5, 0.7, 0.85)
MORE_SAMPLES = (0.05, 0.1, 0.22, 0.38, 0.44, 0.58, 0.63, 0.78, 0.92, 0.96)
SAMPLE_LEN = 30
AUDIO_SURE, AUDIO_MIN_VOTES = 0.8, 3
TEXT_SURE, TEXT_MIN_LETTERS = 0.95, 300
TEXT_SURE_SHORT, TEXT_MIN_LETTERS_SHORT = 0.99, 100
# ISO 639-1 (what the detectors return) -> ISO 639-2/B (what the files and the players use)
TO3 = {"de": "ger", "en": "eng", "ja": "jpn", "fr": "fre", "es": "spa", "it": "ita", "pl": "pol", "hu": "hun", "pt": "por",
       "cs": "cze", "ru": "rus", "zh": "chi", "tr": "tur", "nl": "dut", "ko": "kor", "sv": "swe", "da": "dan", "no": "nor",
       "nn": "nor", "fi": "fin", "el": "gre", "ar": "ara", "he": "heb", "th": "tha", "hi": "hin", "te": "tel", "ta": "tam",
       "uk": "ukr"}
NAMES = {"de": "Deutsch", "en": "Englisch", "ja": "Japanisch", "fr": "Französisch", "es": "Spanisch", "it": "Italienisch",
         "ko": "Koreanisch", "zh": "Chinesisch", "ru": "Russisch", "pl": "Polnisch", "nl": "Niederländisch", "tr": "Türkisch"}


def available() -> bool:
    return os.path.isdir(MODEL_DIR)


def own_result(s: dict) -> bool:
    """A track without a tag in the file that was already checked (with lang_tag: app/langverify.py overruled a wrong tag)."""
    return bool(s.get("lang_check")) and not s.get("lang_tag")


def _jobs(asked: dict[int, int] | None = None) -> list[dict]:
    """asked = {item id: time}: checked again when the last result is older ("Neu prüfen")."""
    jobs, asked = [], asked or {}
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
            lc = s.get("lang_check")
            again = bool(lc) and not lc.get("lang") and (lc.get("v") or 1) < STAGE_VERSION and lc.get("m") != "error"
            forced = own_result(s) and r["id"] in asked and (lc.get("at") or 0) < asked[r["id"]]
            if not forced and ((lc and not again) or (s.get("language") or "").strip().lower() not in UNTAGGED):
                continue
            job = {"item": r["id"], "path": r["path"], "index": s["index"], "duration": r["duration"], "again": again and not forced,
                   "forced": forced or (r["id"] in asked and not lc)}
            if s.get("type") == "audio" and (no_flag or again or forced) and audio_ok and (r["duration"] or 0) > 60:
                jobs.append({**job, "kind": "audio"})
            elif s.get("type") == "subtitle" and (no_sub_lang or again or forced) and s.get("codec") in TEXT_SUBS:
                jobs.append({**job, "kind": "text"})
    return jobs


def _apply(res: dict) -> bool:
    """Write the result into the stream entry. True if the language of the track changed."""
    row = db.q1("SELECT media_info FROM items WHERE id = ?", (res["item"],))
    if not row or not row["media_info"]:
        return False
    mi = json.loads(row["media_info"])
    for s in mi.get("streams") or []:
        if s.get("index") == res["index"] and (own_result(s) or (s.get("language") or "").strip().lower() in UNTAGGED):
            before = s.get("language") or ""
            s["lang_check"] = {"m": res["method"], "lang": res.get("lang"), "p": res.get("p"), "at": int(time.time()), "v": STAGE_VERSION}
            for k in ("why", "heard", "n"):
                if res.get(k):
                    s["lang_check"][k] = res[k]
            s["language"] = res.get("lang") or ""
            db.ex("UPDATE items SET media_info = ? WHERE id = ?", (json.dumps(mi), res["item"]))
            return s["language"] != before
    return False


# ------------------------------------------------------------------ listening and reading (in the process of app/langverify.py)

def _ffmpeg(args: list[str], timeout: int) -> bytes:
    return subprocess.run([config.FFMPEG_PATH, "-hide_banner", "-loglevel", "error", "-nostdin", *args],
                          capture_output=True, timeout=timeout).stdout


FIXED_SECONDS = tuple(range(60, 1800, 120))  # 1, 3, ... 29 min: when the stated duration is wrong (DVD .VOB: "26 hours")


def _clip(job: dict, f: float):
    return _clip_at(job, job["duration"] * f)


def _clip_at(job: dict, sec: float):
    import numpy as np
    raw = _ffmpeg(["-ss", f"{sec:.1f}", "-i", job["path"], "-map", f"0:{job['index']}", "-t", str(SAMPLE_LEN),
                   "-vn", "-sn", "-dn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"], 180)
    if len(raw) < 16000 * 2 * 5:  # less than 5 s of sound
        return None
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


def _vote(model, clips: list) -> list:
    votes = []
    for audio in clips:
        try:
            _, info = model.transcribe(audio, beam_size=1, vad_filter=True, without_timestamps=True)
        except Exception:  # noqa: BLE001 - nothing left after the voice filter etc.
            continue
        votes.append((info.language, round(float(info.language_probability), 3)))
    return votes


def _judge(votes: list, n_clips: int) -> dict:
    """Language when enough excerpts agree confidently and hardly any names another language (5 excerpts: 3 + at most
    1 other; 15 excerpts: 4 + at most a quarter of the agreeing ones). Otherwise None with the reason."""
    sure = Counter(lang for lang, p in votes if p >= AUDIO_SURE)
    lang, n = sure.most_common(1)[0] if sure else (None, 0)
    others = sum(sure.values()) - n
    need, allowed = (AUDIO_MIN_VOTES, 1) if n_clips <= len(SAMPLES) else (4, max(1, n // 4))
    ok = lang in TO3 and n >= need and others <= allowed
    p = round(sum(v[1] for v in votes if v[0] == lang) / len(votes), 3) if lang and votes else 0
    heard = dict(sure.most_common(4))
    if ok:
        return {"lang": TO3[lang], "p": p, "heard": heard}
    if len(sure) >= 2 and sure.most_common(2)[1][1] >= 2:
        why = "zwei Sprachen (" + " / ".join(NAMES.get(k, k) for k, _ in sure.most_common(2)) + ")"
    elif sum(sure.values()) < need:
        why = "kaum Sprache (Musik/Geräusche)" if len(votes) < n_clips / 2 or not sure else "Sprache zu undeutlich"
    else:
        why = "unsicher"
    return {"lang": None, "p": p, "heard": heard, "why": why}


def _audio(models: dict, job: dict) -> dict:
    """Stage 1: 5 excerpts, base model. Stage 2: 10 more (15). Stage 3: the "small" model on all 15."""
    clips = [c for c in (_clip(job, f) for f in SAMPLES) if c is not None] if not job.get("again") else []
    if not clips and _clip(job, SAMPLES[0]) is None:  # stated length wrong: fixed points in the first half hour
        clips = [c for c in (_clip_at(job, t) for t in FIXED_SECONDS) if c is not None]
        if not clips:
            return {"method": "error"}
        r = _judge(_vote(models["base"](), clips), len(clips))
        if r["lang"] or not os.path.isdir(BIG_MODEL_DIR):
            return {"method": "whisper", **r, "n": len(clips)}
        r = _judge(_vote(models["small"](), clips), len(clips))
        return {"method": "whisper-small", **r, "n": len(clips)}
    if not job.get("again"):
        r = _judge(_vote(models["base"](), clips), len(SAMPLES))
        if r["lang"]:
            return {"method": "whisper", **r, "n": len(clips)}
    clips += [c for c in (_clip(job, f) for f in (SAMPLES if job.get("again") else ()) + MORE_SAMPLES) if c is not None]
    if not clips:
        return {"method": "error"}
    votes = _vote(models["base"](), clips)
    r = _judge(votes, len(clips))
    if r["lang"] or not os.path.isdir(BIG_MODEL_DIR):
        return {"method": "whisper", **r, "n": len(clips)}
    r = _judge(_vote(models["small"](), clips), len(clips))
    return {"method": "whisper-small", **r, "n": len(clips)}


def _read_text(job: dict, whole: bool) -> str:
    import re
    raw = _ffmpeg([*([] if whole else ["-t", "1200"]), "-i", job["path"], "-map", f"0:{job['index']}", "-f", "srt", "-"],
                  900).decode("utf-8", "replace")
    lines = [ln for ln in raw.splitlines() if ln.strip() and "-->" not in ln and not ln.strip().isdigit()]
    return re.sub(r"<[^>]+>|\{[^}]*\}", " ", "\n".join(lines))


def _text(ident, job: dict) -> dict:
    """First the first 20 minutes; unclear -> the whole subtitle, where a very clear result may also come from less text."""
    res = None
    for whole in ((False, True) if not job.get("again") else (True,)):
        text = _read_text(job, whole)
        letters = sum(ch.isalpha() for ch in text)
        if letters < TEXT_MIN_LETTERS_SHORT:
            res = {"method": "text", "lang": None, "p": 0, "why": f"zu wenig Text ({letters} Buchstaben)"}
            continue
        lang, p = ident.classify(text)
        p = round(float(p), 3)
        ok = TO3.get(lang) and (p >= TEXT_SURE and letters >= TEXT_MIN_LETTERS or p >= TEXT_SURE_SHORT)
        if ok:
            return {"method": "text", "lang": TO3[lang], "p": p}
        res = {"method": "text", "lang": None, "p": p, "why": (f"zu wenig Text ({letters} Buchstaben)" if letters < TEXT_MIN_LETTERS
                                                               else f"unsicher (am ehesten {NAMES.get(lang, lang)}, {round(p * 100)} %)")}
    return res
