"""Vollständigkeit von Serien (Sonarr) und Musik (Lidarr) für das gelbe Warndreieck auf den Kacheln.

Sonarr weiß pro Serie und Staffel, wie viele überwachte, bereits ausgestrahlte Folgen es gibt und wie viele davon als
Datei vorliegen; Lidarr dasselbe pro Künstler und Album für die Titel. Fehlt etwas, bekommt die Kachel
item["incomplete"] = {"have": n, "want": m, "unit": "Folgen" | "Titel"}.

Die Listen werden im Hintergrund geholt und 10 Minuten zwischengespeichert, damit eine Seite nie auf Sonarr/Lidarr
wartet (beim allerersten Aufruf fehlen die Dreiecke daher kurz). Einstellungen: sonarr_url, sonarr_api_key; Lidarr
nutzt die vorhandenen lidarr_url / lidarr_api_key."""
import json
import logging
import os
import re
import threading
import time
import unicodedata
import urllib.error
import urllib.request

from . import db, lidarr

log = logging.getLogger("laterna.completeness")
CACHE_SECONDS = 600
_lock = threading.Lock()
_state: dict = {"at": 0.0, "busy": False, "series": None, "artists": None, "albums": None}
_show_map: dict[int, int | None] = {}  # Laterna show id -> Sonarr series id (None = keine Entsprechung)
_ready = threading.Event()  # set once the first load has finished (successfully or not)
FIRST_WAIT = 1.5  # seconds a page waits for the very first load; then it is shown without triangles (2026-11-23)


def sonarr_settings() -> tuple[str, str]:
    """The first Sonarr of the service list (missing-episode triangles use one instance)."""
    from . import services  # noqa: PLC0415
    return services.first("sonarr")


def sonarr_configured() -> bool:
    return all(sonarr_settings())


def _sonarr_get(path: str, timeout: int = 30, url: str | None = None, key: str | None = None):
    if url is None or key is None:
        url, key = sonarr_settings()
    req = urllib.request.Request(url + path, headers={"X-Api-Key": key, "User-Agent": "Laterna"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def _norm(name: str) -> str:
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def invalidate() -> None:
    _state["at"] = 0.0
    _show_map.clear()


def _refresh() -> None:
    try:
        _load()
    finally:
        with _lock:
            _state["busy"] = False
        _ready.set()


def _load() -> None:
    series = artists = albums = None
    if sonarr_configured():
        try:
            series = _sonarr_get("/api/v3/series")
        except (urllib.error.URLError, OSError, ValueError) as e:
            log.warning("Sonarr nicht erreichbar: %s", e)
    if lidarr.configured():
        try:
            artists = lidarr.artists(force=True)
            albums = json.loads(lidarr._get("/api/v1/album", timeout=60))
        except (urllib.error.URLError, OSError, ValueError) as e:
            log.warning("Lidarr-Alben nicht abrufbar: %s", e)
    with _lock:
        _state.update(series=series, artists=artists, albums=albums, at=time.time(), busy=False)
        _show_map.clear()


def _data() -> dict:
    """Aktuelle Listen; ist der Stand älter als CACHE_SECONDS, wird im Hintergrund nachgeladen. Gibt es noch gar
    keinen Stand (erster Aufruf nach dem Start), wird ebenfalls im Hintergrund geladen und höchstens FIRST_WAIT Sekunden
    gewartet: ein langsames Sonarr/Lidarr (Lidarr schickt alle Alben, das dauerte 2026-11-23 über eine Minute) darf die
    Startseite nie aufhalten. Die Dreiecke fehlen dann nur beim ersten Aufruf."""
    if not _state["at"] and not _state["busy"] and (sonarr_configured() or lidarr.configured()):
        with _lock:
            first = not _state["at"] and not _state["busy"]
            if first:
                _state["busy"] = True
        if first:
            threading.Thread(target=_refresh, name="completeness", daemon=True).start()
    if not _state["at"] and _state["busy"] and not _state.get("waited"):
        _state["waited"] = True  # only the very first caller waits; a page calls annotate() once per row
        _ready.wait(FIRST_WAIT)
    with _lock:
        if time.time() - _state["at"] > CACHE_SECONDS and not _state["busy"] and (sonarr_configured() or lidarr.configured()):
            _state["busy"] = True
            threading.Thread(target=_refresh, name="completeness", daemon=True).start()
        return dict(_state)


def _series_for(show: dict, series: list[dict]) -> dict | None:
    sid = _show_map.get(show["id"], 0)
    if sid == 0:
        sid = None
        by_tmdb = {s.get("tmdbId"): s for s in series if s.get("tmdbId")}
        hit = by_tmdb.get(show.get("tmdb_id"))
        if not hit:  # Ordnername der Serie (".../Serien/9-1-1 - Nashville/Season 2/x.mkv") wie in Sonarr
            ep = db.q1("""SELECT e.path FROM items e JOIN items s ON e.parent_id = s.id
                          WHERE s.parent_id = ? AND e.type = 'episode' AND e.path IS NOT NULL LIMIT 1""", (show["id"],))
            if ep:
                folder = _norm(os.path.basename(os.path.dirname(os.path.dirname(ep["path"]))))
                hit = next((s for s in series if _norm(os.path.basename(s.get("path", "").rstrip("/"))) == folder), None)
        if not hit:
            hit = next((s for s in series if _norm(s.get("title", "")) == _norm(show.get("title", ""))), None)
        sid = hit["id"] if hit else None
        _show_map[show["id"]] = sid
    return next((s for s in series if s["id"] == sid), None) if sid else None


def _local_tracks(item: dict) -> int:
    """Titel, die Laterna selbst hat (Lidarr erkennt nicht jede Datei als importiert)."""
    if item["type"] == "album":
        r = db.q1("SELECT COUNT(*) c FROM items WHERE parent_id = ? AND type = 'track' AND missing = 0", (item["id"],))
    else:
        r = db.q1("""SELECT COUNT(*) c FROM items t JOIN items a ON t.parent_id = a.id
                     WHERE a.parent_id = ? AND t.type = 'track' AND t.missing = 0""", (item["id"],))
    return r["c"] if r else 0


def _mark(item: dict, have: int, want: int, unit: str) -> None:
    """have = das Größere aus Sonarr/Lidarr-Dateien und dem, was Laterna selbst gefunden hat."""
    if unit == "Folgen":
        have = max(have, item.get("episode_count") or 0)
    elif want and have < want:
        have = max(have, _local_tracks(item))
    if want and have < want:
        item["incomplete"] = {"have": have, "want": want, "unit": unit}


def annotate(items: list[dict]) -> None:
    items = [i for i in items if i.get("type") in ("show", "season", "artist", "album")]
    if not items:
        return
    d = _data()
    series = d.get("series")
    if series:
        shows = {i["id"]: i for i in items if i["type"] == "show"}
        parents = {i["parent_id"] for i in items if i["type"] == "season" and i.get("parent_id") and i["parent_id"] not in shows}
        if parents:
            for r in db.q(f"SELECT id, title, tmdb_id FROM items WHERE id IN ({','.join('?' * len(parents))})", tuple(parents)):
                shows.setdefault(r["id"], r)
        for i in items:
            if i["type"] == "show":
                s = _series_for(i, series)
                if s:
                    st = s.get("statistics") or {}
                    _mark(i, st.get("episodeFileCount", 0), st.get("episodeCount", 0), "Folgen")
            elif i["type"] == "season" and i.get("parent_id") in shows:
                s = _series_for(shows[i["parent_id"]], series)
                se = next((x for x in (s or {}).get("seasons", []) if x.get("seasonNumber") == i.get("season_number")), None)
                if se and se.get("monitored"):
                    st = se.get("statistics") or {}
                    _mark(i, st.get("episodeFileCount", 0), st.get("episodeCount", 0), "Folgen")
    artists, albums = d.get("artists"), d.get("albums")
    if artists:
        by_name = {_norm(a.get("artistName", "")): a for a in artists}
        names = {i["id"]: i["title"] for i in items if i["type"] == "artist"}
        parents = {i["parent_id"] for i in items if i["type"] == "album" and i.get("parent_id")}
        if parents:
            for r in db.q(f"SELECT id, title FROM items WHERE id IN ({','.join('?' * len(parents))})", tuple(parents)):
                names.setdefault(r["id"], r["title"])
        for i in items:
            if i["type"] == "artist":
                a = by_name.get(_norm(i["title"]))
                if a and a.get("monitored"):
                    st = a.get("statistics") or {}
                    _mark(i, st.get("trackFileCount", 0), st.get("trackCount", 0), "Titel")
            elif i["type"] == "album" and albums:
                a = by_name.get(_norm(names.get(i.get("parent_id"), "")))
                if not a:
                    continue
                al = next((x for x in albums if x.get("artistId") == a["id"] and _norm(x.get("title", "")) == _norm(i["title"])), None)
                if al and al.get("monitored"):
                    st = al.get("statistics") or {}
                    _mark(i, st.get("trackFileCount", 0), st.get("trackCount", 0), "Titel")


def test(url: str | None = None, key: str | None = None) -> dict:
    saved_url, saved_key = sonarr_settings()
    url = (url if url is not None else saved_url).strip().rstrip("/")
    key = (key or saved_key).strip()
    if not url or not key:
        return {"ok": False, "error": "Adresse und API-Key eintragen"}
    if not url.startswith(("http://", "https://")):
        return {"ok": False, "error": "Adresse muss mit http:// oder https:// beginnen"}
    try:
        st = _sonarr_get("/api/v3/system/status", timeout=10, url=url, key=key)
        n = len(_sonarr_get("/api/v3/series", timeout=30, url=url, key=key))
        return {"ok": True, "version": st.get("version"), "series": n}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": "API-Key falsch" if e.code == 401 else f"HTTP {e.code}"}
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"ok": False, "error": f"nicht erreichbar ({e})"}


# ---------------------------------------------------------------- Detailseite: was genau fehlt

_ep_cache: dict[int, tuple[float, list]] = {}
DETAIL_LIMIT = 40  # mehr Zeilen zeigt die Seite nicht, Rest als "… und N weitere"


def _ranges(nums: list[int], pre: str = "E", width: int = 2) -> str:
    """[1,2,3,5,7,8] -> 'E01–E03, E05, E07–E08'"""
    out, nums = [], sorted(nums)
    i = 0
    while i < len(nums):
        j = i
        while j + 1 < len(nums) and nums[j + 1] == nums[j] + 1:
            j += 1
        out.append(f"{pre}{nums[i]:0{width}d}" + (f"–{pre}{nums[j]:0{width}d}" if j > i else ""))
        i = j + 1
    return ", ".join(out)


def _series_episodes(sid: int) -> list:
    hit = _ep_cache.get(sid)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    eps = _sonarr_get(f"/api/v3/episode?seriesId={sid}")
    _ep_cache[sid] = (time.time(), eps)
    return eps


def _show_missing(item: dict, series: list) -> list[str]:
    show = item if item["type"] == "show" else db.q1("SELECT id, title, tmdb_id FROM items WHERE id = ?", (item.get("parent_id"),))
    s = _series_for(show, series) if show else None
    if not s:
        return []
    local = {(r["s"], r["e"]) for r in db.q("""SELECT s.season_number s, e.episode_number e FROM items e JOIN items s ON e.parent_id = s.id
                                                 WHERE s.parent_id = ? AND e.type = 'episode' AND e.missing = 0""", (show["id"],))}
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    aired: dict[int, int] = {}
    miss: dict[int, list[int]] = {}
    for e in _series_episodes(s["id"]):
        sn = e.get("seasonNumber")
        if not sn or not e.get("monitored") or not e.get("airDateUtc") or e["airDateUtc"] > now:
            continue
        if item["type"] == "season" and sn != item.get("season_number"):
            continue
        aired[sn] = aired.get(sn, 0) + 1
        if not e.get("hasFile") and (sn, e.get("episodeNumber")) not in local:
            miss.setdefault(sn, []).append(e["episodeNumber"])
    # kompakt für eine Zeile: ganze Staffeln zusammengefasst ("Staffel 1–3, 5 komplett"), Rest als "S04: E01–E02, E05"
    full = [sn for sn in sorted(miss) if len(miss[sn]) == aired[sn]]
    lines = []
    if full:
        lines.append(("Staffeln " if len(full) > 1 else "Staffel ") + _ranges(full, "", 1) + " komplett")
    lines += [f"S{sn:02d}: {_ranges(miss[sn])}" for sn in sorted(miss) if sn not in full]
    return lines


def _artist_missing(item: dict, artists: list, albums: list) -> list[str]:
    a = next((x for x in artists if _norm(x.get("artistName", "")) == _norm(item["title"])), None)
    if not a or not albums:
        return []
    local = {_norm(r["title"]): r["c"] for r in db.q("""SELECT a.title, COUNT(t.id) c FROM items a LEFT JOIN items t ON t.parent_id = a.id
                     AND t.type = 'track' AND t.missing = 0 WHERE a.parent_id = ? AND a.type = 'album' GROUP BY a.id""", (item["id"],))}
    lines = []
    for al in sorted((x for x in albums if x.get("artistId") == a["id"] and x.get("monitored")), key=lambda x: x.get("releaseDate") or ""):
        st = al.get("statistics") or {}
        want = st.get("trackCount", 0)
        have = max(st.get("trackFileCount", 0), local.get(_norm(al.get("title", "")), 0))
        if want and have < want:
            year = (al.get("releaseDate") or "")[:4]
            label = f"{al.get('title')}" + (f" ({year})" if year else "")
            lines.append(f"{label}: komplett ({want} Titel)" if not have else f"{label}: {want - have} von {want} Titeln")
    return lines


def _album_missing(item: dict, artists: list, albums: list) -> list[str]:
    parent = db.q1("SELECT title FROM items WHERE id = ?", (item.get("parent_id"),))
    a = next((x for x in artists if parent and _norm(x.get("artistName", "")) == _norm(parent["title"])), None)
    al = next((x for x in albums or [] if a and x.get("artistId") == a["id"] and _norm(x.get("title", "")) == _norm(item["title"])), None)
    if not al:
        return []
    rows = db.q("SELECT title, episode_number FROM items WHERE parent_id = ? AND type = 'track' AND missing = 0", (item["id"],))
    local = {_norm(r["title"]) for r in rows}
    nums = {r["episode_number"] for r in rows if r["episode_number"]}  # Titelnummer: Schreibweisen der Titel weichen oft ab
    try:
        tracks = json.loads(lidarr._get(f"/api/v1/track?albumId={al['id']}"))
    except (urllib.error.URLError, OSError, ValueError):
        return []
    return [f"{t.get('trackNumber') or ''}. {t.get('title')}".strip(". ") for t in tracks
            if not t.get("hasFile") and _norm(t.get("title", "")) not in local and t.get("absoluteTrackNumber") not in nums]


def details(item: dict) -> dict | None:
    """Für die Detailseite: item["incomplete"] plus Liste der fehlenden Staffeln/Folgen bzw. Alben/Titel."""
    annotate([item])
    inc = item.get("incomplete")
    if not inc:
        return None
    d = _data()
    try:
        if item["type"] in ("show", "season"):
            lines = _show_missing(item, d.get("series") or [])
        elif item["type"] == "artist":
            lines = _artist_missing(item, d.get("artists") or [], d.get("albums") or [])
        else:
            lines = _album_missing(item, d.get("artists") or [], d.get("albums") or [])
    except (urllib.error.URLError, OSError, ValueError) as e:
        log.info("Fehlliste für %s nicht abrufbar: %s", item.get("title"), e)
        lines = []
    more = max(0, len(lines) - DETAIL_LIMIT)
    return {**inc, "missing": lines[:DETAIL_LIMIT], "more": more}
