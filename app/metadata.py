"""Metadata provider: TMDB (optional API key) with image cache; graceful without key."""
import json
import logging
import os
import re
import shutil
import threading
import time
from pathlib import Path

import httpx

from . import config, db, tvdbweb

log = logging.getLogger("laterna.metadata")
TMDB = "https://api.themoviedb.org/3"
IMG = "https://image.tmdb.org/t/p"


def api_key() -> str:
    return (db.get_setting("tmdb_api_key") or config.TMDB_API_KEY or "").strip()


def _is_bearer(key: str) -> bool:
    """TMDB offers two credentials: the short v3 'API-Schlüssel' (32 hex chars, ?api_key=) and the long
    'API-Lesezugriffstoken' (a JWT starting with eyJ, sent as Authorization: Bearer). Both work for v3."""
    return key.startswith("eyJ") or len(key) > 64


def tmdb_params(**params) -> dict:
    key = api_key()
    if key and not _is_bearer(key):
        params["api_key"] = key
    return params


def tmdb_headers() -> dict:
    key = api_key()
    h = {"Accept": "application/json"}
    if key and _is_bearer(key):
        h["Authorization"] = "Bearer " + key
    return h


_local = threading.local()  # per-thread language override (library setting) while a library/item is refreshed


def language() -> str:
    return getattr(_local, "lang", None) or db.get_setting("metadata_language") or config.METADATA_LANGUAGE


KEEP_REGION = {"pt-BR", "zh-TW", "zh-CN", "zh-HK", "es-MX", "fr-CA"}


def tmdb_language() -> str:
    """TMDB rarely has regional translations (de-AT, de-CH): it then answers in English. The plain language
    code ("de") returns the main German translation. Region-specific variants that differ a lot are kept."""
    lang = language()
    return lang if lang in KEEP_REGION or "-" not in lang else lang.split("-")[0]


def _library_language(lib_id: int | None) -> str | None:
    row = db.q1("SELECT language, options FROM libraries WHERE id = ?", (lib_id,)) if lib_id else None
    try:
        _local.country = (json.loads((row or {}).get("options") or "{}").get("rating_country") or "").upper() or None
    except ValueError:
        _local.country = None
    return (row or {}).get("language") or None


def rating_country() -> str:
    """Country whose age ratings are used: library setting, else the region of the metadata language (de-AT -> AT)."""
    lang = language()
    return getattr(_local, "country", None) or (lang.split("-")[1].upper() if "-" in lang else "DE")


JOBS_DE = {  # TMDB job -> German label (order = importance)
    "Director": "Regie", "Creator": "Idee", "Screenplay": "Drehbuch", "Writer": "Drehbuch", "Teleplay": "Drehbuch", "Story": "Geschichte",
    "Novel": "Romanvorlage", "Characters": "Figuren", "Executive Producer": "Geschäftsführender Produzent", "Producer": "Produzent",
    "Co-Executive Producer": "Ko-Geschäftsführender Produzent", "Co-Producer": "Koproduzent", "Associate Producer": "Produktionspartner",
    "Supervising Producer": "Leitender Produzent", "Original Music Composer": "Komponist", "Music": "Musik", "Director of Photography": "Kamera",
    "Editor": "Schnitt", "Casting": "Casting", "Production Design": "Szenenbild", "Art Direction": "Art Direction",
    "Costume Design": "Kostümbild", "Makeup Artist": "Maske", "Visual Effects Supervisor": "Visuelle Effekte", "Stunt Coordinator": "Stunts",
    "Sound Designer": "Sounddesign", "Supervising Sound Editor": "Tonschnitt", "Sound Assistant": "Tonassistenz",
}
_JOB_ORDER = {j: i for i, j in enumerate(JOBS_DE)}
# series: like Plex, creators and producers first, episode directors/writers only a few
_TV_ORDER = {j: i for i, j in enumerate(["Creator", "Executive Producer", "Co-Executive Producer", "Producer", "Supervising Producer", "Co-Producer",
                                          "Associate Producer", "Original Music Composer", "Music", "Director", "Screenplay", "Writer", "Teleplay"])}
_TV_ORDER.update({j: 100 + i for i, j in enumerate(JOBS_DE) if j not in _TV_ORDER})


def _job(c: dict) -> str:
    return c.get("job") or ((c.get("jobs") or [{}])[0].get("job") or "")


def _job_rank(job: str) -> int:
    return _JOB_ORDER.get(job, 999)


def _extra(d: dict, kind: str) -> str:
    """Cast & crew, trailer, tagline, studio, vote count - shown on the detail page."""
    credits = d.get("aggregate_credits") if kind == "tv" else d.get("credits")
    cast = []
    for c in (credits or {}).get("cast", [])[:40]:
        role = c.get("character") or ", ".join(r.get("character", "") for r in (c.get("roles") or [])[:1])
        cast.append({"name": c.get("name"), "role": role, "photo": f"https://image.tmdb.org/t/p/w185{c['profile_path']}" if c.get("profile_path") else None,
                     "id": c.get("id")})
    crew = []
    order = _TV_ORDER if kind == "tv" else _JOB_ORDER
    caps = {"Regie": 2, "Drehbuch": 3} if kind == "tv" else {"Drehbuch": 4, "Produzent": 4}
    per_role: dict[str, int] = {}
    for c in sorted((credits or {}).get("crew", []), key=lambda c: (order.get(_job(c), 999), -(c.get("popularity") or 0))):
        job = _job(c)
        de = JOBS_DE.get(job)
        if not de or any(x["name"] == c.get("name") for x in crew) or per_role.get(de, 0) >= caps.get(de, 99):
            continue
        per_role[de] = per_role.get(de, 0) + 1
        crew.append({"name": c.get("name"), "role": de, "photo": f"https://image.tmdb.org/t/p/w185{c['profile_path']}" if c.get("profile_path") else None, "id": c.get("id")})
        if len(crew) >= 24:
            break
    for c in d.get("created_by", [])[:3]:
        if not any(x["name"] == c.get("name") for x in crew):
            crew.insert(0, {"name": c.get("name"), "role": "Idee", "photo": f"https://image.tmdb.org/t/p/w185{c['profile_path']}" if c.get("profile_path") else None, "id": c.get("id")})
    vids = [v for v in (d.get("videos") or {}).get("results", []) if v.get("site") == "YouTube" and v.get("type") in ("Trailer", "Teaser")]
    vids.sort(key=lambda v: (v.get("type") != "Trailer", not v.get("official")))
    return json.dumps({"cast": cast, "crew": crew, "trailer_youtube": vids[0]["key"] if vids else None, "tagline": d.get("tagline") or None,
                       **_labels(d), "vote_count": d.get("vote_count"), "runtime": d.get("runtime"), "status": d.get("status"),
                       **({"tvdb_id": (d.get("external_ids") or {}).get("tvdb_id")} if kind == "tv" else {})})


def _labels(d: dict) -> dict:
    """Studio (first production company) and, for shows, the network (broadcaster/streaming service) with their TMDB logo
    paths - the home rows "Sender" and "Studios" are built from these. A show without production companies keeps the
    network as its studio (as before)."""
    comps = d.get("production_companies") or []
    nets = d.get("networks") or []
    first = comps[0] if comps else (nets[0] if nets else {})
    return {"studio": first.get("name"), "studio_id": first.get("id"), "studio_logo": first.get("logo_path"),
            "network": nets[0].get("name") if nets else None, "network_id": nets[0].get("id") if nets else None,
            "network_logo": nets[0].get("logo_path") if nets else None}


VIDEO_TYPES_DE = {"Trailer": "Trailer", "Teaser": "Teaser", "Featurette": "Featurette", "Behind the Scenes": "Hinter den Kulissen",
                  "Clip": "Ausschnitt", "Bloopers": "Pannen"}
RELATED_MAX_AGE = 14 * 86400
RELATED_VERSION = 3  # bump to refetch everything after changing what is stored (3: film series name/sort key)
_COL_SUFFIX = re.compile(r"\s*[-–:]?\s*(Filmreihe|Film-Reihe|Reihe|Collection|Sammlung|Kollektion)\s*$", re.IGNORECASE)


# Story order where it differs from the release order: TMDB-ID of the film -> (series sort key, position).
# Star Wars: Episode I-II, The Clone Wars, III, Solo, Rogue One, IV-VI, The Mandalorian and Grogu, VII-IX
CHRONO = {tid: ("star wars", pos) for pos, tid in enumerate(
    (1893, 1894, 12180, 1895, 348350, 330459, 11, 1891, 1892, 1228710, 140607, 181808, 181812), start=1)}


def collection_sort(name: str | None) -> str | None:
    """Sort key of a film series: all its films sort under the series name, then by year
    ("2 Fast 2 Furious" next to "Fast & Furious 6" under "The Fast and the Furious Filmreihe" -> "fast and the furious").
    Partial series of one franchise share the key: "Star Trek-Filmreihe: Raumschiff Enterprise", "…: Das nächste
    Jahrhundert" and "…: Die Kelvin-Zeitachse" all sort as "star trek" ("Mission: Impossible Filmreihe" stays whole)."""
    from .scanner import sort_key  # noqa: PLC0415  (scanner imports metadata)
    name = name or ""
    head, sep, _ = name.partition(":")
    if sep and _COL_SUFFIX.search(head):
        name = head
    base = _COL_SUFFIX.sub("", name).strip()
    # "Superman (DCU) Filmreihe" and "Superman Filmreihe", "Spider-Man (Avengers)" and "Spider-Man": one franchise,
    # its films in year order (2026-11-30: Superman 2025 stood before Superman II)
    base = re.sub(r"\s*\([^)]*\)\s*$", "", base).strip() or base
    return sort_key(base) if base else None


def series_keys() -> int:
    """Sort key and position of every film (rel.col_sort / rel.col_order), from the stored series name without asking
    TMDB: story order from CHRONO, and films without a TMDB/Radarr series whose title starts with a series name
    ("Star Trek: Sektion 31") join that series - but only films Radarr does not manage: for those Radarr's assignment
    is final (Paw Patrol: only the three cinema films are a series there, the TV specials are not). A series sorts under the title of its first film in the library
    ("Batman Begins" under B, not under "The Dark Knight Filmreihe"), its films follow in order. Returns how many changed."""
    from . import arr  # noqa: PLC0415
    rows = db.q("SELECT id, type, tmdb_id, year, sort_title, path, extra FROM items WHERE type = 'movie' AND missing = 0 "
                "AND json_extract(extra, '$.rel.v') IS NOT NULL")
    parsed, keys = [], set()
    for r in rows:
        try:
            ex = json.loads(r["extra"])
        except ValueError:
            continue
        rel = ex.get("rel") or {}
        cs = collection_sort(rel.get("col_name")) if rel.get("col_id") else None
        order = None
        if r["tmdb_id"] in CHRONO:
            cs, order = CHRONO[r["tmdb_id"]]
        if cs:
            keys.add(cs)
        parsed.append((r, ex, rel, cs, order))
    longest_first = sorted(keys, key=len, reverse=True)
    seps = (":", " -", " –")
    # films in no series at all: "Street Fighter" (2026) and "Street Fighter - Die entscheidende Schlacht" (1994) belong
    # together, in year order (2026-11-30). Key = the shorter title another film's title starts with (+ ":" / " -").
    alone = {r["sort_title"] or "" for r, ex, rel, cs, order in parsed if not cs}
    alone_keys = sorted((a for a in alone if len(a) >= 4 and any(b != a and b.startswith(a + s) for b in alone for s in seps)),
                        key=len)
    grouped, first = [], {}
    for r, ex, rel, cs, order in parsed:
        st = r["sort_title"] or ""
        trailing = False
        if not cs:
            try:
                managed = arr.radarr_managed(r)
            except Exception:  # noqa: BLE001
                managed = False
            if not managed:
                cs = next((k for k in longest_first if st == k or any(st.startswith(k + s) for s in seps)), None)
            if not cs:  # "Superman Returns" next to the Superman films: series name + one more word (not "Up in the Air")
                cs = next((k for k in longest_first if len(k) >= 6 and st.startswith(k + " ") and " " not in st[len(k) + 1:].strip()), None)
            if not cs:
                cs = next((k for k in alone_keys if st == k or any(st.startswith(k + s) for s in seps)), None)
            if not cs and managed:
                # Radarr keeps them out of the series (Paw Patrol specials, Transformers 1986, Star Trek: Sektion 31,
                # the Carrie remakes): they stand right next to it instead of somewhere else under the letter - older
                # ones in front of the series ("Stargate" 1994 before "Stargate: Continuum"), newer ones after it
                cs = next((k for k in longest_first if len(k) >= 3 and (st == k or any(st.startswith(k + s) for s in seps))), None)
                trailing = bool(cs)
        if cs and not trailing:
            pos = (order if order is not None else r["year"] or 9999, st)
            if cs not in first or pos < first[cs]:
                first[cs] = pos
        grouped.append((r, ex, rel, cs, order, trailing))
    changed = 0
    for r, ex, rel, cs, order, trailing in grouped:
        if cs not in first:
            cs = None
        else:
            if trailing:
                y, fy = r["year"] or 9999, first[cs][0]
                order = y - 100000 if y < fy else y + 100000
            cs = first[cs][1]
        if rel.get("col_sort") != cs or rel.get("col_order") != order:
            rel["col_sort"], rel["col_order"] = cs, order
            ex["rel"] = rel
            db.ex("UPDATE items SET extra = ? WHERE id = ?", (json.dumps(ex), r["id"]))
            changed += 1
    if changed:
        log.info("Filmreihen-Sortierung: %d Filme neu eingeordnet", changed)
    return changed + show_keys()


def _compact(t: str) -> str:
    return "".join(c for c in t if c.isalnum())


def _starts_with_show(title: str, key: str) -> bool:
    """title begins with the show name key as whole words, spaces and dashes not counting:
    "dragon ball daima" with "dragonball", "stargate atlantis" with "stargate" - but not "stargateway" or "bingo" with "bing"."""
    k = _compact(key)
    n = 0
    for i, c in enumerate(title):
        if c.isalnum():
            if n == len(k) or c != k[n]:
                return False
            n += 1
            if n == len(k):
                return i + 1 == len(title) or not title[i + 1].isalnum()
    return False


def show_keys() -> int:
    """Shows of one franchise in year order (user wish 2026-12-01): "Dragonball" 1986, "Dragonball Z" 1989 … "Dragon Ball
    DAIMA" 2024 instead of DAIMA first because of the spelling; "Stargate" 1997, "Stargate: Infinity" 2002, "Stargate Atlantis"
    2004 …; "Scrubs – Die Anfänger" 2001 before "Scrubs" 2026. A show name (at least 4 letters) that other shows start with is
    the franchise; all its shows sort under the title of the oldest one, then by year (rel.col_sort / rel.col_order as for films)."""
    rows = db.q("SELECT id, year, sort_title, extra FROM items WHERE type = 'show' AND missing = 0")
    titles = {r["sort_title"] or "" for r in rows}
    keys = sorted({t for t in titles if len(_compact(t)) >= 4 and any(o != t and _starts_with_show(o, t) for o in titles)},
                  key=lambda t: len(_compact(t)))
    grouped, first = [], {}
    for r in rows:
        st = r["sort_title"] or ""
        k = next((k for k in keys if _starts_with_show(st, k)), None)  # shortest first: the whole franchise
        if k:
            pos = (r["year"] or 9999, st)
            if k not in first or pos < first[k]:
                first[k] = pos
        grouped.append((r, k))
    changed = 0
    for r, k in grouped:
        try:
            ex = json.loads(r["extra"] or "{}") or {}
        except ValueError:
            ex = {}
        rel = ex.get("rel") or {}
        cs = first[k][1] if k else None
        if rel.get("col_sort") != cs or rel.get("col_order") is not None:
            if not cs and not rel:
                continue
            rel["col_sort"], rel["col_order"] = cs, None
            ex["rel"] = rel
            db.ex("UPDATE items SET extra = ? WHERE id = ?", (json.dumps(ex), r["id"]))
            changed += 1
    if changed:
        log.info("Serien-Sortierung: %d Serien neu eingeordnet", changed)
    return changed


def related(item: dict, force: bool = False, regroup: bool = True) -> dict:
    """Detail page tabs "Empfehlungen" and "Extras": TMDB collection, recommendations, similar titles and all YouTube
    videos (German and English). Fetched on first view and cached in items.extra["rel"] for two weeks.
    regroup: a film in a series sorts right away with the others of it (series_keys); batch callers do that once at the end."""
    try:
        extra = json.loads(item.get("extra") or "{}")
    except ValueError:
        extra = {}
    rel = extra.get("rel")
    if not force and rel and rel.get("v") == RELATED_VERSION and time.time() - rel.get("at", 0) < RELATED_MAX_AGE:
        return rel
    kind = "movie" if item["type"] == "movie" else "tv" if item["type"] == "show" else None
    if not kind or not item.get("tmdb_id") or not api_key():
        return rel or {}
    with _client() as client:
        d = _get(client, f"/{kind}/{item['tmdb_id']}", append_to_response="videos,recommendations,similar,keywords",
                 include_video_language=f"{tmdb_language().split('-')[0]},en,null")
        if not d:
            return rel or {}
        col, col_id, col_name, col_src = [], None, None, None
        if kind == "movie":
            # film series: Radarr's assignment wins over TMDB's (both name a TMDB collection; Radarr is what the admin
            # curates), the name comes from TMDB in the metadata language ("Die Tribute von Panem Filmreihe")
            from . import arr  # noqa: PLC0415
            try:
                rc = arr.radarr_collection(item)
            except Exception:  # noqa: BLE001
                rc = None
            tc = d.get("belongs_to_collection") or {}
            if rc:
                col_id, col_name, col_src = rc[0], rc[1], "radarr"
            elif tc.get("id"):
                col_id, col_name, col_src = tc["id"], tc.get("name"), "tmdb"
            if col_id:
                c = _get(client, f"/collection/{col_id}") or {}
                col = [p["id"] for p in sorted(c.get("parts", []), key=lambda p: p.get("release_date") or "9999")]
                col_name = c.get("name") or (tc.get("name") if tc.get("id") == col_id else None) or col_name
    # "Extras": only the official trailers - no fan uploads, featurettes or clips
    vids = [v for v in (d.get("videos") or {}).get("results", []) if v.get("site") == "YouTube" and v.get("type") == "Trailer" and v.get("official")]
    order = list(VIDEO_TYPES_DE)
    vids.sort(key=lambda v: (order.index(v["type"]), v.get("iso_639_1") != tmdb_language().split("-")[0], not v.get("official")))  # German first
    rel = {"v": RELATED_VERSION, "at": int(time.time()), "kind": kind, "collection": col,
           "col_id": col_id, "col_name": col_name, "col_src": col_src, "col_sort": collection_sort(col_name) if col_id else None,
           "col_order": None,
           "recs": [r["id"] for r in (d.get("recommendations") or {}).get("results", [])][:40],
           "similar": [r["id"] for r in (d.get("similar") or {}).get("results", [])][:40],
           "kw": [k["id"] for k in (d.get("keywords") or {}).get("keywords" if kind == "movie" else "results", [])][:60],
           "videos": [{"key": v["key"], "name": v.get("name") or v["type"], "type": VIDEO_TYPES_DE[v["type"]],
                       "lang": v.get("iso_639_1")} for v in vids[:24]]}
    extra["rel"] = rel
    db.ex("UPDATE items SET extra = ? WHERE id = ?", (json.dumps(extra), item["id"]))
    if regroup and kind in ("movie", "tv"):
        # the key above is the series name; the other films of the series sort under the title of its first film
        # (and in year order) - without this the new film stood apart until the next 6-hour run (2026-11-29)
        series_keys() if kind == "movie" else show_keys()  # shows: same for a franchise (Dragonball, Stargate)
        row = db.q1("SELECT extra FROM items WHERE id = ?", (item["id"],))
        rel = (json.loads((row or {}).get("extra") or "{}") or {}).get("rel") or rel
    return rel


_after_scan_lock = threading.Lock()


def after_scan() -> None:
    """After a scan with new or changed films: their TMDB series data, Radarr's series (fresh, not the 10-minute
    cache - the new films are new there too) and the A-Z keys of all series, at once instead of within 6 hours."""
    if not _after_scan_lock.acquire(blocking=False):
        return  # one run at a time; it covers every film without data
    try:
        from . import arr  # noqa: PLC0415
        arr.invalidate()
        related_backfill()
        collection_check()
        series_keys()
    except Exception:  # noqa: BLE001
        log.exception("Filmreihen nach dem Scan fehlgeschlagen")
    finally:
        _after_scan_lock.release()


def related_backfill() -> None:
    """Fetch the TMDB keywords/recommendations of every film and show once (the recommendations compare all titles
    with each other, so they need the data of the whole library, not only of the titles opened so far)."""
    if not api_key():
        return
    rows = db.q("SELECT * FROM items WHERE type IN ('movie','show') AND missing = 0 AND tmdb_id IS NOT NULL "
                "AND (extra IS NULL OR json_extract(extra, '$.rel.v') IS NOT ?)", (RELATED_VERSION,))
    for it in rows:
        try:
            related(it, regroup=False)
        except Exception as e:  # one broken title must not stop the rest
            log.warning("Empfehlungsdaten %s: %s", it["title"], e)
        time.sleep(0.3)
    if rows:
        log.info("Empfehlungsdaten für %d Titel geladen", len(rows))
    series_keys()


def logo_backfill() -> None:
    """Home rows "Sender"/"Studios": fetch studio and network (name + TMDB logo) once for every film and show that was
    refreshed before these fields existed (json_type = NULL -> key missing). New titles get them with their metadata."""
    if not api_key():
        return
    rows = db.q("SELECT id, type, title, tmdb_id, extra FROM items WHERE type IN ('movie','show') AND missing = 0 AND tmdb_id IS NOT NULL "
                "AND (json_type(extra, '$.studio_logo') IS NULL OR (type = 'show' AND json_type(extra, '$.network_logo') IS NULL))")
    if not rows:
        return
    done = 0
    with _client() as client:
        for it in rows:
            d = _get(client, f"/{'tv' if it['type'] == 'show' else 'movie'}/{it['tmdb_id']}")
            if d is None:
                continue
            cur = db.q1("SELECT extra FROM items WHERE id = ?", (it["id"],))  # re-read: related() may have written meanwhile
            extra = json.loads((cur or it)["extra"] or "{}")
            extra.update(_labels(d))
            db.ex("UPDATE items SET extra = ? WHERE id = ?", (json.dumps(extra), it["id"]))
            done += 1
            time.sleep(0.3)
    log.info("Studio-/Sender-Logos für %d von %d Titeln geladen", done, len(rows))


def _pick_title_logo(images: dict | None) -> str:
    """The title logo (lettering of the title on a transparent ground, used by the streaming layouts instead of the title
    as text): German first, then English, then one without language; the best rated of those. "" = TMDB has none."""
    logos = (images or {}).get("logos") or []
    for lang in ("de", "en", None):
        cand = [x for x in logos if x.get("iso_639_1") == lang and x.get("file_path")]
        if cand:
            cand.sort(key=lambda x: (x.get("file_path", "").endswith(".svg"), -(x.get("vote_average") or 0), -(x.get("width") or 0)))
            return cand[0]["file_path"]
    return ""


def title_logos(item_ids: list[int] | None = None, limit: int | None = None) -> int:
    """Fetch the TMDB title logo (extra.title_logo, a TMDB path or "" if there is none) for films and shows that do not
    have the key yet; item_ids = only these (home banner), else everything (backfill after the start)."""
    if not api_key():
        return 0
    where = "type IN ('movie','show') AND missing = 0 AND tmdb_id IS NOT NULL AND json_type(extra, '$.title_logo') IS NULL"
    params: tuple = ()
    if item_ids:
        where += f" AND id IN ({','.join('?' * len(item_ids))})"
        params = tuple(item_ids)
    rows = db.q(f"SELECT id, type, tmdb_id FROM items WHERE {where}" + (f" LIMIT {int(limit)}" if limit else ""), params)
    done = 0
    with _client() as client:
        for it in rows:
            kind = "tv" if it["type"] == "show" else "movie"
            try:
                r = client.get(f"{TMDB}/{kind}/{it['tmdb_id']}/images", params=tmdb_params(include_image_language="de,en,null"))
                if r.status_code == 404:
                    imgs = {}
                elif r.status_code != 200:
                    continue
                else:
                    imgs = r.json()
            except httpx.HTTPError:
                continue
            cur = db.q1("SELECT extra FROM items WHERE id = ?", (it["id"],))
            extra = json.loads((cur or {}).get("extra") or "{}")
            extra["title_logo"] = _pick_title_logo(imgs)
            db.ex("UPDATE items SET extra = ? WHERE id = ?", (json.dumps(extra), it["id"]))
            done += 1
            if not item_ids:
                time.sleep(0.25)
    return done


def title_logo_backfill() -> None:
    n = title_logos()
    if n:
        log.info("Titel-Logos für %d Titel geladen", n)


_logo_busy: set[int] = set()


def title_logos_async(item_ids: list[int]) -> None:
    """Banner titles without a logo yet: load them in the background (the next page load shows them)."""
    ids = [i for i in item_ids if i not in _logo_busy]
    if not ids:
        return
    _logo_busy.update(ids)

    def run():
        try:
            title_logos(ids)
        finally:
            _logo_busy.difference_update(ids)
    threading.Thread(target=run, daemon=True, name="laterna-titlelogo").start()


def title_logo_url(path: str | None, size: str = "w500") -> str | None:
    return f"{IMG}/{size}{path}" if path else None


def _movie_certification(d: dict) -> str | None:
    by_country = {r.get("iso_3166_1"): r.get("release_dates", []) for r in (d.get("release_dates") or {}).get("results", [])}
    for country in (rating_country(), "DE", "US"):
        cert = next((x["certification"] for x in by_country.get(country, []) if x.get("certification")), None)
        if cert:
            return cert if country == rating_country() else f"{cert} ({country})"
    return None


def _show_certification(d: dict) -> str | None:
    by_country = {r.get("iso_3166_1"): r.get("rating") for r in (d.get("content_ratings") or {}).get("results", [])}
    for country in (rating_country(), "DE", "US"):
        if by_country.get(country):
            return by_country[country] if country == rating_country() else f"{by_country[country]} ({country})"
    return None


def image_path(item_id: int, kind: str) -> Path:
    return config.METADATA_DIR / str(item_id) / f"{kind}.jpg"


def store_image(item_id: int, kind: str, data: bytes) -> None:
    p = image_path(item_id, kind)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    # has_<kind> doubles as image version: a new value changes the image URL, so browsers drop their cached copy
    v = max(2, int(time.time()) % 1_000_000_000)
    old = (db.q1(f"SELECT has_{kind} v FROM items WHERE id = ?", (item_id,)) or {}).get("v") or 0
    if v <= old < v + 1000:  # a second picture within the same second: still a new version
        v = old + 1
    db.ex(f"UPDATE items SET has_{kind} = ? WHERE id = ?", (v, item_id))


def delete_images(item_id: int) -> None:
    shutil.rmtree(config.METADATA_DIR / str(item_id), ignore_errors=True)


def _client() -> httpx.Client:
    return httpx.Client(timeout=20, headers=tmdb_headers())


def _get(client: httpx.Client, path: str, lang: str | None = None, **params) -> dict | None:
    params = tmdb_params(**params, language=lang or tmdb_language())
    try:
        r = client.get(f"{TMDB}{path}", params=params)
        if r.status_code == 200:
            return r.json()
        log.warning("TMDB %s -> %s", path, r.status_code)
        if r.status_code != 404:  # wrong key, rate limit, TMDB down: no answer is not "not found"
            _local.tmdb_failed = "auth" if r.status_code in (401, 403) else "down"
    except httpx.HTTPError as e:
        log.warning("TMDB Fehler: %s", e)
        _local.tmdb_failed = "down"
    return None


def _download(client: httpx.Client, item_id: int, kind: str, tmdb_path: str | None, size: str) -> None:
    if not tmdb_path:
        return
    try:
        r = client.get(f"{IMG}/{size}{tmdb_path}")
        if r.status_code == 200:
            store_image(item_id, kind, r.content)
    except httpx.HTTPError as e:
        log.warning("Bild-Download fehlgeschlagen: %s", e)


def _download_url(client: httpx.Client | None, item_id: int, kind: str, url: str) -> None:
    """Image from a full URL (TheTVDB stills that Sonarr reports). Own request without the TMDB client's headers:
    the TMDB key must not go to another server."""
    try:
        r = httpx.get(url, timeout=20, follow_redirects=True)
        if r.status_code == 200 and r.headers.get("content-type", "").startswith("image/"):
            store_image(item_id, kind, r.content)
    except httpx.HTTPError as e:
        log.warning("Bild-Download fehlgeschlagen: %s", e)


def _apply(item_id: int, **fields) -> None:
    fields = {k: v for k, v in fields.items() if v is not None}
    if "title" in fields or "overview" in fields:
        # title/overview edited by hand (web UI "Bearbeiten"): metadata updates keep them (extra.title_manual / overview_manual)
        row = db.q1("SELECT extra FROM items WHERE id = ?", (item_id,))
        try:
            ex = json.loads((row or {}).get("extra") or "{}") or {}
        except ValueError:
            ex = {}
        if ex.get("title_manual"):
            fields.pop("title", None)
        if ex.get("overview_manual"):
            fields.pop("overview", None)
    if not fields:
        return
    if "title" in fields:
        # sorted by the title on screen ("Das A-Team" under D, not by the folder name "The A-Team" under T)
        from .scanner import sort_key  # noqa: PLC0415  (scanner imports metadata)
        fields["sort_title"] = sort_key(fields["title"])
    sets = ", ".join(f"{k} = ?" for k in fields)
    db.ex(f"UPDATE items SET {sets}, metadata_fetched = 1, updated_at = ? WHERE id = ?", (*fields.values(), db.now(), item_id))
    if "content_rating" in fields:
        from .ratings import refresh_item
        refresh_item(item_id)


ABBREV = {"dr": "doctor", "mr": "mister", "mrs": "missus", "st": "saint", "vs": "versus", "&": "and", "und": "and"}


def _norm(t: str) -> list[str]:
    import re
    import unicodedata
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    words = re.findall(r"[a-z0-9&]+", t)
    return [ABBREV.get(w, w) for w in words if w not in ("the", "a", "an", "der", "die", "das")]


AUTHOR_RE = re.compile(r"^[A-Z][\w.-]+(?: [A-Z][\w.-]+){0,2}['’]s\s+(.+)$")


def _similarity(query: str, cand: str) -> float:
    """1 = same name. A folder with the author in front ("<Author>'s It") also fits the bare title TMDB uses."""
    m = AUTHOR_RE.match((query or "").strip())
    return max(_similarity1(query, cand), 0.95 * _similarity1(m.group(1), cand) if m else 0.0)


def _similarity1(query: str, cand: str) -> float:
    from difflib import SequenceMatcher
    q, c = _norm(query), _norm(cand)
    if not q or not c:
        return 0.0
    if "".join(q) == "".join(c):
        return 1.0  # only spaces/punctuation differ: "Dragon Ball" = "Dragonball", "Spider-Man" = "Spiderman"
    if len(c) > len(q) and c[:len(q)] == q and len("".join(q)) >= 6:
        return 0.85  # TMDB adds a subtitle: "The Continental" -> "The Continental: From the World of John Wick"
    seq = SequenceMatcher(None, " ".join(q), " ".join(c)).ratio()
    overlap = len(set(q) & set(c)) / max(len(set(q)), len(set(c)))
    return 0.6 * seq + 0.4 * overlap


def _ranked(results: list[dict], query: str, year: int | None, kind: str) -> list[tuple[float, dict]]:
    """All candidates with their name score, best first: title similarity to the folder name, year, popularity."""
    out = []
    for i, r in enumerate(results[:20]):
        names = ([r.get("title"), r.get("original_title")] if kind == "movie" else [r.get("name"), r.get("original_name")]) + [r.get("_en")]
        sim = max(_similarity(query, n) for n in names if n) if any(names) else 0
        date = r.get("release_date" if kind == "movie" else "first_air_date") or ""
        score = sim
        if year:  # the year in the folder name ("The Continental (2023)") is a strong hint
            score += (0.15 if abs(int(date[:4]) - year) <= 1 else -0.15) if date[:4].isdigit() else -0.1
        score += min(0.08, (r.get("popularity") or 0) / 500)  # well-known titles win ties
        score -= i * 0.005  # TMDB's own order as last tie-breaker
        out.append((score, r))
    out.sort(key=lambda x: -x[0])
    return out


def _best(results: list[dict], query: str, year: int | None, kind: str) -> dict | None:
    """Pick the candidate whose title fits the folder name best (instead of blindly the first hit).
    Titles that barely match are rejected, so a wrong poster is less likely than none."""
    ranked = _ranked(results, query, year, kind)
    return ranked[0][1] if ranked and ranked[0][0] >= 0.5 else None


# ---- what is in the folder decides between candidates with similar names (works without Sonarr/Radarr):
# "Teenage Mutant Ninja Turtles" exists 1987 and 2012 - the file "S01E01 - Turtle Tracks" is only in the 1987 one;
# "Dragon Ball" with seasons 5 and 6 can't be "Dragon Ball DAIMA" with one season of 20 episodes;
# "The Thing" of 109 minutes is the 1982 film, not the one of 2011 (103 minutes).
AMBIGUOUS = 0.3  # candidates within this distance of the best name score get checked against the folder content
GENERIC_EP_RE = re.compile(r"^(episode|folge|ep|teil|part)\s*\d+$", re.IGNORECASE)


UMLAUTS = str.maketrans({"ä": "ae", "ö": "oe", "ü": "ue", "ß": "ss"})
PART_WORDS = {"part", "teil", "pt"}
NUM_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "eins": "1", "zwei": "2", "drei": "3", "vier": "4"}


def _ep_key(t: str) -> str:
    """Episode title for comparing: file names write "Ausser Kontrolle", "Part One", TMDB "Außer Kontrolle", "(1)"."""
    words = _norm((t or "").lower().translate(UMLAUTS))
    return " ".join(NUM_WORDS.get(w, w) for w in words if w not in PART_WORDS)


def _show_evidence(show: dict) -> dict:
    """Seasons (highest episode number each) and a sample of episode titles from the file names of a show."""
    from .scanner import parse_episode  # noqa: PLC0415
    rows = db.q("""SELECT e.path, s.season_number sn FROM items e JOIN items s ON e.parent_id = s.id
                   WHERE s.parent_id = ? AND e.type = 'episode' AND e.missing = 0 AND e.path IS NOT NULL
                   ORDER BY s.season_number, e.episode_number""", (show["id"],))
    seasons: dict[int, int] = {}
    titles = []
    for r in rows:
        _, ep, t = parse_episode(os.path.basename(r["path"]))
        seasons[r["sn"]] = max(seasons.get(r["sn"], 0), ep or 0)
        key = _ep_key(t or "")
        if key and len(key) >= 4 and not GENERIC_EP_RE.match(key):
            titles.append(key)
    if len(titles) > 12:
        step = len(titles) / 12
        titles = [titles[int(i * step)] for i in range(12)]
    return {"seasons": seasons, "titles": titles}


def _title_found(local: str, names: set[str]) -> bool:
    """Episode title from a file name ("turtle tracks dvd": quality words may remain) against TMDB's names."""
    from difflib import SequenceMatcher
    for n in names:
        if len(n) >= 4 and (n == local or f" {n} " in f" {local} " or SequenceMatcher(None, n, local).ratio() >= 0.85):
            return True
    return False


def _tv_fit(client: httpx.Client, cid: int, ev: dict) -> float:
    d = _get(client, f"/tv/{cid}")
    if not d:
        return -1.0
    counts = {x.get("season_number"): x.get("episode_count") or 0 for x in d.get("seasons") or []}
    regular = sorted(n for n in counts if n and n > 0)
    single_long = len(regular) == 1 and counts[regular[0]] >= 40  # anime: TMDB one season, TVDB arcs (S1-S5)
    local = [n for n in ev["seasons"] if n and n > 0]
    fit = 0.0
    if local and not single_long:
        missing = [n for n in local if n not in counts]
        fit -= 0.3 * len(missing) / len(local)
        short = [n for n in local if n in counts and ev["seasons"][n] > counts[n] + 2]
        fit -= 0.1 * len(short) / len(local)
    if ev["titles"]:
        names: set[str] = set()
        wanted = {n for n in local if n in counts} or ({regular[0]} if regular else set())
        if single_long:
            wanted = {regular[0]}
        for n in sorted(wanted)[:3]:
            for lang in (None, "en-US"):  # file names are German or English (Sonarr: TVDB's English titles)
                sd = _get(client, f"/tv/{cid}/season/{n}", lang=lang) or {}
                names.update(k for k in (_ep_key(e.get("name") or "") for e in sd.get("episodes") or []) if k and not GENERIC_EP_RE.match(k))
        if names:
            hits = sum(1 for t in ev["titles"] if _title_found(t, names))
            fit += 0.6 * hits / len(ev["titles"])
    return fit


def _movie_fit(client: httpx.Client, cid: int, item: dict) -> float:
    d = _get(client, f"/movie/{cid}")
    if not d:
        return -1.0
    rt, dur = d.get("runtime"), (item.get("duration") or 0) / 60
    if not rt or dur < 5:
        return 0.0
    diff = abs(rt - dur)
    return 0.15 if diff <= max(6, rt * 0.06) else (-0.15 if diff > 20 else 0.0)  # PAL speed-up: ~4 % shorter


def _verify(client: httpx.Client, kind: str, ranked: list[tuple[float, dict]], item: dict | None) -> dict | None:
    """Best candidate after checking the close ones against what is in the folder."""
    if not ranked or ranked[0][0] < 0.5:
        return None
    close = [(sc, r) for sc, r in ranked if sc >= 0.5 and sc >= ranked[0][0] - AMBIGUOUS][:5]
    if not item or len(close) < 2:
        return ranked[0][1]
    ev = _show_evidence(item) if kind == "tv" else None
    if kind == "tv" and not ev["seasons"]:
        return ranked[0][1]
    scored = []
    for sc, r in close:
        fit = _tv_fit(client, r["id"], ev) if kind == "tv" else _movie_fit(client, r["id"], item)
        scored.append((sc + fit, r))
    scored.sort(key=lambda x: -x[0])
    if scored[0][1]["id"] != ranked[0][1]["id"]:
        log.info("TMDB: „%s“ nach Ordnerinhalt %s (%s) statt %s (%s)", item.get("title"), scored[0][1].get("name") or scored[0][1].get("title"),
                 scored[0][1]["id"], ranked[0][1].get("name") or ranked[0][1].get("title"), ranked[0][1]["id"])
    return scored[0][1]


def _search(client: httpx.Client, kind: str, title: str, year: int | None, item: dict | None = None) -> int | None:
    """item: the show/film in the library - its files decide between candidates with similar names."""
    path, yk = ("/search/movie", "year") if kind == "movie" else ("/search/tv", "first_air_date_year")
    queries = [title]
    expanded = " ".join(_norm(title))
    if expanded and expanded != title.lower():
        queries.append(expanded)  # "Dr Who" -> "doctor who"
    results: dict[int, dict] = {}
    for q in queries:
        for extra in ({yk: year} if year else {}, {}):
            if getattr(_local, "tmdb_failed", None) == "auth":  # key refused: the other spellings would be refused too
                return None
            res = _get(client, path, query=q, **extra)
            for r in (res or {}).get("results", []):
                results.setdefault(r["id"], r)
    if not tmdb_language().lower().startswith("en") and getattr(_local, "tmdb_failed", None) != "auth":
        # folders mostly carry the English title ("Once Upon a Time. Space", "Pippi Longstocking"), TMDB answers in
        # German ("Es war einmal… der Weltraum") and the original - compare with the English title as well, always:
        # a wrong German near-match ("Once Upon a Time in Space") must not hide the right one
        for q in queries:
            for extra in ({yk: year} if year else {}, {}):
                for r in (_get(client, path, lang="en-US", query=q, **extra) or {}).get("results", []):
                    results.setdefault(r["id"], r)["_en"] = r.get("title" if kind == "movie" else "name")
    hit = _verify(client, kind, _ranked(list(results.values()), title, year, kind), item)
    if not hit:
        log.info("TMDB: kein passender Treffer für „%s“ (%s), bitte manuell zuordnen", title, year or "ohne Jahr")
    return hit["id"] if hit else None


def _readable_title(client: httpx.Client, d: dict, kind: str) -> str | None:
    """TMDB falls back to the original title when there is no translation - "아기상어 올리와 윌리엄" for Baby Shark's
    Big Show!. Then the English title reads better (German and English originals stay as they are)."""
    key, okey = ("title", "original_title") if kind == "movie" else ("name", "original_name")
    name = d.get(key)
    if not name or name != d.get(okey) or (d.get("original_language") or "") in ("de", "en") or tmdb_language().lower().startswith("en"):
        return name
    en = _get(client, f"/{kind}/{d['id']}", lang="en-US")
    return (en or {}).get(key) or name


_hint_dead: set[int] = set()  # TMDB-IDs from names/Sonarr/Radarr that TMDB does not know (deleted entries) - ask once per run


def _name_ids(item: dict) -> dict[str, str]:
    """IDs in the folder name (show folder / film folder) and, for films, in the file name."""
    from . import arr, scanner  # noqa: PLC0415
    ids = scanner.name_ids(arr.folder_of(item) or "")
    if item.get("type") == "movie" and item.get("path"):
        ids = {**scanner.name_ids(os.path.basename(item["path"])), **ids}
    return ids


def _hint_id(client: httpx.Client, item: dict, kind: str) -> tuple[int | None, str]:
    """The TMDB-ID that is known for sure, before any title search: an ID in the folder name ({tmdb-…}, {tvdb-…},
    {imdb-…} as Plex/Jellyfin use them), else Sonarr's/Radarr's. Manually identified titles: none (the stored one wins)."""
    from . import arr  # noqa: PLC0415
    if item.get("tmdb_manual"):
        return None, ""
    ids = _name_ids(item)
    if ids.get("tmdb", "").isdigit():
        return int(ids["tmdb"]), "Ordnername"
    for src, key in (("tvdb", "tvdb_id"), ("imdb", "imdb_id")):
        if ids.get(src):
            found = _get(client, f"/find/{ids[src]}", external_source=key) or {}
            hits = found.get("tv_results" if kind == "tv" else "movie_results") or []
            if hits:
                return int(hits[0]["id"]), f"Ordnername ({src})"
            log.info("%s: TMDB kennt %s %s aus dem Ordnernamen nicht", item["title"], src.upper(), ids[src])
    aid = arr.tmdb_for(item)
    return (aid, "Sonarr" if kind == "tv" else "Radarr") if aid else (None, "")


def _hint_details(client: httpx.Client, item: dict, kind: str, append: str) -> dict | None:
    """TMDB details for the ID from _hint_id (None = no such ID / TMDB does not know it).
    If it differs from the stored one, the artwork of the wrong title is dropped so the right one is fetched."""
    hid, src = _hint_id(client, item, kind)
    if not hid or hid in _hint_dead:
        return None
    d = _get(client, f"/{kind}/{hid}", append_to_response=append)
    if not d:
        _hint_dead.add(hid)
        log.info("%s: TMDB kennt die ID %s (%s) nicht, suche nach Titel", item["title"], hid, src)
        return None
    if item.get("tmdb_id") and item["tmdb_id"] != hid:
        log.info("%s: TMDB-ID %s laut %s statt %s", item["title"], hid, src, item["tmdb_id"])
        db.ex("UPDATE items SET has_poster = 0, has_backdrop = 0 WHERE id = ?", (item["id"],))
        delete_images(item["id"])
        item["has_poster"] = item["has_backdrop"] = 0
        if kind == "tv":
            _reset_children_artwork(item["id"])
    return d


def _fetch_whisparr(item: dict, w: dict) -> bool:
    """A film in a folder Whisparr manages: TMDB does not know these titles - title, text and pictures come from
    Whisparr. Always age 18, so profiles with an age limit never see them."""
    imgs = {i.get("coverType"): i.get("remoteUrl") or i.get("url") for i in w.get("images") or []}
    genres = w.get("genres") or []
    _apply(item["id"], title=w.get("title") or item["title"], overview=w.get("overview") or None, year=w.get("year") or item.get("year"),
           content_rating="18 (DE)", genres=", ".join(genres) or None,
           extra=json.dumps({"cast": [], "crew": [], "studio": w.get("studio") or None, "runtime": w.get("runtime") or None, "source": "whisparr"}))
    for kind, cover in (("poster", "poster"), ("backdrop", "fanart")):
        url = imgs.get(cover)
        if url and url.startswith("http") and not item.get("has_" + kind):
            _download_url(None, item["id"], kind, url)
    return True


def fetch_movie(client: httpx.Client, item: dict) -> bool:
    from . import arr  # noqa: PLC0415
    _local.tmdb_failed = None  # set by _get when TMDB gives no answer (not "not found")
    w = None if item.get("tmdb_manual") else arr.whisparr_movie(item)
    if w:
        return _fetch_whisparr(item, w)
    append = "external_ids,release_dates,credits,videos"
    d = _hint_details(client, item, "movie", append)
    if d is None:
        tmdb_id = item.get("tmdb_id")
        if not tmdb_id:
            tmdb_id = _search(client, "movie", item["title"], item.get("year"), item)
            if not tmdb_id:
                return False
        d = _get(client, f"/movie/{tmdb_id}", append_to_response=append)
    if not d:
        return False
    _apply(item["id"], title=_readable_title(client, d, "movie") or item["title"], overview=d.get("overview"), content_rating=_movie_certification(d), extra=_extra(d, "movie"),
           year=int(d["release_date"][:4]) if d.get("release_date") else item.get("year"),
           tmdb_id=d["id"], imdb_id=d.get("imdb_id"), rating=d.get("vote_average"),
           genres=", ".join(g["name"] for g in d.get("genres", [])) or None)
    if not item.get("has_poster"):
        _download(client, item["id"], "poster", d.get("poster_path"), "w500")
    if not item.get("has_backdrop"):
        _download(client, item["id"], "backdrop", d.get("backdrop_path"), "w1280")
    return True


def fetch_show(client: httpx.Client, show: dict) -> bool:
    _local.tmdb_failed = None  # set by _get when TMDB gives no answer (not "not found")
    append = "external_ids,content_ratings,aggregate_credits,videos"
    d = _hint_details(client, show, "tv", append)
    if d is None:
        tmdb_id = show.get("tmdb_id")
        if not tmdb_id:
            tmdb_id = _search(client, "tv", show["title"], show.get("year"), show)
            if not tmdb_id:
                return False
        d = _get(client, f"/tv/{tmdb_id}", append_to_response=append)
    if not d:
        return False
    tmdb_id = d["id"]
    _apply(show["id"], title=_readable_title(client, d, "tv") or show["title"], overview=d.get("overview"), content_rating=_show_certification(d), extra=_extra(d, "tv"),
           year=int(d["first_air_date"][:4]) if d.get("first_air_date") else show.get("year"),
           tmdb_id=d["id"], imdb_id=(d.get("external_ids") or {}).get("imdb_id"), rating=d.get("vote_average"),
           genres=", ".join(g["name"] for g in d.get("genres", [])) or None)
    if not show.get("has_poster"):
        _download(client, show["id"], "poster", d.get("poster_path"), "w500")
    if not show.get("has_backdrop"):
        _download(client, show["id"], "backdrop", d.get("backdrop_path"), "w1280")
    lib_seasons = db.q("SELECT * FROM items WHERE parent_id = ? AND type = 'season' ORDER BY season_number", (show["id"],))
    # TVDB/Sonarr split long anime into arc seasons (Dragon Ball Super: S1-S5), TMDB keeps ONE season with 131 episodes.
    # Then seasons 2+ do not exist at TMDB: map the library's episodes by their running number instead (S02E01 -> 16 ...).
    tm_seasons = {x.get("season_number"): x for x in d.get("seasons") or []}
    absolute = (len([n for n in tm_seasons if n and n > 0]) == 1 and (tm_seasons.get(1) or {}).get("episode_count", 0) >= 40
                and any(x["season_number"] > 1 and x["season_number"] not in tm_seasons for x in lib_seasons))
    offsets: dict[int, int] = {}
    sd1 = None
    if absolute:
        acc = 0
        for x in lib_seasons:
            if x["season_number"] < 1:
                continue
            offsets[x["season_number"]] = acc
            mx = db.q1("SELECT MAX(episode_number) m FROM items WHERE parent_id = ? AND type = 'episode'", (x["id"],))
            acc += mx["m"] or 0
        sd1 = _get(client, f"/tv/{tmdb_id}/season/1")
        log.info("%s: TMDB kennt nur eine lange Staffel, Mediathek hat %d - Folgen werden fortlaufend zugeordnet", show["title"], len(offsets))
    plan = _episode_plan(client, show, d, lib_seasons, absolute, offsets, sd1)
    for season, sd, running in plan["seasons"]:
        num = season["season_number"]
        # Staffelnamen einheitlich wie Plex ("Staffel 3"), nicht TMDBs Eigennamen ("Teil 4")
        _apply(season["id"], title=f"Staffel {num}" if num else "Specials", overview=None if running else sd.get("overview"))
        if not season.get("has_poster"):  # mapped seasons have no own poster at TMDB: use the one long season's or the show's
            _download(client, season["id"], "poster", sd.get("poster_path") or (d.get("poster_path") if running else None), "w500")
    # episodes no source knows (neither TMDB nor TheTVDB): the title of the file name - but never "TBA" or "… (#12)"
    planned = {ep["id"] for ep, _e, _n in plan["episodes"]}
    for r in db.q("""SELECT e.id, e.title, e.path, e.episode_number FROM items e JOIN items s ON e.parent_id = s.id
                     WHERE s.parent_id = ? AND e.type = 'episode'""", (show["id"],)):
        if r["id"] not in planned and r["title"] and (not tvdbweb.usable(r["title"]) or tvdbweb.clean_title(r["title"]) != r["title"]):
            _apply(r["id"], title=_no_title_left(None, r["path"], number=r["episode_number"]))
    if plan["sonarr"]:
        log.info("%s: %d Folgen kennt TMDB nicht, Daten von TheTVDB über Sonarr", show["title"], plan["sonarr"])
    if plan["tvdb_text"]:
        log.info("%s: %d Folgen ohne deutschen Text bei TMDB - Text von TheTVDB eingesetzt", show["title"], plan["tvdb_text"])
    if plan["en_text"]:
        log.info("%s: %d Folgen ohne deutschen Text bei TMDB - englischer Text eingesetzt", show["title"], plan["en_text"])
    if plan["by_title"]:
        log.info("%s: %d Folgen über den Titel im Dateinamen zugeordnet (Nummerierung TVDB/TMDB verschieden)", show["title"], plan["by_title"])
    if plan["by_runtime"]:
        log.info("%s: %d Halbstunden-Dateien als zwei TMDB-Folgen zugeordnet (Laufzeit doppelt so lang)", show["title"], plan["by_runtime"])
    for ep, e, name in plan["episodes"]:
        _apply(ep["id"], title=name, overview=e.get("overview"), rating=e.get("vote_average"),
               year=int(e["air_date"][:4]) if e.get("air_date") else None)
        if str(e.get("id", "")).startswith("sonarr:") and ep.get("_remap"):
            # _apply skips empty fields: the text/rating of the wrongly mapped TMDB episode must go
            db.ex("UPDATE items SET rating = NULL" + ("" if e.get("overview") else ", overview = NULL") + " WHERE id = ?", (ep["id"],))
        try:
            ex = json.loads(ep.get("extra") or "{}") or {}
        except ValueError:
            ex = {}
        # the still belongs to the TMDB episode: fetch it again when the file now maps to another one
        # (first run of the title mapping: only for files it moved, not for every episode of the show)
        moved = ex.get("tmdb_ep") != e.get("id") and (ex.get("tmdb_ep") is not None or ep.get("_remap"))
        part = bool(e.get("_part"))
        if part != bool(ex.get("part_img")):  # became (or stopped being) one part of a shared TMDB episode: own picture
            moved = True
            ex["part_img"] = part
            db.ex("UPDATE items SET extra = ? WHERE id = ?", (json.dumps(ex), ep["id"]))
        # a still marked as wrong (TMDB sometimes has pictures of other shows) is never fetched again: frame grab instead
        # (set by the admin in the web UI: "Episodenbild ist falsch"; still_blocked = no outside picture at all)
        src = e.get("still_url") or e.get("still_path")
        blocked = bool(ex.get("still_blocked")) or bool(src and src in (ex.get("blocked_stills") or []))
        if not ep.get("has_backdrop") or moved:
            if moved:
                delete_images(ep["id"])
                db.ex("UPDATE items SET has_backdrop = 0 WHERE id = ?", (ep["id"],))
            if blocked:
                pass
            elif e.get("still_url"):
                _download_url(client, ep["id"], "backdrop", e["still_url"])
            else:
                _download(client, ep["id"], "backdrop", e.get("still_path"), "w780")
            # remember where the picture came from, so "Bild ist falsch" can block exactly this one
            if not blocked and src and ex.get("still_src") != src:
                ex["still_src"] = src
                db.ex("UPDATE items SET extra = ? WHERE id = ?", (json.dumps(ex), ep["id"]))
        if ex.get("tmdb_ep") != e.get("id"):
            ex["tmdb_ep"] = e.get("id")
            db.ex("UPDATE items SET extra = ? WHERE id = ?", (json.dumps(ex), ep["id"]))
    db.ex("""UPDATE items SET metadata_fetched = 1 WHERE parent_id IN (SELECT id FROM items WHERE parent_id = ? AND type = 'season')""", (show["id"],))
    return True


DOUBLE_SPLIT_RE = re.compile(r"\s*/\s*")
SEGMENT_RE = re.compile(r"\s*[/|]\s*")  # "Pups Make a Splash / Pups Fall Festival": two stories in one TMDB episode
FILE_QUALITY_RE = re.compile(r"(\s+(dvd|sdtv|hdtv|webdl|webrip|web|bluray|remux|rawhd|proper|repack|\d{3,4}p))+$")


def _file_title(path: str | None) -> str:
    """Normalized episode title from a file name ("Paw Patrol - S01E01 - Pups Make a Splash WEBDL-720p.mkv"), "" if none."""
    from .scanner import parse_episode  # noqa: PLC0415
    if not path:
        return ""
    _, _, t = parse_episode(os.path.basename(path))
    k = FILE_QUALITY_RE.sub("", _ep_key(t or ""))
    return k if len(k) >= 4 and not GENERIC_EP_RE.match(k) else ""


PLUS_SPLIT_RE = re.compile(r"\s+\+\s+")  # Sonarr names double-episode files "S01E03-E04 - Fish Friends Forever + Jelly Pox"


def _file_title_parts(path: str | None) -> list[str]:
    """The stories of a double-episode file ("A + B" in the file name), normalized; [] if the name has no "+"."""
    from .scanner import parse_episode  # noqa: PLC0415
    if not path:
        return []
    _, _, t = parse_episode(os.path.basename(path))
    raw = PLUS_SPLIT_RE.split(t or "")
    if len(raw) < 2:
        return []
    keys = [FILE_QUALITY_RE.sub("", _ep_key(x)) for x in raw]
    return keys if all(len(k) >= 4 and not GENERIC_EP_RE.match(k) for k in keys) else []


VIDEO_EXT_RE = re.compile(r"\.(mkv|mp4|m4v|avi|ts|m2ts|wmv|mov|webm|mpg|mpeg)$", re.IGNORECASE)
# release tags NOISE_RE does not cut off ("s01e02.REAL.GERMAN", "s01e02.WS.dubbed"): no episode title
RELEASE_TAG_WORDS = {"real", "ws", "fs", "uncut", "dual", "dubbed", "subbed", "sub", "read", "nfo", "readnfo", "dc", "line", "md", "ld",
                     "ac3d", "custom", "retail", "rerip", "dirfix", "nfofix", "samplefix", "festival", "limited", "remastered"}


def _release_title(original: str | None) -> str:
    """Episode title in the name the file had when it was downloaded (Sonarr's sceneName / originalFilePath),
    normalized; "" if that name holds only "SxxEyy" and release tags ("t.o.t.s.s01e02.german.dl.1080p.web.h264-GRP")."""
    if not original:
        return ""
    name = os.path.basename(original.replace("\\", "/"))
    if not VIDEO_EXT_RE.search(name):
        name += ".mkv"  # a sceneName has no extension: "Show.S01E02.The.End" must keep its last word
    k = " ".join(w for w in _file_title(name).split() if w not in RELEASE_TAG_WORDS)
    return k if len(k) >= 4 and not GENERIC_EP_RE.match(k) else ""


def _sonarr_claimed(original: str | None) -> bool:
    """True when the title in the current file name came from Sonarr's renaming, not from the release: Sonarr knows
    the original name and it holds no title. Then the title is only Sonarr's guess (taken from the TheTVDB episode it
    picked by number - T.O.T.S.: "S01E02 - Whale, Hello There" for a file that holds TMDB E03 + E04).
    Without Sonarr or without an original name: False (the title counts, as before)."""
    return bool(original) and not _release_title(original)


def _release_counts_stories(rows: list[dict], original) -> bool:
    """True when at least half of a season's files are double episodes already in their release names
    ("Show.S01E01E02.GERMAN…"): the release then counts every story like TheTVDB, and the
    titles Sonarr wrote into the file names by number are right - while TMDB may have the stories in another order
    (its E01/E02 are TheTVDB's E05/E06). T.O.T.S. is the opposite: one number per half hour, Sonarr's titles wrong."""
    from .scanner import parse_episode, parse_episode_end  # noqa: PLC0415
    n = 0
    for r in rows:
        end, orig = _episode_end(r), os.path.basename((original(r) or "").replace("\\", "/")) if _episode_end(r) else ""
        if not VIDEO_EXT_RE.search(orig):
            orig += ".mkv"
        if end and parse_episode_end(orig) == end and parse_episode(orig)[1] == r["episode_number"]:
            n += 1
    return bool(n) and n * 2 >= len(rows)


def _join_texts(texts: list[str | None]) -> str | None:
    """Overview of a file that holds several stories: every text once, "A / B" like the titles."""
    out: list[str] = []
    for t in texts:
        t = (t or "").strip()
        if t and t not in out:
            out.append(t)
    return " / ".join(out) or None


def _join_names(items: list[tuple[str | None, dict | None]]) -> str:
    """Display name of a file that holds several TMDB episodes: (name, TMDB episode) each, joined as "A / B".
    TMDB sometimes has both stories already in the first episode's name ("Ein anhängliches Kätzchen / Ein Wal hebt ab"
    for E01, only "Folge 2" in German for E02): then the next names are not appended once more - a further episode is
    covered by a part of the first name when that part is its name, or when it has no German name of its own (the part
    is then its German title)."""
    items = [(n, e) for n, e in items if n]
    if not items:
        return ""
    first = items[0][0]
    segs = [p for p in DOUBLE_SPLIT_RE.split(first) if p]
    if len(items) > 1 and len(segs) >= len(items):
        def covered(seg: str, name: str, e: dict | None) -> bool:
            de = (e or {}).get("name") or ""
            return _ep_key(seg) in (_ep_key(name), _ep_key(de)) or _generic_name(de)
        if all(covered(segs[j], n, e) for j, (n, e) in enumerate(items[1:], 1)):
            return first
    out: list[str] = []
    for n, _e in items:
        if _ep_key(n) not in {_ep_key(x) for x in out}:
            out.append(n)
    return " / ".join(out)


DOUBLE_RUNTIME = 1.7  # a file this many times as long as the season's TMDB episodes holds two of them


def _runtime_pairs(rows: list[dict], tmdb_eps: dict[int, dict]) -> tuple[dict[int, tuple[int, int]] | None, str]:
    """German children's shows count half hours, TMDB/TheTVDB every 11-minute story (T.O.T.S., Puppy Dog Pals):
    a file twice as long as TMDB's episodes holds two of them. Only for a season built that way throughout - every
    file a single episode (no "E01-E02"), every one at least DOUBLE_RUNTIME times TMDB's runtime, files numbered
    1..n and TMDB with exactly 2n episodes: then file n = TMDB 2n-1 + 2n -> ({n: (2n-1, 2n)}, "").
    Otherwise (None, reason); reason is "" when no file is that long at all (nothing worth a log line)."""
    runtimes = sorted(e["runtime"] for e in tmdb_eps.values() if e.get("runtime"))
    if not rows or not runtimes:
        return None, ""
    median = runtimes[len(runtimes) // 2]
    long = [r for r in rows if r.get("duration") and r["duration"] / 60 >= DOUBLE_RUNTIME * median]
    if not long:
        return None, ""
    nums = sorted(r["episode_number"] for r in rows)
    if any(_episode_end(r) for r in rows):
        return None, "Staffel hat schon Doppelfolgen-Dateien"
    if len(long) < len(rows):
        return None, f"nur {len(long)} von {len(rows)} Dateien doppelt so lang wie bei TMDB ({median} Min.)"
    if nums != list(range(1, len(rows) + 1)):
        return None, "Dateien nicht lückenlos ab 1 nummeriert"
    tmdb_nums = sorted(n for n in tmdb_eps if n)
    if tmdb_nums != list(range(1, 2 * len(rows) + 1)):
        return None, f"{len(rows)} Dateien, TMDB hat {len(tmdb_nums)} Folgen statt {2 * len(rows)}"
    return {n: (2 * n - 1, 2 * n) for n in nums}, ""


def _generic_name(name: str | None) -> bool:
    k = _ep_key(name or "")
    return not k or bool(GENERIC_EP_RE.match(k)) or not tvdbweb.usable(name)  # also "TBA" and the like


def _file_display_title(path: str | None) -> str:
    """The episode title as the file name writes it ("… - S22E05 - Im Garten WEBDL-1080p.mkv" -> "Im Garten"),
    without TheTVDB's "(#12)"; "" if the name has none or only a placeholder ("TBA", "Episode 5")."""
    from .scanner import parse_episode  # noqa: PLC0415
    if not path:
        return ""
    _, _, t = parse_episode(os.path.basename(path))
    t = tvdbweb.clean_title(t)
    return t if t != "Unbekannt" and tvdbweb.usable(t) else ""


def _no_title_left(local: dict | None, path: str | None, *more: str | None, number: int | None = None) -> str:
    """First real title of: TheTVDB's in the library's language, the file name's, the others given (Sonarr's English);
    else "Folge <n>". Every one without "(#12)"; "TBA", "Episode 12" … do not count."""
    for t in ((local or {}).get("title"), _file_display_title(path), *more):
        t = tvdbweb.clean_title(t)
        if tvdbweb.usable(t):
            return t
    return f"Folge {number}" if number is not None else ""


def _title_match(local: str, name: str) -> bool:
    from difflib import SequenceMatcher
    n = _ep_key(name)
    if len(n) < 4 or GENERIC_EP_RE.match(n):
        return False
    return n == local or f" {n} " in f" {local} " or SequenceMatcher(None, n, local).ratio() >= 0.88


class _TitleIndex:
    """All episodes of a show at TMDB (German + English names, stories of split episodes separately), to find the
    episode a file means by its title when TVDB's numbering (Sonarr's file names) differs from TMDB's."""

    def __init__(self, client: httpx.Client, tmdb_id: int, d: dict, season_cache: dict):
        self.en_by_id: dict[int, str] = {}
        self.en_overview: dict[int, str] = {}  # English text where TMDB has none in German
        self.entries: list[tuple[str, dict, int, int, list[str]]] = []  # key, TMDB episode (de), segment, n segments, de segments
        for x in d.get("seasons") or []:
            n = x.get("season_number")
            de = season_cache.get(n) or _get(client, f"/tv/{tmdb_id}/season/{n}") or {}
            season_cache[n] = de
            en = _get(client, f"/tv/{tmdb_id}/season/{n}", lang="en-US") or {}
            en_names = {e["id"]: e.get("name") or "" for e in en.get("episodes") or []}
            self.en_overview.update({e["id"]: e["overview"] for e in en.get("episodes") or [] if e.get("overview")})
            for e in de.get("episodes") or []:
                self.en_by_id[e["id"]] = en_names.get(e["id"], "")
                segs_de = [p for p in SEGMENT_RE.split(e.get("name") or "") if p]
                segs_en = [p for p in SEGMENT_RE.split(en_names.get(e["id"], "")) if p]
                for segs in (segs_en, segs_de):
                    for i, seg in enumerate(segs):
                        k = _ep_key(seg)
                        if len(k) >= 4 and not GENERIC_EP_RE.match(k):
                            self.entries.append((k, e, i, len(segs), segs_de))
        self.exact: dict[str, list] = {}
        for ent in self.entries:
            self.exact.setdefault(ent[0], []).append(ent)

    def matches(self, local: str, e: dict) -> bool:
        """Does the TMDB episode e (number mapping) carry the file's title (German or English, or one of its stories)?"""
        names = [e.get("name") or "", self.en_by_id.get(e.get("id"), "")]
        return any(_title_match(local, seg) for nm in names for seg in [nm, *SEGMENT_RE.split(nm)] if seg)

    def find(self, local: str, season: int, number: int) -> tuple[dict, str] | None:
        from difflib import SequenceMatcher
        hits = self.exact.get(local)
        if not hits:
            hits = [ent for ent in self.entries if f" {ent[0]} " in f" {local} " and len(ent[0]) >= 8]
        if not hits:
            best = max(((SequenceMatcher(None, ent[0], local).ratio(), ent) for ent in self.entries), default=(0, None), key=lambda x: x[0])
            hits = [best[1]] if best[0] >= 0.9 else []
        if not hits:
            return None
        ids = {h[1]["id"] for h in hits}
        if len(ids) > 1:  # the same title more than once ("Pilot"): same season, then the nearest number
            hits.sort(key=lambda h: (h[1].get("season_number") != season, abs((h[1].get("episode_number") or 0) - number)))
        k, e, i, n, segs_de = hits[0]
        name = (segs_de[i] if len(segs_de) == n else e.get("name")) if n > 1 else e.get("name")
        return e, name or e.get("name") or ""


def _same_day(a: str | None, b: str | None) -> bool:
    """Air dates of TMDB and TheTVDB within a day (time zones: Japan/US premieres are a day apart now and then)."""
    from datetime import date
    try:
        return bool(a and b) and abs((date.fromisoformat(a[:10]) - date.fromisoformat(b[:10])).days) <= 1
    except ValueError:
        return False


def _episode_plan(client: httpx.Client, show: dict, d: dict, lib_seasons: list, absolute: bool, offsets: dict, sd1: dict | None) -> dict:
    """Which TMDB episode belongs to which file: by number (TMDB = TVDB for most shows; double episodes split, long
    anime seasons counted through), and where the file name has a title that the numbered episode does not carry,
    by that title (Paw Patrol: TVDB counts every 11-minute story, TMDB two per episode; classic Doctor Who; DVD orders)."""
    tmdb_id = d["id"]
    cache: dict = {}
    if sd1 is not None:
        cache[1] = sd1
    out = {"seasons": [], "episodes": [], "by_title": 0, "checked": 0, "ok": 0, "num_ok": 0, "sonarr": 0, "by_date": 0, "en_text": 0, "tvdb_text": 0,
           "claimed": 0, "by_runtime": 0}
    index: _TitleIndex | None = None

    def get_index() -> _TitleIndex:
        nonlocal index
        if index is None:
            index = _TitleIndex(client, tmdb_id, d, cache)
        return index

    def readable(e: dict | None, name: str | None = None) -> str | None:
        """Episode name for display: the German one, but where TMDB has only "Folge 3" in German the English one."""
        if not e:
            return None
        name = name or e.get("name")
        if not _generic_name(name):
            return name
        en = get_index().en_by_id.get(e.get("id")) or ""
        return en if not _generic_name(en) else name
    from . import arr  # noqa: PLC0415
    try:
        tvdb = arr.sonarr_episodes(show)  # TheTVDB's titles via Sonarr: second key, and the last resort
    except Exception:  # noqa: BLE001
        log.exception("Sonarr-Folgen für %s nicht abrufbar", show.get("title"))
        tvdb = {}
    tvdb_id: int | None = None
    stories: dict[int, list] = {}  # item id -> the episode of every story in a double file, where found by title

    def tvdb_local(season: int, number: int, translate: bool = True) -> dict | None:
        """The episode from TheTVDB's web site in the library's language (no key needed), or None."""
        nonlocal tvdb_id
        if tvdb_id is None:
            try:
                rec = arr._maps()["series"].get(arr._norm(arr.folder_of(show) or "")) or {}
                tvdb_id = int(rec.get("tvdbId") or 0)
            except Exception:  # noqa: BLE001
                tvdb_id = 0
        try:
            return tvdbweb.episode(tvdb_id, season, number, language(), translate=translate) if tvdb_id else None
        except Exception:  # noqa: BLE001
            log.exception("TheTVDB-Webseite: %s S%02dE%02d", show.get("title"), season or 0, number or 0)
            return None
    originals: dict[str, str] | None = None

    def original_of(row: dict) -> str | None:
        """Name of the file before Sonarr renamed it (fetched from Sonarr once per show, only when a file has a title)."""
        nonlocal originals
        if originals is None:
            try:
                originals = arr.sonarr_original_names(show) if tvdb else {}
            except Exception:  # noqa: BLE001
                log.exception("Sonarr-Dateien für %s nicht abrufbar", show.get("title"))
                originals = {}
        return originals.get(os.path.basename(row.get("path") or "").lower())

    def story_title(num: int, k: int) -> str | None:
        """Title of one number at TheTVDB: in the library's language, else Sonarr's English one; None if it has neither."""
        return _no_title_left(tvdb_local(num, k), None, (tvdb.get((num, k)) or {}).get("title")) or None

    def from_sonarr(ep: dict, e: dict | None, num: int, sv: dict) -> tuple[dict, str]:
        """TMDB has no such episode (other cut, other order, missing): TheTVDB's data via Sonarr - it belongs to this
        file. Sonarr has the texts only in English: TheTVDB's site has them in the library's language."""
        if not e or e.get("id") != sv["id"]:
            ep["_remap"] = True
        local = tvdb_local(num, ep["episode_number"])
        more = range(ep["episode_number"] + 1, (_episode_end(ep) or 0) + 1)
        # of a double file the name holds both titles ("A + B"): not the title of its first story
        title = _no_title_left(local, None if more else ep.get("path"), sv.get("title"), number=ep["episode_number"])
        if more:
            title = _join_names([(title, None), *((story_title(num, k), None) for k in more)])
        out["sonarr"] += 1
        out["ok"] += 1
        return {"id": sv["id"], "name": title, "overview": (local or {}).get("overview") or sv.get("overview"),
                "air_date": sv.get("air_date"), "still_url": sv.get("still_url") or (local or {}).get("still_url"),
                "vote_average": None}, title
    for season in lib_seasons:
        num = season["season_number"]
        running = absolute and num >= 1
        if running:
            sd = sd1
        else:
            sd = cache.get(num) or _get(client, f"/tv/{tmdb_id}/season/{num}")
            cache[num] = sd
        rows = [dict(r) for r in db.q("SELECT * FROM items WHERE parent_id = ? AND type = 'episode'", (season["id"],))]
        titles = {r["id"]: _file_title(r.get("path")) for r in rows}
        parts_of = {r["id"]: _file_title_parts(r.get("path")) for r in rows}
        # a title Sonarr put into the name when renaming (the release had none) is only its guess: no evidence for
        # mapping by title - neither the file name's nor TheTVDB's title of that number (both come from the same guess)
        claimed = {r["id"] for r in rows if (titles[r["id"]] or parts_of[r["id"]]) and _sonarr_claimed(original_of(r))}
        if claimed and _release_counts_stories(rows, original_of):
            log.info("%s S%02d: Release zählt jede Geschichte wie TheTVDB - Titel von Sonarr gelten", show.get("title"), num or 0)
            claimed = set()
        for rid in claimed:
            titles[rid], parts_of[rid] = "", []
        if claimed:
            out["claimed"] += len(claimed)
            log.info("%s S%02d: %d Dateinamen-Titel stammen von Sonarr, nicht aus dem Release - Zuordnung über die Nummer",
                     show.get("title"), num or 0, len(claimed))
        if sd:
            out["seasons"].append((season, sd, running))
        off = offsets.get(num, 0) if running else 0
        episodes: dict = {}
        ends: dict = {}
        tmdb_eps: dict = {}
        pairs: dict | None = None
        if sd:
            ends = {r["episode_number"]: _episode_end(r) for r in rows}
            local = set()
            for n, end in ends.items():  # a double-episode file counts for every number it holds
                local.update(range(n, (end or n) + 1))
            tmdb_eps = {e["episode_number"]: e for e in sd.get("episodes", [])}
            episodes = tmdb_eps if running else _align_episodes(tmdb_eps, local)
            if not running and not any(titles[r["id"]] or parts_of[r["id"]] for r in rows):
                # no title from a release to go by: half-hour files against 11-minute TMDB episodes (rule in _runtime_pairs)
                pairs, why = _runtime_pairs(rows, tmdb_eps)
                if why:
                    log.info("%s S%02d: Laufzeit-Regel (Halbstunde = zwei TMDB-Folgen) nicht angewandt: %s", show.get("title"), num or 0, why)
        for ep in rows:
            e = episodes.get(ep["episode_number"] + off)
            sv = tvdb.get((num, ep["episode_number"]))
            if pairs and ep["episode_number"] in pairs:
                a, b = (tmdb_eps.get(k) for k in pairs[ep["episode_number"]])
                if a and b:
                    out["checked"] += 1
                    out["ok"] += 1
                    if not e or e.get("id") != a.get("id"):
                        ep["_remap"] = True
                        out["by_runtime"] += 1
                    # TheTVDB's data of this number (sv) belongs to Sonarr's wrong guess: not used
                    out["episodes"].append((ep, a, _join_names([(readable(a), a), (readable(b), b)]), None))
                    continue
            name = None
            if e:
                name = e.get("name") or ep["title"]
                end = ends.get(ep["episode_number"])
                if end:  # "S09E23-E24": title of both parts, "A / B"
                    eps_in = [episodes.get(k + off) for k in range(ep["episode_number"], end + 1)]
                    stories[ep["id"]] = eps_in
                    name = _join_names([(readable(x), x) for x in eps_in if x]) or name
            t = titles.get(ep["id"])
            parts = parts_of.get(ep["id"]) or []
            if parts:
                # double-episode file "A + B" (Baby Shark, Dino-Zug): every story found by its own title, named "A / B",
                # picture and text of the first story
                found = [get_index().find(k, num, ep["episode_number"] + i) for i, k in enumerate(parts)]
                if len(parts) == (_episode_end(ep) or 0) - ep["episode_number"] + 1:
                    # a story TMDB has under another title or not at all: TheTVDB's data of its number
                    for i, f in enumerate(found):
                        k, v = ep["episode_number"] + i, tvdb.get((num, ep["episode_number"] + i))
                        if not f and v and story_title(num, k):
                            found[i] = ({**v, "name": story_title(num, k), "vote_average": None}, story_title(num, k))
                            out["sonarr"] += 1
                stories[ep["id"]] = [f[0] if f else None for f in found]
                if found[0]:
                    e0 = found[0][0]
                    names = [readable(f[0], f[1]) if f else None for f in found]
                    if all(names):
                        out["checked"] += 1
                        out["ok"] += 1
                        if not e or e0["id"] != e.get("id"):
                            ep["_remap"] = True
                            out["by_title"] += 1
                        out["episodes"].append((ep, e0, _join_names([(n, f[0]) for n, f in zip(names, found)]), sv))
                        continue
                log.info("%s S%02dE%02d: Teile %s bei TMDB nicht gefunden (%s)", show.get("title"), num or 0, ep["episode_number"],
                         " + ".join(parts), ", ".join("ja" if f else "nein" for f in found))
            st = "" if ep["id"] in claimed else FILE_QUALITY_RE.sub("", _ep_key(sv["title"])) if sv and sv.get("title") else ""
            if st and (len(st) < 4 or GENERIC_EP_RE.match(st)):
                st = ""
            keys = [k for k in (t, st) if k]  # file name title (often German), TheTVDB's title from Sonarr (English)
            if not keys and sv and ep["id"] not in claimed and not tvdbweb.usable(sv.get("title")):
                # "TBA" in the file name and at Sonarr: TheTVDB's site may have the title in the library's language -
                # without it a missing TMDB number would pass for the second half of the episode before
                lt = tvdbweb.clean_title((tvdb_local(num, ep["episode_number"]) or {}).get("title"))
                lk = FILE_QUALITY_RE.sub("", _ep_key(lt)) if tvdbweb.usable(lt) else ""
                if len(lk) >= 4:
                    keys = [lk]
            if keys:
                index = get_index()
                out["checked"] += 1
                if e and any(index.matches(k, e) for k in keys):
                    out["ok"] += 1
                    out["num_ok"] += 1
                else:
                    alt = next((a for a in (index.find(k, num, ep["episode_number"]) for k in keys) if a), None)
                    if alt:
                        if not e or alt[0]["id"] != e.get("id") or alt[1] != name:
                            ep["_remap"] = not e or alt[0]["id"] != e.get("id")
                            out["by_title"] += 1
                        e, name = alt
                        out["ok"] += 1
                    elif e and _same_day(e.get("air_date"), sv.get("air_date") if sv else None):
                        # titles differ in every language (other translation, "Part 1" vs. own names) but TMDB's
                        # episode with this number aired the same day: it is the same one - keep TMDB's (German) data
                        out["by_date"] += 1
                        out["ok"] += 1
                    elif sv and (sv.get("title") or not e):
                        e, name = from_sonarr(ep, e, num, sv)
            elif not e and sv:  # no title anywhere to compare ("TBA" in file and at Sonarr), TMDB has no such number
                e, name = from_sonarr(ep, e, num, sv)
            if e:
                name = name or e.get("name") or ep["title"]
                if _generic_name(name):  # German name is only "Folge 42": English name, else TheTVDB's
                    name = readable(e, name) or name
                if name == ep["title"]:  # fell back to the file name's title: "A + B" shown as "A / B" like everywhere else
                    name = PLUS_SPLIT_RE.sub(" / ", name)
                name = tvdbweb.clean_title(name)  # "(#12)" never belongs to a title, whatever the source (Sonarr names files so)
                if not tvdbweb.usable(name):  # "TBA" everywhere: TheTVDB's site, the file name, else "Folge 12"
                    name = _no_title_left(tvdb_local(num, ep["episode_number"]), ep.get("path"), number=ep["episode_number"])
                out["episodes"].append((ep, e, name, sv))
    # TMDB lacks the German text of many old episodes (ThunderCats S02E11-S04: only titles): TheTVDB's in the library's
    # language from its web site, else TMDB's English text, else TheTVDB's via Sonarr (TheTVDB's are keyed by the file's
    # own numbers, so they always belong to this file) - better than none
    def text_of(e: dict | None, num: int, k: int, sv: dict | None) -> tuple[str | None, str | None]:
        """Overview of one story and where it came from (None = the episode's own)."""
        if (e or {}).get("overview"):
            return e["overview"], None
        if sv:  # Sonarr knows the episode: TheTVDB has it under the file's numbers
            ov = (tvdb_local(num, k, translate=False) or {}).get("overview")
            if ov:
                return ov, "tvdb_text"
        ov = None if not e or str(e.get("id", "")).startswith("sonarr:") else get_index().en_overview.get(e.get("id"))
        ov = ov or (sv or {}).get("overview")
        return (ov, "en_text") if ov else (None, None)
    for i, (ep, e, name, sv) in enumerate(out["episodes"]):
        num, first = ep["season_number"], ep["episode_number"]
        ov, src = text_of(e, num, first, sv)
        end = _episode_end(ep)
        if end and end > first:  # two stories in one file: the text of both
            eps_in = stories.get(ep["id"]) or []
            texts = [ov]
            for j, k in enumerate(range(first + 1, end + 1), 1):
                other = eps_in[j] if j < len(eps_in) else None
                if other and other.get("id") == e.get("id"):
                    continue  # one TMDB episode for both
                texts.append(text_of(other, num, k, tvdb.get((num, k)))[0])
            ov = _join_texts(texts)
        if ov and ov != e.get("overview"):
            out["episodes"][i] = (ep, {**e, "overview": ov}, name, sv)
        if src:
            out[src] += 1
    out["episodes"] = _split_shared_parts(out["episodes"])
    return out


PART_SUFFIX_RE = re.compile(r"\s*(?:[-–—,:]\s*)?(?:\((?:teil|part)?\s*(?:\d+|[ivx]+)\)|\b(?:teil|part)\s*(?:\d+|[ivx]+)|\b[ivx]+)\s*$", re.IGNORECASE)


def _split_shared_parts(entries: list) -> list:
    """TMDB keeps a multi-part story as ONE episode where TheTVDB/Sonarr have one file per part (Kampfstern Galactica:
    "Saga of a Star World" 1-3 = one TMDB episode). Then every part got the same still, overview and often the same
    title. Each part keeps TMDB's text but gets its own picture (TheTVDB's screenshot via Sonarr, else a frame of its
    own file) and, where the titles do not tell the parts apart, "<Titel> (Teil n)"."""
    groups: dict = {}
    for i, (ep, e, name, _sv) in enumerate(entries):
        if not str(e.get("id", "")).startswith("sonarr:"):
            groups.setdefault((ep.get("parent_id"), e.get("id")), []).append(i)
    res = [(ep, e, name) for ep, e, name, _sv in entries]
    for idx in groups.values():
        if len(idx) < 2:
            continue
        idx.sort(key=lambda i: entries[i][0]["episode_number"])
        names = [entries[i][2] for i in idx]
        base = PART_SUFFIX_RE.sub("", entries[idx[0]][1].get("name") or names[0]).strip() or names[0]
        # same title twice, or only "(1)"/"Teil 2"/"II" set them apart: number them uniformly; real story titles stay
        relabel = len(set(names)) < len(names) or all(PART_SUFFIX_RE.sub("", x).strip() == base for x in names)
        for n, i in enumerate(idx, 1):
            ep, e, name, sv = entries[i]
            still = (sv or {}).get("still_url")
            res[i] = (ep, {**e, "still_url": still, "still_path": None, "_part": True}, f"{base} (Teil {n})" if relabel else name)
    return res


PART1_RE = re.compile(r"(?:\(1\)|\bteil 1\b|\bpart 1\b|\bpart one\b)\s*$", re.IGNORECASE)


def _episode_end(row: dict) -> int | None:
    try:
        v = (json.loads(row.get("extra") or "{}") or {}).get("episode_end")
        return int(v) if v else None
    except (ValueError, TypeError):
        return None


def _align_episodes(episodes: dict[int, dict], local: set) -> dict[int, dict]:
    """TMDB merges two-part episodes into one, TVDB/Sonarr count them separately - and not only at the season's end
    (Friends S6: E15/16 "The One That Could Have Been" AND E24/25 "The Proposal"). When the library has more numbers than
    TMDB, split the TMDB episodes that look like double episodes (twice the usual runtime, "A / B", "... (1)") in order,
    so every later title moves to the right number. Falls back to splitting at the end when nothing qualifies."""
    nums = sorted(n for n in episodes if n)
    extra = (max(local) if local else 0) - (max(nums) if nums else 0)
    if extra <= 0 or not nums:
        return _split_double_episodes(episodes, local)
    runtimes = sorted(e.get("runtime") or 0 for e in episodes.values() if e.get("runtime"))
    median = runtimes[len(runtimes) // 2] if runtimes else 0
    scored = []
    for n in nums:
        e = episodes[n]
        name = (e.get("name") or "").strip()
        score = 0.0
        if median and e.get("runtime") and e["runtime"] >= 1.5 * median:
            score += e["runtime"] / median
        if len([p for p in DOUBLE_SPLIT_RE.split(name) if p]) == 2 or PART1_RE.search(name):
            score += 2
        if score:
            scored.append((score, n))
    splits = {n for _, n in sorted(scored, reverse=True)[:extra]}
    if not splits:
        return _split_double_episodes(episodes, local)
    out: dict[int, dict] = {}
    k = 1
    for n in nums:
        e = episodes[n]
        if n in splits:
            name = (e.get("name") or "").strip()
            parts = [p for p in DOUBLE_SPLIT_RE.split(name) if p]
            if len(parts) == 2:
                first, second = parts
            else:
                base = re.sub(r"\s*\(1\)\s*$", "", name)
                first, second = f"{base} (1)", f"{base} (2)"
            out[k] = {**e, "name": first, "episode_number": k}
            out[k + 1] = {**e, "name": second, "episode_number": k + 1}
            k += 2
        else:
            out[k] = {**e, "episode_number": k}
            k += 1
    if len(splits) < extra:  # still short: the old end-of-season rule for the rest
        out = _split_double_episodes(out, local)
    return out


def _split_double_episodes(episodes: dict[int, dict], local: set) -> dict[int, dict]:
    """TMDB often lists a two-part episode as ONE episode ("Endlich Hochzeit? (1) / Endlich Hochzeit? (2)"),
    TVDB/Sonarr as two files (E23 + E24). If episode N exists locally but not at TMDB while N-1 does, split N-1:
    'A / B' -> A + B, otherwise 'Title' -> 'Title (1)' + 'Title (2)'. Overview/still are shared."""
    out = dict(episodes)
    for n in sorted(x for x in local if x and x not in episodes):
        prev = out.get(n - 1)
        if not prev or (n - 1) not in local or (n - 1) not in episodes:
            continue
        name = (prev.get("name") or "").strip()
        parts = [p for p in DOUBLE_SPLIT_RE.split(name) if p] if name else []
        if len(parts) == 2:
            first, second = parts
        elif name:
            base = re.sub(r"\s*\(1\)\s*$", "", name)
            first, second = f"{base} (1)", f"{base} (2)"
        else:
            continue
        out[n - 1] = {**prev, "name": first}
        out[n] = {**prev, "name": second, "episode_number": n}
    return out


ART_SIZES = {"poster": ("w185", "w500"), "backdrop": ("w300", "w1280")}
TMDB_IMG_PATH = re.compile(r"^/[A-Za-z0-9_\-]+\.(jpg|jpeg|png|webp)$")


def _images_endpoint(item: dict) -> str | None:
    if item["type"] == "movie" and item.get("tmdb_id"):
        return f"/movie/{item['tmdb_id']}/images"
    if item["type"] == "show" and item.get("tmdb_id"):
        return f"/tv/{item['tmdb_id']}/images"
    if item["type"] == "season":
        show = db.q1("SELECT tmdb_id FROM items WHERE id = ?", (item["parent_id"],))
        if show and show["tmdb_id"] and item.get("season_number") is not None:
            return f"/tv/{show['tmdb_id']}/season/{item['season_number']}/images"
    return None


def artwork_choices(item_id: int) -> dict:
    """All posters and backgrounds TMDB has for a movie/show/season (German, English and without text first),
    so the admin can pick another one in the web UI."""
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item or item["type"] not in ("movie", "show", "season"):
        raise ValueError("Bilder lassen sich nur bei Filmen, Serien und Staffeln wählen")
    ep = _images_endpoint(item)
    out = {"posters": [], "backdrops": [], "tmdb": bool(ep and api_key())}
    # Radarr/Sonarr (if set up under Dienste): their pictures as choices too - mostly the ones of TheTVDB/fanart.tv,
    # the only ones there are for titles TMDB does not know
    for kind, url, src in _arr_choices(item):
        out["posters" if kind == "poster" else "backdrops"].append({"path": url, "thumb": url, "lang": None, "src": src})
    out["arr"] = bool(out["posters"] or out["backdrops"])
    out["manual"] = manual_art(item_id)  # "Auf Standard zurücksetzen" only for these
    out["defaults"] = art_defaults(item_id)  # pictures the admin made the standard (marked in the dialog)
    from . import arr  # noqa: PLC0415
    out["arr_error"] = arr.problem("radarr" if item["type"] == "movie" else "sonarr")
    if not out["tmdb"]:
        _seerr_choices(item, out)
        return out
    lang = (tmdb_language() or "de").split("-")[0]
    with _client() as client:
        d = _get(client, ep, include_image_language=f"{lang},en,null") or {}
    order = {lang: 0, None: 1, "en": 2}
    for key, kind in (("posters", "poster"), ("backdrops", "backdrop")):
        imgs = sorted(d.get(key) or [], key=lambda x: (order.get(x.get("iso_639_1"), 3), -(x.get("vote_average") or 0)))
        small = ART_SIZES[kind][0]
        out[key] += [{"path": x["file_path"], "thumb": f"{IMG}/{small}{x['file_path']}", "lang": x.get("iso_639_1"),
                      "w": x.get("width"), "h": x.get("height"), "src": "TMDB"} for x in imgs[:60] if x.get("file_path")]
    if not d:  # TMDB did not answer (key wrong or expired): Seerr asks TMDB with its own access
        _seerr_choices(item, out)
    return out


def tmdb_art_paths(item: dict, kind: str, n: int) -> list[str]:
    """The first n TMDB pictures of a title in the dialog's order (own language, without text, English)."""
    ep = _images_endpoint(item) if api_key() else None
    if not ep:
        return []
    lang = (tmdb_language() or "de").split("-")[0]
    with _client() as client:
        d = _get(client, ep, include_image_language=f"{lang},en,null") or {}
    order = {lang: 0, None: 1, "en": 2}
    imgs = sorted(d.get(kind + "s") or [], key=lambda x: (order.get(x.get("iso_639_1"), 3), -(x.get("vote_average") or 0)))
    return [x["file_path"] for x in imgs if x.get("file_path")][:n]


def _seerr_choices(item: dict, out: dict) -> None:
    """Pictures of the best Seerr search hits for the title (Seerr has its own TMDB access - the way to TMDB's
    pictures when Laterna's key is missing or the title is not matched). The paths are TMDB picture paths."""
    from . import discover  # noqa: PLC0415
    target = db.q1("SELECT * FROM items WHERE id = ?", (item["parent_id"],)) if item["type"] == "season" else item
    if not target or not discover._seerr():
        return
    want = "movie" if target["type"] == "movie" else "tv"
    try:
        hits = [r for r in (discover._seerr_search(target["title"]) or []) if r.get("mediaType") == want]
    except Exception as e:  # noqa: BLE001
        log.info("Seerr-Suche für Bilder fehlgeschlagen: %s", e)
        return
    if target.get("year"):  # same year first
        hits.sort(key=lambda r: (r.get("firstAirDate") or r.get("releaseDate") or "")[:4] != str(target["year"]))
    seen = {x["path"] for x in out["posters"] + out["backdrops"]}
    for r in hits[:4]:
        year = (r.get("firstAirDate") or r.get("releaseDate") or "")[:4]
        label = f"Seerr: {r.get('name') or r.get('title') or ''}{f' ({year})' if year else ''}"
        for key, kind, field in (("posters", "poster", "posterPath"), ("backdrops", "backdrop", "backdropPath")):
            p = r.get(field)
            if p and TMDB_IMG_PATH.match(p) and p not in seen:
                seen.add(p)
                out[key].append({"path": p, "thumb": f"{IMG}/{ART_SIZES[kind][0]}{p}", "lang": None, "src": label})
    out["seerr"] = bool(hits)


def _arr_choices(item: dict) -> list[tuple[str, str, str]]:
    """(kind, url, source) of the pictures Radarr/Sonarr have for a movie, show or season."""
    from . import arr  # noqa: PLC0415
    target = item
    if item["type"] == "season":
        target = db.q1("SELECT * FROM items WHERE id = ?", (item["parent_id"],)) or {}
    try:
        art = arr.artwork(target) if target else {}
    except Exception as e:  # noqa: BLE001 - Radarr/Sonarr down: just no extra choices
        log.warning("Bilder aus Radarr/Sonarr nicht abrufbar: %s", e)
        return []
    src = "Radarr" if target.get("type") == "movie" else "Sonarr"
    out = []
    if item["type"] == "season":
        u = (art.get("seasons") or {}).get(item.get("season_number"))
        if u:
            out.append(("poster", u, src))
        for kind in ("poster", "backdrop"):  # the show's pictures fit a season too
            if art.get(kind):
                out.append((kind, art[kind], src + " (Serie)"))
        return out
    return [(kind, art[kind], src) for kind in ("poster", "backdrop") if art.get(kind)]


def manual_art(item_id: int) -> list[str]:
    """Which pictures (poster/backdrop) the admin uploaded or picked himself without making them the standard -
    only those can be reset."""
    _, ex = _extra_of(item_id)
    return [k for k in ex.get("art_manual") or [] if k in ART_SIZES]


def _set_extra(item_id: int, key: str, value) -> None:
    row, ex = _extra_of(item_id)
    if not row:
        return
    if value:
        ex[key] = value
    else:
        ex.pop(key, None)
    db.ex("UPDATE items SET extra = ? WHERE id = ?", (json.dumps(ex) if ex else None, item_id))


def mark_manual_art(item_id: int, kind: str, on: bool = True) -> None:
    _, ex = _extra_of(item_id)
    _set_extra(item_id, "art_manual", [k for k in ex.get("art_manual") or [] if k != kind] + ([kind] if on else []))


# A picture the admin made the standard (instead of TMDB's first one): "Auf Standard zurücksetzen" and "Metadaten neu
# laden" come back to it. A TMDB path, a Radarr/Sonarr address, or "upload" (own file, kept in DEFAULT_ART_DIR because
# "Metadaten neu laden" empties the title's picture folder).
def _default_art_dir() -> Path:
    return config.METADATA_DIR / "art-defaults"


def _default_upload(item_id: int, kind: str) -> Path:
    return _default_art_dir() / f"{item_id}-{kind}"


def art_defaults(item_id: int) -> dict:
    _, ex = _extra_of(item_id)
    return {k: v for k, v in (ex.get("art_default") or {}).items() if k in ART_SIZES and v}


def _set_art_default(item_id: int, kind: str, value: str | None) -> None:
    d = art_defaults(item_id)
    if value:
        d[kind] = value
    else:
        d.pop(kind, None)
    if value != "upload":
        _default_upload(item_id, kind).unlink(missing_ok=True)
    _set_extra(item_id, "art_default", d)


def _changed(item_id: int, kind: str, before) -> bool:
    return db.q1(f"SELECT has_{kind} v FROM items WHERE id = ?", (item_id,))["v"] != before


def _apply_art(item_id: int, kind: str, path: str) -> bool:
    """Load a TMDB path or a full address (Radarr/Sonarr) as the title's picture. True when it was stored."""
    before = db.q1(f"SELECT has_{kind} v FROM items WHERE id = ?", (item_id,))["v"]
    if path == "upload":
        f = _default_upload(item_id, kind)
        if f.exists():
            store_image(item_id, kind, f.read_bytes())
    elif path.startswith("http"):
        _download_url(None, item_id, kind, path)
    else:
        with _client() as client:
            _download(client, item_id, kind, path, ART_SIZES[kind][1])
    return _changed(item_id, kind, before)


def apply_defaults(item_id: int) -> None:
    """After "Metadaten neu laden": the pictures the admin made the standard come back."""
    for kind, path in art_defaults(item_id).items():
        try:
            _apply_art(item_id, kind, path)
        except Exception as e:  # noqa: BLE001
            log.warning("Standardbild nicht wiederhergestellt: %s", e)


def reset_artwork(item_id: int, kind: str) -> dict:
    """Own or chosen poster/background removed: back to the standard one - the one the admin made the standard, else
    a picture file in the folder, else TMDB, else Radarr/Sonarr (else nothing: seasons then show a frame grab)."""
    if kind not in ART_SIZES:
        raise ValueError("Ungültige Auswahl")
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item or item["type"] not in ("movie", "show", "season"):
        raise ValueError("Bilder lassen sich nur bei Filmen, Serien und Staffeln wählen")
    # the own picture stays until the standard one is there (no poster-less moment, nothing lost if nothing is found)
    mark_manual_art(item_id, kind, False)
    _set_extra(item_id, "art_rot", {k: v for k, v in (_extra_of(item_id)[1].get("art_rot") or {}).items() if k != kind})
    before = db.q1(f"SELECT has_{kind} v FROM items WHERE id = ?", (item_id,))["v"]
    own = art_defaults(item_id).get(kind)
    if own:
        try:
            if _apply_art(item_id, kind, own):
                return {"ok": True, "source": "Standard"}
        except Exception as e:  # noqa: BLE001
            log.warning("Eigenes Standardbild nicht geladen: %s", e)
    from . import scanner  # noqa: PLC0415
    side = {}
    try:
        if item["type"] == "movie" and item.get("path"):
            p = Path(item["path"])
            side = scanner._local_sidecars(p.parent, p.stem)
        elif item["type"] == "show" and item.get("folder"):
            side = scanner._local_sidecars(Path(item["folder"]))
    except OSError:
        side = {}
    if kind in side:
        store_image(item_id, kind, side[kind].read_bytes())
        return {"ok": True, "source": "Ordner"}
    ep = _images_endpoint(item) if api_key() else None
    if ep:  # only TMDB's standard picture of this title - not a refresh of the whole show with every episode
        try:
            with _client() as client:
                d = _get(client, ep[:-len("/images")], lang=_library_language(item["library_id"])) or {}
                _download(client, item_id, kind, d.get("poster_path" if kind == "poster" else "backdrop_path"), ART_SIZES[kind][1])
        except Exception as e:  # noqa: BLE001
            log.warning("Standardbild von TMDB nicht geladen: %s", e)
    if _changed(item_id, kind, before):
        return {"ok": True, "source": "TMDB"}
    # Radarr/Sonarr only fill in missing pictures: so now the own one goes
    image_path(item_id, kind).unlink(missing_ok=True)
    db.ex(f"UPDATE items SET has_{kind} = 0 WHERE id = ?", (item_id,))
    show = db.q1("SELECT * FROM items WHERE id = ?", (item["parent_id"] if item["type"] == "season" else item_id,))
    if show:
        arr_artwork(show["id"])
    got = db.q1(f"SELECT has_{kind} v FROM items WHERE id = ?", (item_id,))["v"]
    return {"ok": True, "source": "automatisch" if got else None}


def _check_art(item_id: int, kind: str, path: str) -> dict:
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item or item["type"] not in ("movie", "show", "season"):
        raise ValueError("Bilder lassen sich nur bei Filmen, Serien und Staffeln wählen")
    arr_url = (path or "").startswith("http") and kind in ART_SIZES
    if arr_url and not any(k == kind and u == path for k, u, _ in _arr_choices(item)):
        raise ValueError("Ungültige Auswahl")  # only addresses Radarr/Sonarr offered, never any URL from outside
    if kind not in ART_SIZES or not (arr_url or TMDB_IMG_PATH.match(path or "")):
        raise ValueError("Ungültige Auswahl")
    return item


def set_artwork(item_id: int, kind: str, path: str, as_default: bool = False) -> dict:
    """Use the chosen picture as poster/background. as_default: it becomes the standard (no "zurücksetzen", comes
    back after "Metadaten neu laden"); otherwise it is an own choice that can be reset to the standard."""
    _check_art(item_id, kind, path)
    if not _apply_art(item_id, kind, path):
        raise ValueError("Bild konnte nicht geladen werden")
    if as_default:
        _set_art_default(item_id, kind, path)
    mark_manual_art(item_id, kind, not as_default)
    return {"ok": True}


def upload_artwork(item_id: int, kind: str, data: bytes, as_default: bool = False) -> dict:
    """Own picture file. as_default: it becomes the standard (a copy is kept for "Metadaten neu laden")."""
    if kind not in ART_SIZES:
        raise ValueError("Ungültige Auswahl")
    store_image(item_id, kind, data)
    if as_default:
        _default_art_dir().mkdir(parents=True, exist_ok=True)
        _default_upload(item_id, kind).write_bytes(data)
        _set_art_default(item_id, kind, "upload")
    mark_manual_art(item_id, kind, not as_default)
    return {"ok": True}


def _extra_of(item_id: int) -> tuple[dict | None, dict]:
    row = db.q1("SELECT id, type, extra FROM items WHERE id = ?", (item_id,))
    if not row:
        return None, {}
    try:
        return row, json.loads(row["extra"] or "{}") or {}
    except ValueError:
        return row, {}


def block_still(item_id: int) -> dict:
    """The episode picture from TMDB/TheTVDB is wrong (e.g. a picture of another show): delete it and never load it
    again. The episode then shows a frame grab from its own file. Known source -> only that picture is blocked (a
    corrected one at TMDB would come later); unknown (loaded before 0.73.4) -> no outside picture for this episode."""
    row, ex = _extra_of(item_id)
    if not row or row["type"] != "episode":
        raise ValueError("Nur bei Episoden möglich")
    src = ex.get("still_src")
    if src:
        lst = ex.get("blocked_stills") or []
        if src not in lst:
            lst.append(src)
        ex["blocked_stills"] = lst
        ex.pop("still_src", None)
    else:
        ex["still_blocked"] = True
    db.ex("UPDATE items SET extra = ?, has_backdrop = 0 WHERE id = ?", (json.dumps(ex), item_id))
    delete_images(item_id)
    log.info("Episodenbild von Item %s gesperrt (%s)", item_id, src or "alle Fremdbilder")
    return {"ok": True, "blocked": src or "alle"}


def unblock_still(item_id: int) -> dict:
    """Lift every picture block of the episode and load its picture again."""
    row, ex = _extra_of(item_id)
    if not row or row["type"] != "episode":
        raise ValueError("Nur bei Episoden möglich")
    ex.pop("blocked_stills", None)
    ex.pop("still_blocked", None)
    db.ex("UPDATE items SET extra = ?, has_backdrop = 0 WHERE id = ?", (json.dumps(ex), item_id))
    delete_images(item_id)
    refresh_item(item_id)
    return {"ok": True}


def still_is_blocked(extra: dict) -> bool:
    return bool(extra.get("still_blocked") or extra.get("blocked_stills"))


def refresh_item(item_id: int, force: bool = False) -> bool:
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item or not api_key():
        return False
    if force:
        db.ex("UPDATE items SET metadata_fetched = 0, tmdb_id = NULL, tmdb_manual = 0, has_poster = 0, has_backdrop = 0 WHERE id = ?", (item_id,))
        delete_images(item_id)
        mark_manual_art(item_id, "poster", False)
        mark_manual_art(item_id, "backdrop", False)
        if item["type"] == "show":
            _reset_children_artwork(item_id)
        item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if item["type"] not in ("movie", "show", "season", "episode"):
        return False
    _local.lang = _library_language(item["library_id"])
    try:
        ok = _refresh_item(item)
        if force:
            apply_defaults(item_id)
        return ok
    finally:
        _local.lang = None


def arr_artwork(item_id: int) -> int:
    """Missing poster/background (and season posters) from Radarr/Sonarr, when TMDB had none. Returns how many were added."""
    from . import arr  # noqa: PLC0415
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item or item["type"] not in ("movie", "show"):
        return 0
    try:
        art = arr.artwork(item)
    except Exception as e:  # noqa: BLE001 - Radarr/Sonarr down must never stop the metadata
        log.warning("Bilder aus Radarr/Sonarr für %s nicht geholt: %s", item["title"], e)
        return 0
    if not art:
        return 0
    n = 0
    for kind in ("poster", "backdrop"):
        if not item.get("has_" + kind) and art.get(kind):
            _download_url(None, item_id, kind, art[kind])
            n += 1
    if item["type"] == "show" and art.get("seasons"):
        for s in db.q("SELECT id, season_number FROM items WHERE parent_id = ? AND type = 'season' AND has_poster = 0", (item_id,)):
            u = art["seasons"].get(s["season_number"])
            if u:
                _download_url(None, s["id"], "poster", u)
                n += 1
    if n:
        log.info("%s: %d Bild(er) von %s", item["title"], n, "Sonarr" if item["type"] == "show" else "Radarr")
    return n


def _refresh_item(item: dict) -> bool:
    with _client() as client:
        if item["type"] in ("movie", "show"):
            ok = fetch_movie(client, item) if item["type"] == "movie" else fetch_show(client, item)
            arr_artwork(item["id"])
            return ok
        if item["type"] in ("season", "episode"):
            show_id = item["parent_id"]
            if item["type"] == "episode":
                season = db.q1("SELECT parent_id FROM items WHERE id = ?", (item["parent_id"],))
                show_id = season["parent_id"] if season else None
            show = db.q1("SELECT * FROM items WHERE id = ?", (show_id,)) if show_id else None
            return fetch_show(client, show) if show else False
    return False


def refresh_library(lib_id: int, force: bool = False, only_ids: list[int] | None = None, progress=None) -> int:
    """only_ids: just these movies/shows (rescan of a single folder) instead of every title still lacking metadata."""
    if not api_key():
        log.info("Kein TMDB API-Key, Metadaten werden übersprungen")
        return 0
    _local.lang = _library_language(lib_id)
    try:
        return _refresh_library(lib_id, force, only_ids, progress)
    finally:
        _local.lang = None


def _refresh_library(lib_id: int, force: bool, only_ids: list[int] | None = None, progress=None) -> int:
    """progress(done, total): called per title (scan progress bar in the setup wizard)."""
    cond = "" if force else """ AND (metadata_fetched = 0 OR (type = 'show' AND EXISTS (SELECT 1 FROM items e JOIN items se ON se.id = e.parent_id
                                   WHERE se.parent_id = items.id AND e.metadata_fetched = 0 AND e.missing = 0)))"""  # new episodes of known shows
    if only_ids is not None:
        if not only_ids:
            return 0
        cond += f" AND id IN ({','.join(str(int(i)) for i in only_ids)})"
    done = 0
    rows = db.q(f"SELECT * FROM items WHERE library_id = ? AND type IN ('movie','show') AND missing = 0{cond}", (lib_id,))
    with _client() as client:
        for n, item in enumerate(rows):
            if progress:
                progress(n, len(rows))
            try:
                ok = fetch_movie(client, item) if item["type"] == "movie" else fetch_show(client, item)
                arr_artwork(item["id"])
                done += int(ok)
                if not ok and not getattr(_local, "tmdb_failed", None):
                    db.ex("UPDATE items SET metadata_fetched = 1 WHERE id = ?", (item["id"],))  # really not found: avoid retry loop
            except Exception:  # noqa: BLE001
                log.exception("Metadaten für %s fehlgeschlagen", item["title"])
            if getattr(_local, "tmdb_failed", None) == "auth":  # every further title would fail the same way; they stay open for later
                log.warning("TMDB lehnt den API-Schlüssel ab – %d Titel bleiben offen und werden später geholt", len(rows) - n)
                break
    if progress:
        progress(len(rows), len(rows))
    return done


_retry_lock = threading.Lock()


def retry_unmatched() -> int:
    """Titles without a TMDB match get another try - after a new key or when TMDB works again (a scan while the key was
    wrong or TMDB was down left them unmatched)."""
    if not api_key() or not _retry_lock.acquire(blocking=False):
        return 0
    try:
        from . import scanner  # noqa: PLC0415
        done = 0
        for lib in db.q("SELECT * FROM libraries WHERE type IN ('movie','tv')"):
            if scanner.library_options(lib)["agent"] != "tmdb":
                continue
            db.ex("UPDATE items SET metadata_fetched = 0 WHERE library_id = ? AND tmdb_id IS NULL AND missing = 0 AND type IN ('movie','show')", (lib["id"],))
            done += refresh_library(lib["id"])
        if done:
            log.info("Nachträglich bei TMDB gefunden: %d Titel", done)
            from . import events  # noqa: PLC0415
            events.record("server", f"Metadaten nachgeholt: {done} Titel jetzt TMDB zugeordnet")
        return done
    finally:
        _retry_lock.release()


def retry_unmatched_async() -> None:
    threading.Thread(target=retry_unmatched, daemon=True, name="laterna-tmdb-retry").start()


def search_candidates(item_id: int, query: str | None = None) -> list[dict]:
    """Manual identification: list TMDB candidates for an item."""
    item = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if not item or not api_key():
        return []
    kind = "movie" if item["type"] == "movie" else "tv"
    with _client() as client:
        res = _get(client, f"/search/{kind}", query=query or item["title"])
    out = []
    for r in (res or {}).get("results", [])[:15]:
        out.append({
            "tmdb_id": r["id"], "title": r.get("title") or r.get("name"),
            "year": (r.get("release_date") or r.get("first_air_date") or "")[:4],
            "overview": (r.get("overview") or "")[:200],
            "poster": f"{IMG}/w185{r['poster_path']}" if r.get("poster_path") else None,
        })
    return out


def _reset_children_artwork(show_id: int) -> None:
    """A show that is re-identified or force-refreshed: its season posters and episode stills came from the old TMDB
    entry as well, so they must be fetched again (fetch_show only downloads artwork that is missing)."""
    for season in db.q("SELECT id FROM items WHERE parent_id = ? AND type = 'season'", (show_id,)):
        db.ex("UPDATE items SET has_poster = 0, has_backdrop = 0 WHERE id = ? OR (parent_id = ? AND type = 'episode')", (season["id"], season["id"]))
        delete_images(season["id"])
        for ep in db.q("SELECT id FROM items WHERE parent_id = ? AND type = 'episode'", (season["id"],)):
            delete_images(ep["id"])


def identify(item_id: int, tmdb_id: int) -> bool:
    item = db.q1("SELECT type FROM items WHERE id = ?", (item_id,))
    # tmdb_manual: the admin's choice wins over Sonarr/Radarr from now on
    db.ex("UPDATE items SET tmdb_id = ?, tmdb_manual = 1, metadata_fetched = 0, has_poster = 0, has_backdrop = 0 WHERE id = ?", (tmdb_id, item_id))
    delete_images(item_id)
    if item and item["type"] == "show":
        _reset_children_artwork(item_id)
    return refresh_item(item_id)


def hint_check() -> int:
    """Shows/films whose stored TMDB-ID differs from the one in the folder name or from Sonarr/Radarr (wrongly matched
    by title before, renamed, or changed in Sonarr/Radarr later) get the metadata of the right title.
    Manually identified ones are left alone."""
    from . import arr  # noqa: PLC0415
    if not api_key():
        return 0
    arr.invalidate()
    fixed = 0
    with _client() as client:
        for item in db.q("SELECT * FROM items WHERE type IN ('show','movie') AND missing = 0 AND tmdb_manual = 0"):
            kind = "tv" if item["type"] == "show" else "movie"
            try:
                hid, _ = _hint_id(client, item, kind)
                if not hid or hid == item["tmdb_id"] or hid in _hint_dead:
                    continue
                _local.lang = _library_language(item["library_id"])
                ok = fetch_show(client, item) if kind == "tv" else fetch_movie(client, item)
                if ok:
                    fixed += 1
                    title_logos([item["id"]])  # fetch_* rewrote extra: logo and recommendations of the new title
                    related(db.q1("SELECT * FROM items WHERE id = ?", (item["id"],)))
            except Exception:  # noqa: BLE001
                log.exception("ID-Abgleich für %s fehlgeschlagen", item["title"])
            finally:
                _local.lang = None
    if fixed:
        log.info("ID-Abgleich (Ordnername/Sonarr/Radarr): %d Titel neu zugeordnet", fixed)
    return fixed


def collection_check() -> int:
    """Film series against Radarr: films whose Radarr collection differs from the stored one get it (and its TMDB
    name) right away, so the library sorts them with the rest of the series."""
    from . import arr  # noqa: PLC0415
    if not api_key():
        return 0
    fixed = 0
    for item in db.q("SELECT * FROM items WHERE type = 'movie' AND missing = 0 AND tmdb_id IS NOT NULL"):
        try:
            rc = arr.radarr_collection(item)
            if not rc:
                continue
            rel = (json.loads(item.get("extra") or "{}") or {}).get("rel") or {}
            if rel.get("v") != RELATED_VERSION or rel.get("col_id") == rc[0]:  # old data: related_backfill does it
                continue
            related(item, force=True, regroup=False)
            fixed += 1
            time.sleep(0.3)
        except Exception as e:  # noqa: BLE001
            log.warning("Filmreihe %s: %s", item["title"], e)
    if fixed:
        log.info("Filmreihen mit Radarr abgeglichen: %d Filme aktualisiert", fixed)
    return fixed


def arr_loop() -> None:
    """ID comparison (folder names, Sonarr/Radarr) shortly after the start and then every 6 hours."""
    time.sleep(120)
    while True:
        try:
            hint_check()
        except Exception:  # noqa: BLE001
            log.exception("Sonarr/Radarr-Abgleich fehlgeschlagen")
        try:
            related_backfill()  # films added since the last run
            collection_check()
            series_keys()
        except Exception:  # noqa: BLE001
            log.exception("Filmreihen-Abgleich mit Radarr fehlgeschlagen")
        try:
            from . import audiobooks  # noqa: PLC0415
            audiobooks.backfill()
        except Exception:  # noqa: BLE001
            log.exception("Listenarr-Abgleich fehlgeschlagen")
        time.sleep(6 * 3600)


def lock_fields(item_id: int, title: bool = False, overview: bool = False) -> None:
    """Title/overview typed by hand: metadata updates (TMDB, Sonarr) no longer overwrite them."""
    row = db.q1("SELECT extra FROM items WHERE id = ?", (item_id,))
    try:
        ex = json.loads((row or {}).get("extra") or "{}") or {}
    except ValueError:
        ex = {}
    if title:
        ex["title_manual"] = True
    if overview:
        ex["overview_manual"] = True
    db.ex("UPDATE items SET extra = ? WHERE id = ?", (json.dumps(ex), item_id))
