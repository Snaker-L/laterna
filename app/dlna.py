"""DLNA / UPnP MediaServer: smart TVs, receivers and players in the home network find Laterna without an app.

SSDP (multicast 239.255.255.250:1900) announces the server; the TV fetches /dlna/description.xml, browses via
ContentDirectory (SOAP, DIDL-Lite) and streams the original files from /dlna/media/<id> (no transcoding: the TV
decides what it can play). DLNA has no login - only libraries enabled in Einstellungen › DLNA are offered and only
clients from private networks are answered. Needs the container in the host network (multicast)."""
import email.utils
import logging
import random
import socket
import struct
import threading
import time
import uuid as uuidlib

from . import __version__, config, db, serverconf

log = logging.getLogger("laterna.dlna")
SSDP_ADDR, SSDP_PORT = "239.255.255.250", 1900
DEVICE = "urn:schemas-upnp-org:device:MediaServer:1"
CDS = "urn:schemas-upnp-org:service:ContentDirectory:1"
CMS = "urn:schemas-upnp-org:service:ConnectionManager:1"
MAX_AGE = 1800

_state = {"running": False, "ip": None, "error": None, "clients": {}, "started": None}
_stop = threading.Event()
_threads: list[threading.Thread] = []


def device_uuid() -> str:
    u = db.get_setting("dlna_uuid")
    if not u:
        u = str(uuidlib.uuid4())
        db.set_setting("dlna_uuid", u)
    return u


def friendly_name() -> str:
    return (serverconf.get("dlna_name") or db.get_setting("server_name") or "Laterna").strip()


def lan_ip() -> str:
    import os
    forced = os.environ.get("LATERNA_DLNA_IP")
    if forced:
        return forced
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 80))  # no packet is sent; picks the interface of the default route
        return s.getsockname()[0]
    finally:
        s.close()


def base_url() -> str:
    return f"http://{_state['ip'] or lan_ip()}:{config.PORT}"


def note_client(ip: str, what: str) -> None:
    c = _state["clients"].setdefault(ip, {"ip": ip, "first": int(time.time()), "what": set()})
    c["last"] = int(time.time())
    c["what"].add(what)


def status() -> dict:
    clients = sorted(({**c, "what": sorted(c["what"])} for c in _state["clients"].values()), key=lambda c: -c["last"])
    return {"running": _state["running"], "ip": _state["ip"], "port": config.PORT, "error": _state["error"], "uuid": device_uuid(),
            "name": friendly_name(), "clients": clients[:30], "started": _state["started"]}


# ---------------------------------------------------------------- SSDP

def _targets(u: str) -> list[tuple[str, str]]:
    """(NT/ST, USN) pairs this device answers for."""
    return [("upnp:rootdevice", f"uuid:{u}::upnp:rootdevice"), (f"uuid:{u}", f"uuid:{u}"), (DEVICE, f"uuid:{u}::{DEVICE}"),
            (CDS, f"uuid:{u}::{CDS}"), (CMS, f"uuid:{u}::{CMS}")]


def _server_header() -> str:
    return f"Linux/1.0 UPnP/1.0 DLNADOC/1.50 Laterna/{__version__}"


def _notify(kind: str) -> None:
    u = device_uuid()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 4)
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(_state["ip"]))
        for nt, usn in _targets(u):
            lines = ["NOTIFY * HTTP/1.1", f"HOST: {SSDP_ADDR}:{SSDP_PORT}", f"NT: {nt}", f"NTS: ssdp:{kind}", f"USN: {usn}"]
            if kind == "alive":
                lines += [f"CACHE-CONTROL: max-age={MAX_AGE}", f"LOCATION: {base_url()}/dlna/description.xml", f"SERVER: {_server_header()}"]
            s.sendto(("\r\n".join(lines) + "\r\n\r\n").encode(), (SSDP_ADDR, SSDP_PORT))
    except OSError as e:
        log.warning("SSDP NOTIFY fehlgeschlagen: %s", e)
    finally:
        s.close()


def _listen() -> None:
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    if hasattr(socket, "SO_REUSEPORT"):
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
    sock.bind(("", SSDP_PORT))
    mreq = struct.pack("4s4s", socket.inet_aton(SSDP_ADDR), socket.inet_aton(_state["ip"]))
    sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
    sock.settimeout(1.0)
    u = device_uuid()
    log.info("DLNA: SSDP aktiv auf %s, Gerät „%s“ (uuid:%s)", _state["ip"], friendly_name(), u)
    try:
        while not _stop.is_set():
            try:
                data, addr = sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break
            text = data.decode(errors="replace")
            if not text.startswith("M-SEARCH"):
                continue
            headers = {k.strip().upper(): v.strip() for k, _, v in (l.partition(":") for l in text.split("\r\n")[1:]) if k}
            if headers.get("MAN", "").strip('"') != "ssdp:discover":
                continue
            st = headers.get("ST", "")
            from .main import is_local_address
            if not is_local_address(addr[0]):
                continue
            note_client(addr[0], "Suche (SSDP)")
            answers = [(nt, usn) for nt, usn in _targets(u) if st in ("ssdp:all", nt)]
            if not answers:
                continue
            try:
                mx = max(0, min(5, int(headers.get("MX", "1"))))
            except ValueError:
                mx = 1
            threading.Timer(random.uniform(0, max(0.1, mx * 0.5)), _reply, args=(sock, addr, answers)).start()
    finally:
        try:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_DROP_MEMBERSHIP, mreq)
        except OSError:
            pass
        sock.close()


def _reply(sock: socket.socket, addr, answers) -> None:
    for st, usn in answers:
        msg = "\r\n".join(["HTTP/1.1 200 OK", f"CACHE-CONTROL: max-age={MAX_AGE}", f"DATE: {email.utils.formatdate(usegmt=True)}", "EXT:",
                           f"LOCATION: {base_url()}/dlna/description.xml", f"SERVER: {_server_header()}", f"ST: {st}", f"USN: {usn}",
                           "Content-Length: 0"]) + "\r\n\r\n"
        try:
            sock.sendto(msg.encode(), addr)
        except OSError:
            pass


def _announcer() -> None:
    _notify("alive")
    while not _stop.wait(120):  # well below max-age; TVs that missed one find us on the next round
        _notify("alive")


def start() -> None:
    if _state["running"] or not serverconf.get("dlna_enabled"):
        return
    try:
        _state["ip"] = lan_ip()
    except OSError as e:
        _state["error"] = f"Keine Netzwerkadresse: {e}"
        return
    if _state["ip"].startswith("172.") and not _state["ip"].startswith(("172.16.", "172.31.")):
        log.warning("DLNA: Adresse %s sieht nach einem Docker-Netz aus – der Container braucht network_mode: host", _state["ip"])
    _stop.clear()
    try:
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if hasattr(socket, "SO_REUSEPORT"):
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        probe.bind(("", SSDP_PORT))
        probe.close()
    except OSError as e:
        _state["error"] = f"UDP-Port 1900 nicht verfügbar: {e}"
        log.warning("DLNA: %s", _state["error"])
        return
    _state.update({"running": True, "error": None, "started": int(time.time())})
    _threads[:] = [threading.Thread(target=_listen, daemon=True, name="laterna-ssdp"),
                   threading.Thread(target=_announcer, daemon=True, name="laterna-ssdp-notify")]
    for t in _threads:
        t.start()


def stop() -> None:
    if not _state["running"]:
        return
    _notify("byebye")
    _stop.set()
    for t in _threads:
        t.join(timeout=3)
    _state["running"] = False


def reconfigure() -> None:
    """Called after the settings were saved."""
    stop()
    start()


# ---------------------------------------------------------------- content

VIDEO_MIME = {".mkv": "video/x-matroska", ".mp4": "video/mp4", ".m4v": "video/mp4", ".avi": "video/x-msvideo", ".ts": "video/mp2t",
              ".m2ts": "video/mp2t", ".mov": "video/quicktime", ".wmv": "video/x-ms-wmv", ".mpg": "video/mpeg", ".mpeg": "video/mpeg",
              ".webm": "video/webm", ".flv": "video/x-flv", ".vob": "video/mpeg", ".3gp": "video/3gpp", ".divx": "video/x-msvideo",
              ".ogv": "video/ogg", ".iso": "application/octet-stream"}
AUDIO_MIME = {".mp3": "audio/mpeg", ".flac": "audio/flac", ".m4a": "audio/mp4", ".m4b": "audio/mp4", ".aac": "audio/aac", ".ogg": "audio/ogg",
              ".oga": "audio/ogg", ".opus": "audio/ogg", ".wav": "audio/wav", ".wma": "audio/x-ms-wma", ".aiff": "audio/aiff", ".aif": "audio/aiff"}
IMAGE_MIME = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp"}
DLNA_FLAGS = "DLNA.ORG_OP=01;DLNA.ORG_CI=0;DLNA.ORG_FLAGS=01700000000000000000000000000000"


def mime_of(path: str) -> str:
    ext = "." + path.rsplit(".", 1)[-1].lower() if "." in path else ""
    return VIDEO_MIME.get(ext) or AUDIO_MIME.get(ext) or IMAGE_MIME.get(ext) or "application/octet-stream"


def library_ids() -> list[int]:
    raw = serverconf.get("dlna_libraries") or ""
    ids = [int(x) for x in raw.split(",") if x.strip().isdigit()]
    from . import scanner
    libs = db.q("SELECT * FROM libraries ORDER BY COALESCE(position, 1000000), name")
    if not ids:  # default: everything that is not hidden
        return [l["id"] for l in libs if scanner.library_options(l)["visibility"] != "hidden"]
    return [l["id"] for l in libs if l["id"] in ids]


def _age() -> tuple[str, tuple]:
    from .api.routes import age_sql
    v = serverconf.get("dlna_max_age")
    return age_sql(int(v) if str(v).strip() != "" and int(v) >= 0 else None, False)


def item_allowed(item: dict) -> bool:
    if item["library_id"] not in library_ids():
        return False
    from .api.routes import age_allowed
    v = serverconf.get("dlna_max_age")
    fake_user = {"is_admin": False, "max_age": int(v) if str(v).strip() != "" and int(v) >= 0 else None, "block_unrated": 0}
    return age_allowed(fake_user, item)


def update_id() -> int:
    r = db.q1("SELECT MAX(last_scan) AS t FROM libraries")
    return int((r or {}).get("t") or 1) % 2_000_000_000


def _xml(s) -> str:
    from xml.sax.saxutils import escape
    return escape(str(s if s is not None else ""), {'"': "&quot;"})


def _dur(sec) -> str:
    sec = float(sec or 0)
    return f"{int(sec // 3600)}:{int(sec % 3600 // 60):02d}:{sec % 60:06.3f}"


CHILD_ORDER = {"show": "season_number, sort_title", "season": "episode_number, sort_title", "artist": "year DESC, sort_title",
               "album": "IFNULL(season_number,1), IFNULL(episode_number,9999), sort_title", "folder": "CASE WHEN path IS NULL OR type='folder' THEN 0 ELSE 1 END, sort_title"}
TOP_TYPE = {"movie": "movie", "tv": "show", "music": "artist"}


def _children_query(object_id: str) -> tuple[str, tuple, str] | None:
    """(where, params, order) for the children of an object; None if unknown."""
    a_clause, a_params = _age()
    if object_id.startswith("L") and object_id[1:].isdigit():
        lib = db.q1("SELECT * FROM libraries WHERE id = ?", (int(object_id[1:]),))
        if not lib or lib["id"] not in library_ids():
            return None
        if lib["type"] in TOP_TYPE:
            return f"library_id = ? AND type = ? AND missing = 0{a_clause}", (lib["id"], TOP_TYPE[lib["type"]], *a_params), "sort_title"
        return f"library_id = ? AND parent_id IS NULL AND missing = 0{a_clause}", (lib["id"], *a_params), CHILD_ORDER["folder"]
    if object_id.startswith("I") and object_id[1:].isdigit():
        it = db.q1("SELECT * FROM items WHERE id = ?", (int(object_id[1:]),))
        if not it or not item_allowed(it):
            return None
        return f"parent_id = ? AND missing = 0{a_clause}", (it["id"], *a_params), CHILD_ORDER.get(it["type"], "sort_title")
    return None


def _thumb_url(item: dict) -> str:
    return f"{base_url()}/dlna/thumb/{item['id']}.jpg"


def _didl_container(obj_id: str, parent_id: str, title: str, upnp_class: str, count: int, art: str | None = None) -> str:
    return (f'<container id="{_xml(obj_id)}" parentID="{_xml(parent_id)}" restricted="1" searchable="0" childCount="{count}">'
            f"<dc:title>{_xml(title)}</dc:title><upnp:class>{upnp_class}</upnp:class>"
            + (f'<upnp:albumArtURI dlna:profileID="JPEG_TN">{_xml(art)}</upnp:albumArtURI>' if art else "") + "</container>")


def _didl_item(it: dict, parent_id: str) -> str:
    from pathlib import Path
    if it["type"] in ("show", "season", "artist", "album", "folder"):
        n = db.q1("SELECT COUNT(*) AS c FROM items WHERE parent_id = ? AND missing = 0", (it["id"],))["c"]
        cls = {"artist": "object.container.person.musicArtist", "album": "object.container.album.musicAlbum",
               "show": "object.container.storageFolder", "season": "object.container.storageFolder"}.get(it["type"], "object.container.storageFolder")
        return _didl_container(f"I{it['id']}", parent_id, it["title"], cls, n, None if it["type"] == "folder" else _thumb_url(it))
    path = it["path"] or ""
    mime = mime_of(path)
    title = it["title"]
    if it["type"] == "episode":
        title = f"S{(it['season_number'] or 0):02d}E{(it['episode_number'] or 0):02d} – {title}"
    elif it["type"] == "movie" and it.get("year"):
        title = f"{title} ({it['year']})"
    cls = {"movie": "object.item.videoItem.movie", "episode": "object.item.videoItem", "video": "object.item.videoItem",
           "track": "object.item.audioItem.musicTrack", "photo": "object.item.imageItem.photo"}.get(it["type"], "object.item")
    attrs = [f'protocolInfo="http-get:*:{mime}:{DLNA_FLAGS}"', f'size="{it["size"] or 0}"']
    if it.get("duration"):
        attrs.append(f'duration="{_dur(it["duration"])}"')
    if it.get("width") and it.get("height"):
        attrs.append(f'resolution="{it["width"]}x{it["height"]}"')
    if it.get("bitrate"):
        attrs.append(f'bitrate="{int(it["bitrate"]) // 8}"')
    url = f"{base_url()}/dlna/media/{it['id']}{Path(path).suffix.lower()}"
    extra = ""
    if it["type"] == "track":
        album = db.q1("SELECT id, title, parent_id FROM items WHERE id = ?", (it["parent_id"],)) if it["parent_id"] else None
        artist = db.q1("SELECT title FROM items WHERE id = ?", (album["parent_id"],)) if album and album["parent_id"] else None
        extra += (f"<upnp:album>{_xml(album['title'])}</upnp:album>" if album else "") + (f"<upnp:artist>{_xml(artist['title'])}</upnp:artist><dc:creator>{_xml(artist['title'])}</dc:creator>" if artist else "")
        if it.get("episode_number"):
            extra += f"<upnp:originalTrackNumber>{it['episode_number']}</upnp:originalTrackNumber>"
        if album:
            extra += f'<upnp:albumArtURI dlna:profileID="JPEG_TN">{_xml(_thumb_url(album))}</upnp:albumArtURI>'
    elif it["type"] != "photo":
        extra += f'<upnp:albumArtURI dlna:profileID="JPEG_TN">{_xml(_thumb_url(it))}</upnp:albumArtURI>'
        if it.get("overview"):
            extra += f"<dc:description>{_xml(it['overview'][:500])}</dc:description>"
    if it.get("year"):
        extra += f"<dc:date>{it['year']}-01-01</dc:date>"
    srt = external_srt(path) if it["type"] in ("movie", "episode", "video") else None
    sub = ""
    if srt:
        surl = f"{base_url()}/dlna/sub/{it['id']}.srt"
        sub = f'<sec:CaptionInfoEx sec:type="srt">{_xml(surl)}</sec:CaptionInfoEx><res protocolInfo="http-get:*:text/srt:*">{_xml(surl)}</res>'
    return (f'<item id="I{it["id"]}" parentID="{_xml(parent_id)}" restricted="1"><dc:title>{_xml(title)}</dc:title><upnp:class>{cls}</upnp:class>{extra}'
            f'<res {" ".join(attrs)}>{_xml(url)}</res>{sub}</item>')


def external_srt(path: str):
    from pathlib import Path
    p = Path(path)
    try:
        for f in sorted(p.parent.iterdir()):
            if f.suffix.lower() == ".srt" and f.stem.startswith(p.stem):
                return f
    except OSError:
        pass
    return None


DIDL_HEAD = ('<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" '
             'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/" xmlns:dlna="urn:schemas-dlna-org:metadata-1-0/" xmlns:sec="http://www.sec.co.kr/">')
COLS = "id, library_id, type, parent_id, title, year, season_number, episode_number, overview, path, size, duration, width, height, bitrate, age_rating"
LIB_CLASS = {"music": "object.container.storageFolder", "photo": "object.container.storageFolder"}


def browse(object_id: str, flag: str, start: int, count: int) -> tuple[str, int, int]:
    """Returns (DIDL-Lite, number returned, total matches)."""
    count = count or 5000
    if flag == "BrowseMetadata":
        if object_id == "0":
            body = _didl_container("0", "-1", friendly_name(), "object.container.storageFolder", len(library_ids()))
        elif object_id.startswith("L") and object_id[1:].isdigit() and int(object_id[1:]) in library_ids():
            lib = db.q1("SELECT * FROM libraries WHERE id = ?", (int(object_id[1:]),))
            q = _children_query(object_id)
            n = db.q1(f"SELECT COUNT(*) AS c FROM items WHERE {q[0]}", q[1])["c"] if q else 0
            body = _didl_container(object_id, "0", lib["name"], LIB_CLASS.get(lib["type"], "object.container.storageFolder"), n)
        elif object_id.startswith("I") and object_id[1:].isdigit():
            it = db.q1(f"SELECT {COLS} FROM items WHERE id = ?", (int(object_id[1:]),))
            if not it or not item_allowed(it):
                return DIDL_HEAD + "</DIDL-Lite>", 0, 0
            parent = f"I{it['parent_id']}" if it["parent_id"] else f"L{it['library_id']}"
            body = _didl_item(it, parent)
        else:
            return DIDL_HEAD + "</DIDL-Lite>", 0, 0
        return DIDL_HEAD + body + "</DIDL-Lite>", 1, 1
    if object_id == "0":
        libs = [db.q1("SELECT * FROM libraries WHERE id = ?", (i,)) for i in library_ids()]
        parts = []
        for lib in libs[start:start + count]:
            q = _children_query(f"L{lib['id']}")
            n = db.q1(f"SELECT COUNT(*) AS c FROM items WHERE {q[0]}", q[1])["c"] if q else 0
            parts.append(_didl_container(f"L{lib['id']}", "0", lib["name"], LIB_CLASS.get(lib["type"], "object.container.storageFolder"), n))
        return DIDL_HEAD + "".join(parts) + "</DIDL-Lite>", len(parts), len(libs)
    q = _children_query(object_id)
    if not q:
        return DIDL_HEAD + "</DIDL-Lite>", 0, 0
    where, params, order = q
    total = db.q1(f"SELECT COUNT(*) AS c FROM items WHERE {where}", params)["c"]
    rows = db.q(f"SELECT {COLS} FROM items WHERE {where} ORDER BY {order} LIMIT ? OFFSET ?", (*params, count, start))
    return DIDL_HEAD + "".join(_didl_item(r, object_id) for r in rows) + "</DIDL-Lite>", len(rows), total
