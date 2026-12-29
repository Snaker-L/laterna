"""TMDB-ID aus Sonarr/Radarr: wer die Datei geladen hat, weiß, welche Serie bzw. welcher Film es ist.

Ordnernamen allein sind mehrdeutig ("Teenage Mutant Ninja Turtles" gibt es 1987 und 2012, "Dragon Ball" heißt bei TMDB
"Dragonball" und verlor gegen "Dragon Ball DAIMA"). Liegt eine Serie/ein Film in einem Ordner, den Sonarr/Radarr
verwaltet, nimmt Laterna deren TMDB-ID statt der Titelsuche. Zuordnung über den Ordnernamen (die Pfade unterscheiden
sich zwischen den Containern nur im Präfix: /data/Serien/X vs. /mnt/shares/nas/Serien/X).

Dienste: alle Sonarr-/Radarr-/Whisparr-Instanzen aus der Dienste-Liste (services.py).
Von Hand zugeordnete Titel (items.tmdb_manual = 1) bleiben unangetastet."""
import logging
import os
import threading
import time
import urllib.error

from . import services
from .completeness import _norm

log = logging.getLogger("laterna.arr")
CACHE_SECONDS = 600
_lock = threading.Lock()
_cache: dict = {"at": 0.0, "tv": {}, "movie": {}, "series": {}, "whisparr": {}}
_ep_cache: dict[tuple[str, int], tuple[float, dict]] = {}


def radarr_settings() -> tuple[str, str]:
    return services.first("radarr")


def radarr_configured() -> bool:
    return all(radarr_settings())


errors: dict[str, str] = {}  # service name -> why its list could not be read (last attempt), for hints in the UI


def _why(e: Exception) -> str:
    code = getattr(e, "code", None)
    if code in (401, 403):
        return "lehnt die Anmeldung ab – der API-Schlüssel stimmt nicht (unter Metadaten & Dienste prüfen)"
    return f"ist nicht erreichbar ({e})"


def _rows(svc: dict, path: str) -> list[dict]:
    try:
        data = services.get_json(svc, path, timeout=60)
        errors.pop(svc.get("name") or "", None)
        return data if isinstance(data, list) else []
    except (urllib.error.URLError, OSError, ValueError) as e:
        log.warning("%s nicht erreichbar: %s", svc.get("name"), e)
        errors[svc.get("name") or ""] = _why(e)
        return []


def problem(kind: str) -> str | None:
    """Why no instance of this type (sonarr/radarr/...) could be read, None when one works or none is set up."""
    svcs = services.of_type(kind)
    bad = [s.get("name") or kind for s in svcs if (s.get("name") or "") in errors]
    if svcs and len(bad) == len(svcs):
        return f"{bad[0]} {errors[bad[0]]}"
    return None


def _by_folder(kind: str, path: str) -> dict[str, dict]:
    """Folder name -> record over ALL instances of a type (first instance wins on the same folder name);
    every record remembers its instance in "_svc"."""
    out: dict[str, dict] = {}
    for svc in services.of_type(kind):
        for r in _rows(svc, path):
            f = _norm(os.path.basename((r.get("path") or "").rstrip("/")))
            if f and f not in out:
                out[f] = {**r, "_svc": svc}
    return out


def invalidate() -> None:
    _cache["at"] = 0.0


def _maps() -> dict:
    with _lock:
        if time.time() - _cache["at"] > CACHE_SECONDS:
            series = _by_folder("sonarr", "/api/v3/series")
            movies = _by_folder("radarr", "/api/v3/movie")
            _cache["series"] = series
            _cache["movies"] = movies  # folder name -> Radarr record (with "_svc"), for moving files (mover.py)
            _cache["tv"] = {f: int(r["tmdbId"]) for f, r in series.items() if r.get("tmdbId")}
            _cache["movie"] = {f: int(r["tmdbId"]) for f, r in movies.items() if r.get("tmdbId")}
            # film series (TMDB collection) per folder and per TMDB-ID of the film
            _cache["movie_col"] = {f: r["collection"] for f, r in movies.items() if (r.get("collection") or {}).get("tmdbId")}
            _cache["movie_col_tmdb"] = {int(r["tmdbId"]): r["collection"] for r in movies.values()
                                        if r.get("tmdbId") and (r.get("collection") or {}).get("tmdbId")}
            _cache["whisparr"] = _by_folder("whisparr", "/api/v3/movie")
            _cache["artists"] = _by_folder("lidarr", "/api/v1/artist")  # for moving music (mover.py)
            _cache["at"] = time.time()
        return _cache


def folder_of(item: dict) -> str | None:
    """Ordnername, unter dem Sonarr/Radarr den Titel führen: Serie = Serienordner, Film = Ordner der Filmdatei."""
    if item.get("type") == "show":
        f = item.get("folder")
    elif item.get("type") == "movie":
        f = os.path.dirname(item.get("path") or "")
    else:
        return None
    return os.path.basename((f or "").rstrip("/")) or None


def tmdb_for(item: dict) -> int | None:
    """TMDB-ID laut Sonarr (Serie) bzw. Radarr (Film), None = unbekannt / nicht eingerichtet / von Hand zugeordnet."""
    if item.get("tmdb_manual"):
        return None
    folder = folder_of(item)
    if not folder:
        return None
    m = _maps()["tv" if item["type"] == "show" else "movie"]
    return m.get(_norm(folder))


def radarr_collection(item: dict) -> tuple[int, str] | None:
    """Film series laut Radarr: (TMDB-ID der Collection, Name), None = keine Reihe / nicht in Radarr / kein Radarr."""
    if item.get("type") != "movie" or not services.of_type("radarr"):
        return None
    maps = _maps()
    folder = folder_of(item)
    c = (maps.get("movie_col") or {}).get(_norm(folder)) if folder else None
    if not c and item.get("tmdb_id"):
        c = (maps.get("movie_col_tmdb") or {}).get(int(item["tmdb_id"]))
    return (int(c["tmdbId"]), c.get("title") or "") if c else None


def radarr_managed(item: dict) -> bool:
    """True if Radarr has this film (by folder or TMDB-ID) - then its series assignment (or none) is final."""
    if item.get("type") != "movie" or not services.of_type("radarr"):
        return False
    maps = _maps()
    folder = folder_of(item)
    if folder and _norm(folder) in (maps.get("movie") or {}):
        return True
    return bool(item.get("tmdb_id")) and int(item["tmdb_id"]) in set((maps.get("movie") or {}).values())


def sonarr_episodes(show: dict) -> dict[tuple[int, int], dict]:
    """TheTVDB's episodes of a show as Sonarr has them (Sonarr numbers and names the files after TheTVDB):
    {(season, episode): {"id", "title", "overview", "air_date", "still_url"}}. Empty without Sonarr / unknown folder.
    Works without an own TheTVDB key - Sonarr gets the data through its own metadata service."""
    folder = folder_of(show)
    if not folder:
        return {}
    series = _maps()["series"].get(_norm(folder))
    if not series:
        return {}
    sid, svc = series["id"], series["_svc"]
    hit = _ep_cache.get((svc["id"], sid))
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    out: dict[tuple[int, int], dict] = {}
    for e in _rows(svc, f"/api/v3/episode?seriesId={sid}&includeImages=true"):
        still = next((i.get("remoteUrl") or i.get("url") for i in e.get("images") or [] if i.get("coverType") == "screenshot"), None)
        out[(e.get("seasonNumber"), e.get("episodeNumber"))] = {
            "id": f"sonarr:{e.get('id')}", "title": e.get("title") or "", "overview": e.get("overview") or None,
            "air_date": e.get("airDate") or None, "still_url": still if still and still.startswith("http") else None}
    _ep_cache[(svc["id"], sid)] = (time.time(), out)
    return out


_file_cache: dict[tuple[str, int], tuple[float, dict]] = {}


def sonarr_original_names(show: dict) -> dict[str, str]:
    """Name of every episode file of a show as it was downloaded, before Sonarr renamed it: {file name (lower case):
    sceneName, else the file name of originalFilePath}. Empty without Sonarr / unknown folder / Sonarr does not know it.
    Tells a title that came with the release from one that Sonarr put into the name when renaming."""
    folder = folder_of(show)
    if not folder:
        return {}
    series = _maps()["series"].get(_norm(folder))
    if not series:
        return {}
    sid, svc = series["id"], series["_svc"]
    hit = _file_cache.get((svc["id"], sid))
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    out: dict[str, str] = {}
    for f in _rows(svc, f"/api/v3/episodefile?seriesId={sid}"):
        name = os.path.basename((f.get("relativePath") or f.get("path") or "").replace("\\", "/"))
        orig = (f.get("sceneName") or "").strip() or os.path.basename((f.get("originalFilePath") or "").replace("\\", "/"))
        if name and orig:
            out[name.lower()] = orig
    _file_cache[(svc["id"], sid)] = (time.time(), out)
    return out


def _img(images: list | None, kind: str) -> str | None:
    url = next((i.get("remoteUrl") for i in images or [] if i.get("coverType") == kind and i.get("remoteUrl")), None)
    return url if url and url.startswith("http") else None


def artwork(item: dict) -> dict:
    """Pictures Radarr (film) or Sonarr (show) know for a title - fallback when TMDB has none:
    {"poster": url, "backdrop": url, "seasons": {number: url}}. Only public addresses (remoteUrl: TMDB, TheTVDB,
    fanart.tv); empty without Radarr/Sonarr or when the folder is not theirs."""
    folder = folder_of(item)
    if not folder or item.get("type") not in ("movie", "show"):
        return {}
    r = _maps()["series" if item["type"] == "show" else "movies"].get(_norm(folder))
    if not r:
        return {}
    out = {"poster": _img(r.get("images"), "poster"), "backdrop": _img(r.get("images"), "fanart"), "seasons": {}}
    for s in r.get("seasons") or []:
        u = _img(s.get("images"), "poster")
        if u and s.get("seasonNumber") is not None:
            out["seasons"][int(s["seasonNumber"])] = u
    return out


def whisparr_movie(item: dict) -> dict | None:
    """Whisparr's record for a film folder (TMDB does not know these titles), None = not managed by Whisparr."""
    folder = folder_of(item)
    return _maps()["whisparr"].get(_norm(folder)) if folder and item.get("type") == "movie" else None
