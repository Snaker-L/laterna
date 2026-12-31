"""Suche & Anfragen: Filme, Serien und Musik finden, die (noch) nicht in Laterna sind, und anfordern - zentral in
Laterna statt in Seerr, Sonarr, Radarr und Lidarr einzeln.

Suche: TMDB (Filme, Serien), Lidarr (Künstler, Alben). Zu jedem Treffer: in Laterna vorhanden (Link), in Radarr/Sonarr/
Lidarr (überwacht, Datei da), Status in Seerr (angefragt, wird geladen, verfügbar) und Links zum Öffnen dort.
Anfordern: über Seerr (angefragt im Namen des Laterna-Profils, wenn es in Seerr denselben Benutzernamen hat) oder
direkt in Radarr/Sonarr/Lidarr. Sofort geladen wird nur, was ein Hauptadmin anfordert; alle anderen (auch Admins anderer
Haushalte und Unterkonten) stellen eine Anfrage, die ein Hauptadmin freigibt (Wunsch 2026-12-31) - auch über Seerr,
das sonst ohne passenden Seerr-Benutzer als Admin angefragt und gleich geladen hätte. Einstellung "requests_mode":
"approve" (Anfragen) oder "off" (nur Hauptadmins). Einzelnen Benutzern lässt sich Suche und Anfragen ganz abschalten
(users.no_discover). Offene Anfragen in der Tabelle media_requests."""
import json
import logging
import threading
import time
import urllib.parse

import httpx

from . import db, metadata, services

log = logging.getLogger("laterna.discover")
IMG = "https://image.tmdb.org/t/p/w342"
_cache: dict = {}
_lock = threading.Lock()
SEERR_STATUS = {2: "angefragt", 3: "wird geladen", 4: "teilweise verfügbar", 5: "verfügbar"}


def _cached(key: str, ttl: float, fn):
    with _lock:
        hit = _cache.get(key)
        if hit and time.time() - hit[0] < ttl:
            return hit[1]
    val = fn()
    with _lock:
        _cache[key] = (time.time(), val)
    return val


def invalidate() -> None:
    with _lock:
        _cache.clear()


def requests_mode() -> str:
    m = db.get_setting("requests_mode") or "approve"
    return m if m == "off" else "approve"  # the old "auto" (everyone directly) no longer exists: a request instead


def can_add(user: dict) -> bool:
    """Loads right away (Radarr/Sonarr/Lidarr or Seerr) and approves requests: only the Hauptadmins."""
    from . import auth
    return auth.is_owner(user)


def can_discover(user: dict) -> bool:
    return bool(user) and not user.get("no_discover")


def _web(svc: dict) -> str:
    return (svc.get("web_url") or svc.get("url") or "").rstrip("/")


# ---------------------------------------------------------------- was es schon gibt

def _arr_index(kind: str) -> dict:
    """tmdbId/mbid -> Eintrag in Radarr/Sonarr/Lidarr (alle Instanzen), 2 Minuten zwischengespeichert."""
    def load():
        out = {}
        t, path = {"movie": ("radarr", "/api/v3/movie"), "tv": ("sonarr", "/api/v3/series"), "music": ("lidarr", "/api/v1/artist")}[kind]
        for svc in services.of_type(t):
            try:
                rows = services.get_json(svc, path, timeout=30) or []
            except Exception as e:  # noqa: BLE001
                log.info("%s nicht abfragbar: %s", svc.get("name"), e)
                continue
            for r in rows:
                key = r.get("foreignArtistId") if kind == "music" else r.get("tmdbId")
                if not key:
                    continue
                stats = r.get("statistics") or {}
                have = r.get("hasFile") if kind == "movie" else (stats.get("episodeFileCount") or stats.get("trackFileCount") or 0) > 0
                slug = r.get("titleSlug") or r.get("foreignArtistId") or r.get("tmdbId")
                link = f"{_web(svc)}/{'movie' if kind == 'movie' else 'series' if kind == 'tv' else 'artist'}/{slug}"
                out[str(key)] = {"service": svc.get("name"), "monitored": bool(r.get("monitored")), "have": bool(have), "link": link,
                                 "tvdb": r.get("tvdbId"), "langs": _arr_langs((r.get("movieFile") or {}).get("languages"))}
        return out
    return _cached(f"arr:{kind}", 120, load)


# Radarr nennt Sprachen beim Namen ("German", "English" …)
_LANG_BY_NAME = {"german": "de", "english": "en", "french": "fr", "spanish": "es", "italian": "it", "japanese": "ja", "polish": "pl",
                 "hungarian": "hu", "portuguese": "pt", "czech": "cs", "russian": "ru", "chinese": "zh", "turkish": "tr", "dutch": "nl",
                 "korean": "ko", "swedish": "sv", "danish": "da", "norwegian": "no", "finnish": "fi", "greek": "el", "arabic": "ar",
                 "hebrew": "he", "thai": "th", "hindi": "hi", "telugu": "te", "tamil": "ta", "ukrainian": "uk"}


def _arr_langs(langs) -> str:
    out = []
    for x in langs or []:
        c = _LANG_BY_NAME.get(str((x or {}).get("name") or "").strip().lower())
        if c and c not in out:
            out.append(c)
    return ",".join(out)


def _laterna_index() -> dict:
    """(kind, tmdb_id) -> (item id, Tonsprachen "de,en"); Künstler über den Namen."""
    out = {}
    for r in db.q("SELECT id, type, tmdb_id, title, audio_langs FROM items WHERE type IN ('movie','show','artist') AND missing = 0"):
        if r["type"] == "artist":
            out[("music", (r["title"] or "").strip().lower())] = (r["id"], "")
        elif r["tmdb_id"]:
            out[("movie" if r["type"] == "movie" else "tv", str(r["tmdb_id"]))] = (r["id"], r["audio_langs"] or "")
    return out


def _seerr() -> dict | None:
    return next(iter(services.of_type("seerr")), None)


def _seerr_search(q: str) -> list[dict] | None:
    """Seerrs eigene Suche (Seerr hat einen eigenen TMDB-Zugang): Treffer samt Status. None = nicht erreichbar."""
    svc = _seerr()
    if not svc:
        return None

    def load():
        try:
            return services.get_json(svc, "/api/v1/search?" + urllib.parse.urlencode({"query": q, "page": 1, "language": metadata.tmdb_language()},
                                                                                      quote_via=urllib.parse.quote), timeout=15)
        except Exception as e:  # noqa: BLE001
            log.info("Seerr-Suche fehlgeschlagen: %s", e)
            return None
    d = load()
    return None if d is None else d.get("results", [])


def _from_tmdb_row(r: dict, mt: str) -> dict:
    date = r.get("release_date") or r.get("first_air_date") or r.get("releaseDate") or r.get("firstAirDate") or ""
    poster = r.get("poster_path") or r.get("posterPath")
    return {"kind": mt, "tmdb_id": r.get("id"), "title": r.get("title") or r.get("name") or "", "original": r.get("original_title") or r.get("original_name") or r.get("originalTitle") or r.get("originalName"),
            "year": int(date[:4]) if date[:4].isdigit() else None, "overview": (r.get("overview") or "")[:400],
            "poster": IMG + poster if poster else None, "popularity": r.get("popularity") or 0}


# ---------------------------------------------------------------- Suche

def search(q: str, kind: str = "all") -> dict:
    q = (q or "").strip()
    if len(q) < 2:
        return {"items": []}
    items, seerr, error = [], {}, None
    if kind in ("all", "movie", "tv"):
        rows = _seerr_search(q)
        if rows is not None:  # Seerr: Treffer und Status in einem
            for r in rows:
                if r.get("mediaType") in ("movie", "tv") and (kind == "all" or r["mediaType"] == kind):
                    items.append(_from_tmdb_row(r, r["mediaType"]))
                    st = (r.get("mediaInfo") or {}).get("status")
                    if st:
                        seerr[(r["mediaType"], str(r.get("id")))] = st
        else:
            try:
                items += _search_tmdb(q, kind)
            except ValueError as e:
                error = str(e)
    if kind in ("all", "music") and services.of_type("lidarr"):
        items += _search_music(q)
    have = _laterna_index()
    svc = _seerr()
    for it in items:
        k = it["kind"]
        key = it.get("tmdb_id") or it.get("mbid")
        hit = have.get((k, str(key))) if k != "music" else have.get(("music", it["title"].strip().lower()))
        it["laterna_id"], it["langs"] = hit or (None, "")
        arr = _arr_index(k).get(str(key)) if key else None
        it["arr"] = arr
        if not it["langs"] and arr and arr.get("have"):
            it["langs"] = arr.get("langs") or ""   # noch nicht in Laterna eingelesen: Sprache laut Radarr
        st = seerr.get((k, str(key)))
        it["seerr"] = SEERR_STATUS.get(st) if st else None
        links = []
        if svc and k in ("movie", "tv"):
            links.append({"label": "Seerr", "url": f"{_web(svc)}/{k}/{key}"})
        if arr:
            links.append({"label": arr["service"], "url": arr["link"]})
        it["links"] = links
    return {"items": items, "error": error, "seerr": bool(svc), "arr": {k: bool(services.of_type(t)) for k, t in (("movie", "radarr"), ("tv", "sonarr"), ("music", "lidarr"))},
            "mode": requests_mode()}  # can_add is added per user by the API


def _search_tmdb(q: str, kind: str) -> list[dict]:
    if not metadata.api_key():
        raise ValueError("Kein TMDB-Schlüssel eingetragen und kein Seerr eingerichtet – unter Einstellungen › Metadaten & Dienste ergänzen")
    key = f"tmdb:{kind}:{q.lower()}"
    with _lock:
        hit = _cache.get(key)
    if hit and time.time() - hit[0] < 600:
        d = hit[1]
    else:
        path = {"all": "/search/multi", "movie": "/search/movie", "tv": "/search/tv"}[kind]
        try:
            with httpx.Client(timeout=15, headers=metadata.tmdb_headers()) as c:
                r = c.get(f"{metadata.TMDB}{path}", params=metadata.tmdb_params(query=q, include_adult="false", page=1, language=metadata.tmdb_language()))
        except httpx.HTTPError as e:
            raise ValueError(f"TMDB nicht erreichbar ({e})") from None
        if r.status_code == 401:
            raise ValueError("TMDB lehnt den API-Schlüssel ab – unter Einstellungen › Metadaten & Dienste prüfen (oder Seerr eintragen, dann sucht Laterna dort)")
        if r.status_code != 200:
            raise ValueError(f"TMDB antwortet mit Fehler {r.status_code}")
        d = r.json()
        with _lock:
            _cache[key] = (time.time(), d)
    out = []
    for r in d.get("results", []):
        mt = r.get("media_type") or ("movie" if kind == "movie" else "tv")
        if mt in ("movie", "tv"):
            out.append(_from_tmdb_row(r, mt))
    return out


def _search_music(q: str) -> list[dict]:
    svc = services.of_type("lidarr")[0]

    def load():
        try:
            return services.get_json(svc, "/api/v1/artist/lookup?" + urllib.parse.urlencode({"term": q}), timeout=30) or []
        except Exception as e:  # noqa: BLE001
            log.info("Lidarr-Suche fehlgeschlagen: %s", e)
            return []
    out = []
    for r in _cached(f"lidarr:{q.lower()}", 600, load)[:15]:
        img = next((i.get("remoteUrl") or i.get("url") for i in r.get("images") or [] if i.get("coverType") in ("poster", "cover")), None)
        out.append({"kind": "music", "mbid": r.get("foreignArtistId"), "title": r.get("artistName") or "", "year": None,
                    "overview": (r.get("overview") or "")[:400], "poster": img, "subtitle": r.get("disambiguation") or r.get("artistType") or ""})
    return out


# ---------------------------------------------------------------- Ziele in Radarr/Sonarr/Lidarr

def arr_options(kind: str) -> list[dict]:
    """Je Instanz: Qualitätsprofile und Ordner (für den Admin im Anfrage-Dialog)."""
    t = {"movie": "radarr", "tv": "sonarr", "music": "lidarr"}[kind]
    v = "v1" if t == "lidarr" else "v3"
    out = []
    for svc in services.of_type(t):
        try:
            prof = services.get_json(svc, f"/api/{v}/qualityprofile", timeout=15) or []
            roots = services.get_json(svc, f"/api/{v}/rootfolder", timeout=15) or []
            meta = services.get_json(svc, "/api/v1/metadataprofile", timeout=15) if t == "lidarr" else []
        except Exception as e:  # noqa: BLE001
            out.append({"id": svc["id"], "name": svc.get("name"), "error": str(e)})
            continue
        out.append({"id": svc["id"], "name": svc.get("name"), "profiles": [{"id": p["id"], "name": p["name"]} for p in prof],
                    "roots": [r["path"] for r in roots], "metadata": [{"id": m["id"], "name": m["name"]} for m in meta or []]})
    return out


def _defaults() -> dict:
    try:
        return json.loads(db.get_setting("requests_defaults") or "{}")
    except ValueError:
        return {}


def _pick(kind: str, opts: dict | None) -> tuple[dict, dict]:
    """Instanz + Profil/Ordner: gewählt, sonst die zuletzt benutzten, sonst die ersten."""
    t = {"movie": "radarr", "tv": "sonarr", "music": "lidarr"}[kind]
    svcs = services.of_type(t)
    if not svcs:
        raise ValueError(f"Kein {t.capitalize()} eingerichtet (Einstellungen › Metadaten & Dienste)")
    want = {**_defaults().get(kind, {}), **{k: v for k, v in (opts or {}).items() if v not in (None, "")}}
    svc = next((s for s in svcs if s["id"] == want.get("service")), svcs[0])
    o = next((x for x in arr_options(kind) if x["id"] == svc["id"]), None)
    if not o or o.get("error"):
        raise ValueError(f"{svc.get('name')} nicht erreichbar: {(o or {}).get('error', '')}")
    prof = next((p["id"] for p in o["profiles"] if str(p["id"]) == str(want.get("profile"))), o["profiles"][0]["id"] if o["profiles"] else None)
    root = want.get("root") if want.get("root") in o["roots"] else (o["roots"][0] if o["roots"] else None)
    metap = next((m["id"] for m in o["metadata"] if str(m["id"]) == str(want.get("metadata"))), o["metadata"][0]["id"] if o["metadata"] else None)
    if not prof or not root:
        raise ValueError(f"{svc.get('name')}: kein Qualitätsprofil oder Stammordner eingerichtet")
    chosen = {"service": svc["id"], "profile": prof, "root": root, "metadata": metap}
    d = _defaults()
    d[kind] = chosen
    db.set_setting("requests_defaults", json.dumps(d))
    return svc, chosen


def add_to_arr(kind: str, key: str, opts: dict | None = None) -> str:
    """Titel in Radarr/Sonarr/Lidarr anlegen und gleich suchen lassen. Gibt eine Meldung zurück."""
    svc, c = _pick(kind, opts)
    if kind == "movie":
        found = services.get_json(svc, f"/api/v3/movie/lookup/tmdb?tmdbId={int(key)}", timeout=30)
        if isinstance(found, list):
            found = found[0] if found else None
        if not found:
            raise ValueError("Radarr kennt diesen Film nicht")
        if found.get("id"):
            return f"Schon in {svc.get('name')}"
        body = {**found, "qualityProfileId": c["profile"], "rootFolderPath": c["root"], "monitored": True, "minimumAvailability": "released",
                "addOptions": {"searchForMovie": True}}
        services.send_json(svc, "POST", "/api/v3/movie", body)
    elif kind == "tv":
        with httpx.Client(timeout=15, headers=metadata.tmdb_headers()) as cl:
            ext = metadata._get(cl, f"/tv/{int(key)}/external_ids") or {}
        term = f"tvdb:{ext['tvdb_id']}" if ext.get("tvdb_id") else f"tmdb:{int(key)}"
        res = services.get_json(svc, "/api/v3/series/lookup?" + urllib.parse.urlencode({"term": term}), timeout=30) or []
        found = res[0] if res else None
        if not found:
            raise ValueError("Sonarr findet diese Serie nicht (keine TheTVDB-Zuordnung?)")
        if found.get("id"):
            return f"Schon in {svc.get('name')}"
        body = {**found, "qualityProfileId": c["profile"], "rootFolderPath": c["root"], "monitored": True, "seasonFolder": True,
                "addOptions": {"monitor": "all", "searchForMissingEpisodes": True}}
        try:  # Sonarr v3 braucht ein Sprachprofil, v4 kennt keins mehr
            lp = services.get_json(svc, "/api/v3/languageprofile", timeout=10) or []
            if lp:
                body["languageProfileId"] = lp[0]["id"]
        except Exception:  # noqa: BLE001
            pass
        services.send_json(svc, "POST", "/api/v3/series", body)
    else:
        res = services.get_json(svc, "/api/v1/artist/lookup?" + urllib.parse.urlencode({"term": f"lidarr:{key}"}), timeout=30) or []
        found = res[0] if res else None
        if not found:
            raise ValueError("Lidarr kennt diesen Künstler nicht")
        if found.get("id"):
            return f"Schon in {svc.get('name')}"
        body = {**found, "qualityProfileId": c["profile"], "metadataProfileId": c["metadata"], "rootFolderPath": c["root"], "monitored": True,
                "addOptions": {"monitor": "all", "searchForMissingAlbums": True}}
        services.send_json(svc, "POST", "/api/v1/artist", body)
    invalidate()
    return f"In {svc.get('name')} angelegt – die Suche nach Downloads läuft"


def to_seerr(kind: str, tmdb_id: int, user: dict) -> str:
    svc = _seerr()
    if not svc:
        raise ValueError("Kein Seerr eingerichtet")
    body = {"mediaType": kind, "mediaId": int(tmdb_id)}
    if kind == "tv":
        body["seasons"] = "all"
    uid = _seerr_user(svc, user)
    if uid:
        body["userId"] = uid
    services.send_json(svc, "POST", "/api/v1/request", body)
    invalidate()
    return "An Seerr geschickt" + ("" if uid else " (als Admin – dein Profil gibt es in Seerr nicht)")


# ---------------------------------------------------------------- Seerr: no Auto-Approve for the others

# Seerr permission bits: Auto-Approve (normal/movies/series and the same in 4K) - and "Manage Requests", with which Seerr
# approves a user's own requests too. Only the Hauptadmins may load right away (user wish 2026-12-31): Laterna takes
# these from every other Seerr user and from the defaults for new users. Seerr admins (and Seerr's owner, id 1) stay.
SEERR_ADMIN = 2
SEERR_MANAGE_REQUESTS = 16
SEERR_AUTO_APPROVE = 128 | 256 | 512 | 32768 | 65536 | 131072
SEERR_STRIP = SEERR_AUTO_APPROVE | SEERR_MANAGE_REQUESTS
SEERR_CHECK_EVERY = 900  # new Seerr users (first login via Laterna) lose it within 15 minutes
_seerr_last: dict = {}


def seerr_no_autoapprove() -> bool:
    return db.get_setting("seerr_no_autoapprove") != "0"  # on unless switched off


def enforce_seerr_permissions() -> dict:
    """Takes Auto-Approve (and Manage Requests) from every Seerr user except the Hauptadmins and Seerr admins, and from
    the defaults for new users. Returns {"users": [names changed], "defaults": bool, "error": str|None}."""
    out = {"users": [], "defaults": False, "error": None, "at": int(time.time())}
    svc = _seerr()
    if not svc or not seerr_no_autoapprove():
        return out
    try:
        main = services.get_json(svc, "/api/v1/settings/main", timeout=15) or {}
        dp = int(main.get("defaultPermissions") or 0)
        if dp & SEERR_STRIP:
            services.send_json(svc, "POST", "/api/v1/settings/main", {"defaultPermissions": dp & ~SEERR_STRIP}, timeout=15)
            out["defaults"] = True
        from . import auth
        owners = [db.q1("SELECT * FROM users WHERE id = ?", (i,)) for i in auth.owner_ids()]
        names = set()
        for o in filter(None, owners):
            names |= {(o.get(k) or "").lower() for k in ("username", "email", "full_name")} - {""}
        d = services.get_json(svc, "/api/v1/user?take=1000", timeout=15) or {}
        for u in d.get("results", []):
            perms = int(u.get("permissions") or 0)
            if u.get("id") == 1 or perms & SEERR_ADMIN or not perms & SEERR_STRIP:
                continue
            if {(u.get(k) or "").lower() for k in ("jellyfinUsername", "plexUsername", "username", "email", "displayName")} & names:
                continue  # a Hauptadmin's own Seerr user
            services.send_json(svc, "POST", f"/api/v1/user/{u['id']}/settings/permissions", {"permissions": perms & ~SEERR_STRIP}, timeout=15)
            out["users"].append(u.get("displayName") or u.get("username") or u.get("email") or str(u.get("id")))
        if out["users"] or out["defaults"]:
            log.info("Seerr: Auto-Approve ausgeschaltet für %s%s", ", ".join(out["users"]) or "-", " und für neue Benutzer" if out["defaults"] else "")
    except Exception as e:  # noqa: BLE001 - Seerr nicht erreichbar / alte Version: nächste Runde
        out["error"] = str(e)
        log.warning("Seerr-Rechte: %s", e)
    _seerr_last.clear()
    _seerr_last.update(out)
    return out


def seerr_loop(stop: threading.Event) -> None:
    if stop.wait(20):
        return
    while True:
        enforce_seerr_permissions()
        if stop.wait(SEERR_CHECK_EVERY):
            return


def _seerr_user(svc: dict, user: dict) -> int | None:
    """Seerr-Benutzer mit demselben Namen (Seerr meldet sich über Laterna an, die Namen stimmen dann überein)."""
    names = {(user.get("username") or "").lower(), (user.get("email") or "").lower(), (user.get("full_name") or "").lower()} - {""}
    try:
        d = services.get_json(svc, "/api/v1/user?take=500", timeout=15) or {}
    except Exception:  # noqa: BLE001
        return None
    for u in d.get("results", []):
        if {(u.get(k) or "").lower() for k in ("jellyfinUsername", "username", "email", "displayName")} & names:
            return u.get("id")
    return None


# ---------------------------------------------------------------- Anfragen (Profile ohne Admin-Rechte)

def request(user: dict, kind: str, key: str, title: str, year: int | None = None, poster: str | None = None, via: str = "arr",
            opts: dict | None = None) -> dict:
    if kind not in ("movie", "tv", "music"):
        raise ValueError("Unbekannte Art")
    if not can_discover(user):
        raise PermissionError("Suchen und Anfordern ist für dich ausgeschaltet")
    if via not in ("arr", "seerr"):
        raise ValueError("Unbekannter Weg")
    if via == "seerr" and kind == "music":
        raise ValueError("Musik geht nur über Lidarr")
    if can_add(user):  # Hauptadmin: right away
        if via == "seerr":
            return {"status": "sent", "message": to_seerr(kind, int(key), user)}
        msg = add_to_arr(kind, key, opts)
        db.ex("""INSERT INTO media_requests(user_id, kind, ext_id, title, year, poster, status, created_at, decided_at, decided_by, via)
                 VALUES(?,?,?,?,?,?, 'approved', ?, ?, ?, 'arr')""", (user["id"], kind, str(key), title[:300], year, poster, db.now(), db.now(), user["id"]))
        return {"status": "approved", "message": msg}
    if requests_mode() == "off":
        raise ValueError("Anfragen sind ausgeschaltet – frag den Admin")
    if db.q1("SELECT 1 FROM media_requests WHERE kind = ? AND ext_id = ? AND status = 'pending'", (kind, str(key))):
        return {"status": "pending", "message": "Ist schon angefragt"}
    db.ex("""INSERT INTO media_requests(user_id, kind, ext_id, title, year, poster, status, created_at, via) VALUES(?,?,?,?,?,?, 'pending', ?, ?)""",
          (user["id"], kind, str(key), title[:300], year, poster, db.now(), via))
    try:
        from . import events
        events.record("request", f"Neue Anfrage: {title}" + (f" ({year})" if year else ""))
    except Exception:  # noqa: BLE001
        pass
    return {"status": "pending", "message": "Angefragt – der Admin gibt es frei"}


def list_requests(user: dict) -> list[dict]:
    names = {u["id"]: u["full_name"] or u["username"] for u in db.q("SELECT id, full_name, username FROM users")}
    rows = db.q("SELECT * FROM media_requests" + ("" if can_add(user) else " WHERE user_id = ?") + " ORDER BY status = 'pending' DESC, created_at DESC LIMIT 300",
                () if can_add(user) else (user["id"],))
    return [{**r, "user": names.get(r["user_id"], "?"), "decided_by_name": names.get(r["decided_by"]) if r["decided_by"] else None} for r in rows]


def decide(req_id: int, approve: bool, admin: dict, opts: dict | None = None, note: str = "") -> dict:
    r = db.q1("SELECT * FROM media_requests WHERE id = ?", (req_id,))
    if not r:
        raise ValueError("Anfrage nicht gefunden")
    if r["status"] != "pending":
        raise ValueError("Diese Anfrage ist schon erledigt")
    if not approve:
        msg = "Abgelehnt"
    elif r.get("via") == "seerr":  # in the name of whoever asked (their Seerr user, if there is one)
        asker = db.q1("SELECT * FROM users WHERE id = ?", (r["user_id"],)) or admin
        msg = to_seerr(r["kind"], int(r["ext_id"]), asker)
    else:
        msg = add_to_arr(r["kind"], r["ext_id"], opts)
    db.ex("UPDATE media_requests SET status = ?, decided_at = ?, decided_by = ?, note = ? WHERE id = ?",
          ("approved" if approve else "declined", db.now(), admin["id"], note[:300] or None, req_id))
    return {"message": msg}
