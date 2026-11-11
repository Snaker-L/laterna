"""Artist pictures from Lidarr. Lidarr downloads artist poster/fanart into its own cache but never writes them into the
artist folders, so artists added through Lidarr would stay without a picture. The music scanner asks here for artists
that have no local folder.jpg/fanart.jpg. Settings: lidarr_url (e.g. http://192.168.1.10:8686), lidarr_api_key."""
import json
import logging
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

from . import db

log = logging.getLogger("laterna.lidarr")
KINDS = {"poster": "poster", "backdrop": "fanart"}  # Laterna image kind -> Lidarr cover type
_cache: dict = {"at": 0.0, "artists": None}
CACHE_SECONDS = 600


def settings() -> tuple[str, str]:
    """The first Lidarr of the service list."""
    from . import services  # noqa: PLC0415
    return services.first("lidarr")


def configured() -> bool:
    return all(settings())


def _get(path: str, timeout: int = 20, url: str | None = None, key: str | None = None) -> bytes:
    if url is None or key is None:
        url, key = settings()
    req = urllib.request.Request(url + path, headers={"X-Api-Key": key, "User-Agent": "Laterna"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def _norm(name: str) -> str:
    """'Die Ärzte' == 'die arzte' == 'Die Ärzte ' (Lidarr's cleanName drops accents the same way)."""
    s = unicodedata.normalize("NFKD", name or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def artists(force: bool = False) -> list[dict]:
    if not force and _cache["artists"] is not None and time.time() - _cache["at"] < CACHE_SECONDS:
        return _cache["artists"]
    try:
        data = json.loads(_get("/api/v1/artist"))
    except (urllib.error.URLError, OSError, ValueError) as e:
        log.warning("Lidarr nicht erreichbar: %s", e)
        data = []
    _cache.update(at=time.time(), artists=data)
    return data


def find_artist(name: str, mbid: str | None = None) -> dict | None:
    if not configured():
        return None
    want = _norm(name)
    for a in artists():
        if (mbid and a.get("foreignArtistId") == mbid) or _norm(a.get("artistName", "")) == want:
            return a
    return None


def artist_images(name: str, mbid: str | None = None, kinds: tuple[str, ...] = ("poster", "backdrop")) -> dict[str, bytes]:
    """{laterna_kind: image bytes} for the requested kinds Lidarr has for this artist."""
    a = find_artist(name, mbid)
    if not a:
        return {}
    out = {}
    for kind in kinds:
        cover = next((i for i in a.get("images", []) if i.get("coverType") == KINDS.get(kind)), None)
        if not cover or not cover.get("url"):
            continue
        filename = urllib.parse.urlparse(cover["url"]).path.rsplit("/", 1)[-1]  # exact name incl. '.JPG' case
        try:
            out[kind] = _get(f"/api/v1/mediacover/artist/{a['id']}/{urllib.parse.quote(filename)}", timeout=60)
        except (urllib.error.URLError, OSError) as e:
            log.info("Lidarr-Bild %s für %s nicht abrufbar: %s", kind, name, e)
    return out


def test(url: str | None = None, key: str | None = None) -> dict:
    """For the settings page: can we reach Lidarr? Uses the values typed into the form (not saved yet); an empty key
    means "the saved one", so a stored key never has to be sent back to the browser."""
    saved_url, saved_key = settings()
    url = (url if url is not None else saved_url).strip().rstrip("/")
    key = (key or saved_key).strip()
    if not url or not key:
        return {"ok": False, "error": "Adresse und API-Key eintragen"}
    if not url.startswith(("http://", "https://")):
        return {"ok": False, "error": "Adresse muss mit http:// oder https:// beginnen"}
    try:
        st = json.loads(_get("/api/v1/system/status", timeout=10, url=url, key=key))
        n = len(json.loads(_get("/api/v1/artist", timeout=20, url=url, key=key)))
        return {"ok": True, "version": st.get("version"), "artists": n}
    except urllib.error.HTTPError as e:
        return {"ok": False, "error": "API-Key falsch" if e.code == 401 else f"HTTP {e.code}"}
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {"ok": False, "error": f"nicht erreichbar ({e})"}
