"""Episodentitel und -texte von der öffentlichen TheTVDB-Webseite – ohne eigenen TheTVDB-API-Key.

Wofür: TMDB kennt manche Folgen nicht (alte Staffeln, andere Zählung). Dann nimmt Laterna TheTVDBs Daten über Sonarr
(arr.sonarr_episodes) – Sonarr liefert sie aber nur auf Englisch. Die Webseite hat sie in der Sprache der Mediathek:
  https://thetvdb.com/dereferrer/series/<tvdbId>   -> leitet auf die Serienseite (/series/<slug>) weiter
  …/allseasons/official                            -> alle Folgen in der Originalsprache der Serie: Titel, Text, Bild
  …/seasons/official/0                             -> Specials (stehen nicht in allseasons)
  /series/<slug>/episodes/<id>                     -> eine Folge mit allen Übersetzungen (data-language="deu")
Ist die Originalsprache die der Mediathek, reicht die Liste; sonst wird die Übersetzung der einzelnen Folge geholt.
Alles wird zwischengespeichert; geht nichts, bleibt es beim englischen Titel aus Sonarr."""
import html
import logging
import re
import threading
import time
import urllib.error
import urllib.request

log = logging.getLogger("laterna.tvdbweb")
BASE = "https://thetvdb.com"
CACHE_SECONDS = 600  # like arr.py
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

_lock = threading.Lock()
_series: dict[int, tuple[float, dict | None]] = {}   # tvdb id -> (time, {"url", "lang", "eps"}) / None = failed
_episodes: dict[str, tuple[float, dict]] = {}        # episode page url -> (time, {lang: {"title", "overview"}})
_failed_at = 0.0

_LI_SPLIT = '<li class="list-group-item">'
_LABEL_RE = re.compile(r'episode-label">S(\d+)E(\d+)</span>\s*<a href="([^"]+/episodes/\d+)">\s*(.*?)\s*</a>', re.S)
_TEXT_RE = re.compile(r'<div class="list-group-item-text">.*?<p>(.*?)</p>', re.S)
_IMG_RE = re.compile(r'data-src="(https://artworks\.thetvdb\.com/[^"]+)"')
_LANG_RE = re.compile(r"Original Language</strong>\s*<span>([^<]+)</span>")
_TRANS_RE = re.compile(r'<div class="change_translation_text" data-language="(\w+)" data-title="([^"]*)"[^>]*>\s*<p>(.*?)</p>', re.S)


def clean_title(title: str | None) -> str:
    """Episode title without TheTVDB's appended running number: "Der Ausflug (#12)" -> "Der Ausflug"."""
    t = (title or "").strip()
    out = NUM_SUFFIX_RE.sub("", t)
    return out or t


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


def _series_data(tvdb_id: int, specials: bool) -> dict | None:
    """{"url", "lang" (e.g. "German"), "eps": {(s, e): {...}}} of a show, cached; None if the site does not answer."""
    global _failed_at
    with _lock:
        hit = _series.get(tvdb_id)
        if hit and time.time() - hit[0] < CACHE_SECONDS and (hit[1] is None or not specials or hit[1].get("specials")):
            return hit[1]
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
                data["eps"].update({k: v for k, v in _parse_list(sp).items() if k[0] == 0})
                data["specials"] = True
            _series[tvdb_id] = (time.time(), data)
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
        return out


def episode(tvdb_id: int | None, season: int, number: int, language: str) -> dict | None:
    """Title and text of one episode in `language` ("de-DE"), and its picture, from TheTVDB's web site:
    {"title", "overview", "still_url"} - title/overview None where the site has none in that language.
    None if the show/episode is not found or the site does not answer."""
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
    elif code:
        tr = _translations(ep["url"]).get(code) or {}
        out["title"], out["overview"] = tr.get("title") or None, tr.get("overview") or None
    return out
