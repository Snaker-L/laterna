"""Externe Dienste (Sonarr, Radarr, Lidarr, Whisparr, Listenarr …) als Liste statt fester Felder: beliebig viele, auch
mehrere vom selben Typ (zweites Sonarr für Anime/4K). Gespeichert als JSON in der Einstellung "services":
[{"id": "s1", "type": "sonarr", "name": "Sonarr", "url": "http://…:8989", "api_key": "…"}]

Was Laterna je Typ damit macht:
  sonarr     TMDB-ID der Serie, TheTVDB-Folgendaten, fehlende Folgen (gelbes Dreieck)
  radarr     TMDB-ID des Films
  lidarr     Künstlerfotos, fehlende Alben/Titel
  whisparr   Titel, Poster, Beschreibung direkt aus Whisparr (TMDB kennt diese Inhalte nicht)
  listenarr  Cover, Autor, Beschreibung von Hörbüchern

Die alten Einzel-Einstellungen (sonarr_url/…_api_key usw.) werden beim ersten Zugriff übernommen."""
import json
import logging
import threading
import urllib.error
import urllib.request
import uuid

from . import db

log = logging.getLogger("laterna.services")
_lock = threading.Lock()

TYPES = {
    # type: (label, default port, API prefix, status path, list path + what it counts)
    "sonarr": {"label": "Sonarr", "port": 8989, "status": "/api/v3/system/status", "list": ("/api/v3/series", "Serien")},
    "radarr": {"label": "Radarr", "port": 7878, "status": "/api/v3/system/status", "list": ("/api/v3/movie", "Filme")},
    "lidarr": {"label": "Lidarr", "port": 8686, "status": "/api/v1/system/status", "list": ("/api/v1/artist", "Künstler")},
    "whisparr": {"label": "Whisparr", "port": 6969, "status": "/api/v3/system/status", "list": ("/api/v3/movie", "Titel")},
    "listenarr": {"label": "Listenarr", "port": 5000, "status": None, "list": ("/api/v1/library", "Hörbücher")},
}
LEGACY = ("sonarr", "radarr", "lidarr")


def _load() -> list[dict]:
    raw = db.get_setting("services")
    if raw is None:
        return _migrate()
    try:
        data = json.loads(raw)
        return data if isinstance(data, list) else []
    except ValueError:
        return []


def _migrate() -> list[dict]:
    out = []
    for t in LEGACY:
        url, key = (db.get_setting(f"{t}_url") or "").strip(), (db.get_setting(f"{t}_api_key") or "").strip()
        if url and key:
            out.append({"id": _new_id(), "type": t, "name": TYPES[t]["label"], "url": url.rstrip("/"), "api_key": key})
    _save(out)
    if out:
        log.info("Dienste übernommen: %s", ", ".join(s["name"] for s in out))
    return out


def _save(items: list[dict]) -> None:
    db.set_setting("services", json.dumps(items))
    # the old single fields mirror the first instance per type (older code paths, downgrade)
    for t in LEGACY:
        first = next((s for s in items if s["type"] == t), None)
        db.set_setting(f"{t}_url", first["url"] if first else None)
        db.set_setting(f"{t}_api_key", first["api_key"] if first else None)
    _invalidate()


def _invalidate() -> None:
    from . import arr, completeness, lidarr  # noqa: PLC0415
    arr.invalidate()
    completeness.invalidate()
    lidarr._cache["artists"] = None


def _new_id() -> str:
    return "s" + uuid.uuid4().hex[:8]


def all_() -> list[dict]:
    with _lock:
        return [dict(s) for s in _load()]


def of_type(t: str) -> list[dict]:
    return [s for s in all_() if s.get("type") == t and s.get("url") and s.get("api_key")]


def first(t: str) -> tuple[str, str]:
    """(url, key) of the first instance of a type, ("", "") if there is none."""
    s = next(iter(of_type(t)), None)
    return (s["url"], s["api_key"]) if s else ("", "")


def public() -> list[dict]:
    """For the settings page: without the keys (they are write-only)."""
    return [{**{k: v for k, v in s.items() if k != "api_key"}, "key_set": bool(s.get("api_key")),
             "label": TYPES.get(s["type"], {}).get("label", s["type"])} for s in all_()]


def upsert(data: dict) -> dict:
    t = (data.get("type") or "").strip()
    if t not in TYPES:
        raise ValueError("Unbekannter Dienst-Typ")
    url = (data.get("url") or "").strip().rstrip("/")
    if not url.startswith(("http://", "https://")):
        raise ValueError("Adresse muss mit http:// oder https:// beginnen")
    with _lock:
        items = _load()
        cur = next((s for s in items if s["id"] == data.get("id")), None) if data.get("id") else None
        key = (data.get("api_key") or "").strip() or (cur or {}).get("api_key", "")
        if not key:
            raise ValueError("API-Key eintragen")
        entry = {"id": cur["id"] if cur else _new_id(), "type": t, "name": (data.get("name") or "").strip() or TYPES[t]["label"],
                 "url": url, "api_key": key}
        if cur:
            items[items.index(cur)] = entry
        else:
            items.append(entry)
        _save(items)
    return {k: v for k, v in entry.items() if k != "api_key"}


def delete(sid: str) -> bool:
    with _lock:
        items = _load()
        rest = [s for s in items if s["id"] != sid]
        if len(rest) == len(items):
            return False
        _save(rest)
    return True


def get_json(svc: dict, path: str, timeout: int = 30):
    req = urllib.request.Request(svc["url"] + path, headers={"X-Api-Key": svc["api_key"], "Accept": "application/json", "User-Agent": "Laterna"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read()
        if "json" not in (r.headers.get("Content-Type") or ""):
            raise ValueError("keine API-Antwort (falsche Adresse oder Dienst-Typ?)")
        return json.loads(body)


def send_json(svc: dict, method: str, path: str, body=None, timeout: int = 60):
    """PUT/POST/DELETE with a JSON body to a *arr API; returns the decoded answer (None if empty). Raises on HTTP errors
    with the service's own message (Sonarr/Radarr answer validation errors as a list of {"errorMessage": …})."""
    import urllib.error  # noqa: PLC0415
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(svc["url"] + path, data=data, method=method,
                                 headers={"X-Api-Key": svc["api_key"], "Accept": "application/json", "Content-Type": "application/json", "User-Agent": "Laterna"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw and "json" in (r.headers.get("Content-Type") or "") else None
    except urllib.error.HTTPError as e:
        try:
            err = json.loads(e.read() or b"null")
            msg = "; ".join(x.get("errorMessage", "") for x in err) if isinstance(err, list) else (err or {}).get("message") or str(e)
        except ValueError:
            msg = str(e)
        raise RuntimeError(f"{svc.get('name')}: {msg}") from None


def test(data: dict) -> dict:
    """Test with the values typed into the form; empty key = the saved one of that entry."""
    t = data.get("type")
    if t not in TYPES:
        return {"ok": False, "error": "Unbekannter Dienst-Typ"}
    saved = next((s for s in all_() if s["id"] == data.get("id")), None) if data.get("id") else None
    url = (data.get("url") or (saved or {}).get("url") or "").strip().rstrip("/")
    key = (data.get("api_key") or (saved or {}).get("api_key") or "").strip()
    if not url or not key:
        return {"ok": False, "error": "Adresse und API-Key eintragen"}
    if not url.startswith(("http://", "https://")):
        return {"ok": False, "error": "Adresse muss mit http:// oder https:// beginnen"}
    svc = {"url": url, "api_key": key}
    spec = TYPES[t]
    try:
        version = None
        if spec["status"]:
            st = get_json(svc, spec["status"], timeout=10)
            app = (st.get("appName") or "").lower()
            if app and app != t:
                return {"ok": False, "error": f"Das ist {st.get('appName')}, nicht {spec['label']}"}
            version = st.get("version")
        items = get_json(svc, spec["list"][0], timeout=30)
        n = len(items) if isinstance(items, list) else len((items or {}).get("items") or [])
        return {"ok": True, "version": version, "count": n, "unit": spec["list"][1]}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": "API-Key falsch" if e.code == 401 else f"HTTP {e.code}"}
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"ok": False, "error": f"nicht erreichbar ({e})"}
