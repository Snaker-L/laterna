"""Externe Dienste (Sonarr, Radarr, Lidarr, Whisparr, Listenarr …) als Liste statt fester Felder: beliebig viele, auch
mehrere vom selben Typ (zweites Sonarr für Anime/4K). Gespeichert als JSON in der Einstellung "services":
[{"id": "s1", "type": "sonarr", "name": "Sonarr", "url": "http://…:8989", "api_key": "…"}]

Was Laterna je Typ damit macht:
  sonarr     TMDB-ID der Serie, TheTVDB-Folgendaten, fehlende Folgen (gelbes Dreieck), Poster/Hintergrund/Staffelposter,
             wenn TMDB keine hat
  radarr     TMDB-ID des Films, Poster/Hintergrund, wenn TMDB keine hat
  lidarr     Künstlerfotos, fehlende Alben/Titel
  whisparr   Titel, Poster, Beschreibung direkt aus Whisparr (TMDB kennt diese Inhalte nicht)
  listenarr  Cover, Autor, Beschreibung von Hörbüchern
  seerr      Suche & Anfragen: Status (angefragt/verfügbar) und Anfragen über Seerr
web_url (optional): Adresse für den Browser, wenn Laterna den Dienst intern anders erreicht (Links „In … öffnen“).

Die alten Einzel-Einstellungen (sonarr_url/…_api_key usw.) werden beim ersten Zugriff übernommen."""
import asyncio
import ipaddress
import json
import logging
import re
import socket
import threading
import urllib.error
import urllib.parse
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
    # Suche & Anfragen: Status „angefragt/verfügbar“ und Anfragen über Seerr (Jellyseerr/Overseerr)
    "seerr": {"label": "Seerr", "port": 5055, "status": "/api/v1/status", "list": ("/api/v1/request?take=100", "Anfragen")},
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
    from . import arr, completeness, lidarr, mover  # noqa: PLC0415
    arr.invalidate()
    mover._arr_cache.clear()  # new address or API key: ask again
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
        web = (data.get("web_url") if data.get("web_url") is not None else (cur or {}).get("web_url") or "").strip().rstrip("/")
        if web:
            if not web.startswith(("http://", "https://")):
                raise ValueError("Adresse im Browser muss mit http:// oder https:// beginnen")
            entry["web_url"] = web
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
        n = len(items) if isinstance(items, list) else len((items or {}).get("items") or (items or {}).get("results") or [])
        return {"ok": True, "version": version, "count": n, "unit": spec["list"][1]}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": "API-Key falsch – der Dienst lehnt ihn ab (HTTP %d)" % e.code if e.code in (401, 403) else f"HTTP {e.code}"}
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"ok": False, "error": f"nicht erreichbar ({e})"}


# ---------------------------------------------------------------- finding services in the LAN

# besides the default ports: what Docker setups often publish instead (second instance, 4K, Anime)
EXTRA_PORTS = (8990, 7879, 8687, 6970)
_APP_RE = re.compile(r"window\.(Sonarr|Radarr|Lidarr|Whisparr|Listenarr)\b|<title[^>]*>\s*([^<]{1,80}?)\s*</title>", re.IGNORECASE)  # Seerr (Next.js): <title data-next-head="">


def _identify(url: str, timeout: float = 4) -> dict | None:
    """What answers at url? The start/login page of Sonarr & co. names the app (window.Radarr = {…}) and the
    instance (<title>Radarr 4K</title>). Nothing else is reported - port 5000 is often a NAS web interface."""
    try:
        req = urllib.request.Request(url + "/", headers={"User-Agent": "Laterna"})
        with urllib.request.urlopen(req, timeout=timeout) as r:  # noqa: S310 - LAN scan, http only
            body = r.read(65536).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            body = e.read(65536).decode("utf-8", "replace")
        except OSError:
            return None
    except (urllib.error.URLError, OSError, ValueError):
        return None
    kind, title = None, ""
    for m in _APP_RE.finditer(body):
        if m.group(1) and not kind:
            kind = m.group(1).lower()
        elif m.group(2) and not title:
            title = m.group(2).strip()
    title = re.sub(r"^(Login|Anmelden|Sign in)\s*[-–|]\s*", "", title, flags=re.IGNORECASE).split(" - ")[0].strip()
    if not kind:  # no window.X marker: the page title alone must name the app
        kind = next((t for t in TYPES if t in title.lower()), None)
    if kind not in TYPES:
        return None
    return {"type": kind, "label": TYPES[kind]["label"], "title": title or TYPES[kind]["label"], "url": url}


def _hosts_of_services() -> list[str]:
    out = []
    for s in all_():
        h = urllib.parse.urlparse(s.get("url") or "").hostname
        if h:
            out.append(h)
    return out


def scan_subnets(client_ip: str | None = None) -> list[str]:
    """Networks to search: those of the shares and the browser (as the share browser does) and of the
    services already entered."""
    from . import shares  # noqa: PLC0415
    nets = shares.candidate_subnets(client_ip)
    for h in _hosts_of_services():
        try:
            addr = ipaddress.ip_address(socket.gethostbyname(h))
        except (OSError, ValueError):
            continue
        if addr.version == 4 and addr.is_private and not addr.is_loopback:
            nets.append(str(ipaddress.ip_network(f"{addr}/24", strict=False)))
    return list(dict.fromkeys(nets))


async def discover(subnets: list[str], kind: str | None = None, timeout: float = 0.6) -> list[dict]:
    """Sonarr, Radarr, Lidarr, Whisparr, Listenarr, Seerr in the given networks: open default ports (and a few common
    alternatives, and the ports of the services already entered), then the page that answers there names the app.
    kind: only that type. Already entered ones carry known=True."""
    ports = {v["port"] for k, v in TYPES.items() if not kind or k == kind}
    extra = set(EXTRA_PORTS)  # only on hosts already known (services, shares): a whole network times 9 ports takes long
    for s in all_():
        p = urllib.parse.urlparse(s.get("url") or "")
        if p.port and (not kind or s["type"] == kind):
            extra.add(p.port)
    from . import shares  # noqa: PLC0415
    prio: list[str] = []
    for h in _hosts_of_services() + shares.known_hosts():
        try:
            prio.append(socket.gethostbyname(h))
        except OSError:
            pass
    prio = list(dict.fromkeys(prio))
    blocks: list[list[str]] = [prio] if prio else []
    seen = set(prio)
    for n in subnets:
        try:
            net = ipaddress.ip_network(n, strict=False)
        except ValueError:
            continue
        if net.num_addresses > 1024:
            log.warning("Dienste-Suche: %s zu groß, übersprungen", n)
            continue
        # in /24 blocks one after the other: a thousand addresses at once overflow the ARP table of the host,
        # then even the answers of the hosts that are there get lost
        for sub in (net.subnets(new_prefix=24) if net.prefixlen < 24 else [net]):
            hosts = [str(h) for h in sub.hosts() if str(h) not in seen]
            seen.update(hosts)
            if hosts:
                blocks.append(hosts)
    sem = asyncio.Semaphore(256)

    async def probe(ip: str, port: int, wait: float) -> tuple[str, int] | None:
        async with sem:
            try:
                _, w = await asyncio.wait_for(asyncio.open_connection(ip, port), wait)
                w.close()
                return ip, port
            except (OSError, asyncio.TimeoutError):
                return None
    loop = asyncio.get_running_loop()
    found: list[dict | None] = []
    for i, hosts in enumerate(blocks):
        is_prio = bool(prio) and i == 0
        jobs = [probe(ip, p, 2.0 if is_prio else timeout) for ip in hosts for p in sorted(ports | (extra if is_prio else set()))]
        open_ = [x for x in await asyncio.gather(*jobs) if x]
        # ask the pages right away: after the next block the ARP table is full of dead addresses again
        found += await asyncio.gather(*(loop.run_in_executor(None, _identify, f"http://{ip}:{port}") for ip, port in open_))
    known: dict[str, dict] = {}
    for s in all_():  # entered by name or by address: both count as known
        p = urllib.parse.urlparse(s.get("url") or "")
        known[(s.get("url") or "").rstrip("/").lower()] = s
        try:
            known[f"http://{socket.gethostbyname(p.hostname)}:{p.port or 80}"] = s
        except (OSError, TypeError, UnicodeError):
            pass
    out = []
    for f in found:
        if not f or (kind and f["type"] != kind):
            continue
        k = known.get(f["url"].lower())
        f["known"] = bool(k)
        f["known_name"] = k.get("name") if k else None
        out.append(f)
    out.sort(key=lambda f: (list(TYPES).index(f["type"]), f["url"]))
    return out
