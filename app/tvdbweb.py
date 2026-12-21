"""Episodentitel und -texte von der öffentlichen TheTVDB-Webseite – ohne eigenen TheTVDB-API-Key.

Wofür: TMDB kennt manche Folgen nicht (alte Staffeln, andere Zählung). Dann nimmt Laterna TheTVDBs Daten über Sonarr
(arr.sonarr_episodes) – Sonarr liefert sie aber nur auf Englisch. Die Webseite hat sie in der Sprache der Mediathek:
  https://thetvdb.com/dereferrer/series/<tvdbId>   -> leitet auf die Serienseite (/series/<slug>) weiter
  …/allseasons/official                            -> alle Folgen in der Originalsprache der Serie: Titel, Text, Bild
  …/seasons/official/0                             -> Specials (stehen nicht in allseasons; dort als Tabelle, ohne Text)
  /series/<slug>/episodes/<id>                     -> eine Folge mit allen Übersetzungen (data-language="deu")
Ist die Originalsprache die der Mediathek, reicht die Liste; sonst wird die Übersetzung der einzelnen Folge geholt.
Fehlt in der Liste der Text (Specials), kommt er von der Seite der Folge.
Alles wird zwischengespeichert, auch auf der Platte (<config>/cache/tvdbweb, 24 h): ein Scan fragt TheTVDB nicht jedes Mal.
Geht nichts, bleibt es beim englischen Titel aus Sonarr."""
import hashlib
import html
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

log = logging.getLogger("laterna.tvdbweb")
BASE = "https://thetvdb.com"
CACHE_SECONDS = 24 * 3600  # in memory and on disk
CACHE_DIR: Path | None = None  # None = <config>/cache/tvdbweb (tests set their own)
FAIL_SECONDS = 600   # after an error the site is left alone for a while (no request per episode)
TIMEOUT = 20
UA = "Mozilla/5.0 (compatible; Laterna)"

# ISO 639-1 (Laterna's metadata language "de-DE") -> TheTVDB's language code and the name on the series page
LANGS = {"de": ("deu", "German"), "en": ("eng", "English"), "fr": ("fra", "French"), "es": ("spa", "Spanish"),
         "it": ("ita", "Italian"), "nl": ("nld", "Dutch"), "pl": ("pol", "Polish"), "pt": ("por", "Portuguese"),
         "ru": ("rus", "Russian"), "sv": ("swe", "Swedish"), "da": ("dan", "Danish"), "fi": ("fin", "Finnish"),
         "no": ("nor", "Norwegian"), "cs": ("ces", "Czech"), "hu": ("hun", "Hungarian"), "tr": ("tur", "Turkish"),
         "ja": ("jpn", "Japanese"), "ko": ("kor", "Korean"), "zh": ("zho", "Chinese")}

# "Der Ausflug (#12)": TheTVDB appends the running number to the titles of some shows - not part of the title
NUM_SUFFIX_RE = re.compile(r"\s*\(#\d+\)\s*$")
# no title at all: TheTVDB/Sonarr write "TBA" until the episode has one, some sources only "Episode 12" / "(#300)"
PLACEHOLDER_RE = re.compile(r"^(?:tba|tbd|tbc|tba\s*\d+|n/?a|\(#\d+\)|(?:episode|folge|ep\.?|teil|part)\s*\d+)?$", re.IGNORECASE)

_lock = threading.Lock()
_series: dict[int, tuple[float, dict | None]] = {}   # tvdb id -> (time, {"url", "lang", "eps"}) / None = failed
_episodes: dict[str, tuple[float, dict]] = {}        # episode page url -> (time, {lang: {"title", "overview"}})
_failed_at = 0.0

_LI_SPLIT = '<li class="list-group-item">'
_LABEL_RE = re.compile(r'episode-label">S(\d+)E(\d+)</span>\s*<a href="([^"]+/episodes/\d+)">\s*(.*?)\s*</a>', re.S)
_TEXT_RE = re.compile(r'<div class="list-group-item-text">.*?<p>(.*?)</p>', re.S)
_IMG_RE = re.compile(r'data-src="(https://artworks\.thetvdb\.com/[^"]+)"')
_LANG_RE = re.compile(r"Original Language</strong>\s*<span>([^<]+)</span>")
_ROW_RE = re.compile(r'<td>\s*S(\d+)E(\d+)\s*</td>\s*<td>\s*<a href="([^"]+/episodes/\d+)">\s*(.*?)\s*</a>', re.S)
_TRANS_RE = re.compile(r'<div class="change_translation_text" data-language="(\w+)" data-title="([^"]*)"[^>]*>\s*<p>(.*?)</p>', re.S)


def clean_title(title: str | None) -> str:
    """Episode title without TheTVDB's appended running number: "Der Ausflug (#12)" -> "Der Ausflug"."""
    t = (title or "").strip()
    out = NUM_SUFFIX_RE.sub("", t)
    return out or t


def usable(title: str | None) -> bool:
    """A real episode title - not empty, "TBA", "Episode 12" or only TheTVDB's running number "(#300)"."""
    return not PLACEHOLDER_RE.match(clean_title(title))


def _text(s: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s or ""))).strip()


def _get(url: str) -> tuple[str, str]:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:  # noqa: S310 - fixed https host
        return r.geturl(), r.read().decode("utf-8", "replace")


def _parse_list(page: str) -> dict[tuple[int, int], dict]:
    out: dict[tuple[int, int], dict] = {}
    for li in page.split(_LI_SPLIT)[1:]:
        li = li.split("<h3")[0].split("</ul>\n            </div>")[0]  # not into the next season / the page footer
        m = _LABEL_RE.search(li)
        if not m:
            continue
        t = _TEXT_RE.search(li)
        img = _IMG_RE.search(li)
        out[(int(m.group(1)), int(m.group(2)))] = {
            "url": BASE + m.group(3) if m.group(3).startswith("/") else m.group(3),
            "title": _text(m.group(4)), "overview": _text(t.group(1)) if t else "", "still_url": img.group(1) if img else None}
    return out


def _parse_table(page: str) -> dict[tuple[int, int], dict]:
    """A season page (/seasons/official/<n>): a table with number and title per episode, no text, no picture."""
    return {(int(s), int(e)): {"url": BASE + u if u.startswith("/") else u, "title": _text(t), "overview": "", "still_url": None}
            for s, e, u, t in _ROW_RE.findall(page)}


def _cache_file(key: str) -> Path:
    d = CACHE_DIR
    if d is None:
        from . import config  # noqa: PLC0415
        d = config.CONFIG_DIR / "cache" / "tvdbweb"
    return d / f"{key}.json"


def _disk_load(key: str):
    """What _disk_save stored under key, if younger than CACHE_SECONDS; else None (also when unreadable)."""
    try:
        p = _cache_file(key)
        if time.time() - p.stat().st_mtime >= CACHE_SECONDS:
            return None
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _disk_save(key: str, obj) -> None:
    try:
        p = _cache_file(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, p)
    except OSError as e:
        log.debug("TheTVDB-Cache nicht schreibbar: %s", e)


def _from_disk(d: dict | None) -> dict | None:
    if not d or "eps" not in d:
        return None
    return {**d, "eps": {tuple(int(x) for x in k.split("x")): v for k, v in d["eps"].items()}}


def _to_disk(d: dict) -> dict:
    return {**d, "eps": {f"{k[0]}x{k[1]}": v for k, v in d["eps"].items()}}


def _series_data(tvdb_id: int, specials: bool) -> dict | None:
    """{"url", "lang" (e.g. "German"), "eps": {(s, e): {...}}} of a show, cached; None if the site does not answer."""
    global _failed_at
    with _lock:
        hit = _series.get(tvdb_id)
        if hit and time.time() - hit[0] < CACHE_SECONDS and (hit[1] is None or not specials or hit[1].get("specials")):
            return hit[1]
        if not hit:
            disk = _from_disk(_disk_load(f"series-{int(tvdb_id)}"))
            if disk:
                hit = (time.time(), disk)
                _series[tvdb_id] = hit
                if not specials or disk.get("specials"):
                    return disk
        if time.time() - _failed_at < FAIL_SECONDS:
            return None
        data = hit[1] if hit and hit[1] and time.time() - hit[0] < CACHE_SECONDS else None
        try:
            if data is None:
                url, page = _get(f"{BASE}/dereferrer/series/{int(tvdb_id)}")
                url = url.rstrip("/")
                if "/series/" not in url:
                    raise ValueError(f"unerwartete Weiterleitung: {url}")
                m = _LANG_RE.search(page)
                _, lst = _get(url + "/allseasons/official")
                data = {"url": url, "lang": (m.group(1).strip() if m else ""), "eps": _parse_list(lst), "specials": False}
            if specials and not data["specials"]:
                _, sp = _get(data["url"] + "/seasons/official/0")
                data["eps"].update({k: v for k, v in {**_parse_table(sp), **_parse_list(sp)}.items() if k[0] == 0})
                data["specials"] = True
            _series[tvdb_id] = (time.time(), data)
            _disk_save(f"series-{int(tvdb_id)}", _to_disk(data))
            return data
        except (urllib.error.URLError, OSError, ValueError) as e:
            log.info("TheTVDB-Webseite für Serie %s nicht abrufbar: %s", tvdb_id, e)
            _failed_at = time.time()
            _series[tvdb_id] = (time.time(), None)
            return None


def _translations(url: str) -> dict[str, dict]:
    """{"deu": {"title", "overview"}, "eng": …} of one episode page, cached."""
    global _failed_at
    with _lock:
        hit = _episodes.get(url)
        if hit and time.time() - hit[0] < CACHE_SECONDS:
            return hit[1]
        key = "ep-" + hashlib.sha1(url.encode()).hexdigest()[:16]
        disk = _disk_load(key)
        if isinstance(disk, dict):
            _episodes[url] = (time.time(), disk)
            return disk
        if time.time() - _failed_at < FAIL_SECONDS:
            return {}
        try:
            _, page = _get(url)
        except (urllib.error.URLError, OSError, ValueError) as e:
            log.info("TheTVDB-Folge %s nicht abrufbar: %s", url, e)
            _failed_at = time.time()
            return {}
        out = {lang: {"title": html.unescape(t).strip(), "overview": _text(p)} for lang, t, p in _TRANS_RE.findall(page)}
        _episodes[url] = (time.time(), out)
        _disk_save(key, out)
        return out


def episode(tvdb_id: int | None, season: int, number: int, language: str, translate: bool = True) -> dict | None:
    """Title and text of one episode in `language` ("de-DE"), and its picture, from TheTVDB's web site:
    {"title", "overview", "still_url"} - title/overview None where the site has none in that language.
    None if the show/episode is not found or the site does not answer.
    translate=False: no page per episode for a show in another original language (only filling gaps, many episodes)."""
    if not tvdb_id:
        return None
    code, name = LANGS.get((language or "").split("-")[0].lower(), (None, None))
    data = _series_data(int(tvdb_id), specials=season == 0)
    ep = (data or {}).get("eps", {}).get((season, number))
    if not ep:
        return None
    out = {"title": None, "overview": None, "still_url": ep.get("still_url")}
    if name and data.get("lang") == name:  # the list is already in the wanted language
        out["title"], out["overview"] = ep["title"] or None, ep["overview"] or None
        if code and not (out["title"] and out["overview"]):  # specials table: no text - the episode's own page has it
            tr = _translations(ep["url"]).get(code) or {}
            out["title"], out["overview"] = out["title"] or tr.get("title") or None, out["overview"] or tr.get("overview") or None
    elif code and translate:
        tr = _translations(ep["url"]).get(code) or {}
        out["title"], out["overview"] = tr.get("title") or None, tr.get("overview") or None
    return out
