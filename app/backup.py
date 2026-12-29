"""Sicherung und Wiederherstellung: die ganze Einrichtung in einer Datei - für den Umzug auf ein anderes System oder
nach einem Totalausfall, damit niemand wieder bei null anfängt.

Archiv: ZIP mit manifest.json, laterna.db und files/<ordner>/... aus dem Konfigurationsordner. Mit Passwort wird es
verschlüsselt (AES-256-GCM in Blöcken, Schlüssel per scrypt aus dem Passwort) - ohne Passwort lässt es sich nicht öffnen,
auch nicht teilweise; vertauschte oder abgeschnittene Blöcke fallen auf.

Teile (ankreuzbar):
  settings  Einstellungen & Benutzer   Datenbank ohne Mediathek-Inhalte (Einstellungen, Dienste, Mediatheken, Freigaben,
                                       Benutzer, Profile, Haushalte, Webhooks, Geräte) - danach die Mediatheken neu scannen
  library   Mediathek & Gesehen-Status die übrige Datenbank (Titel, Metadaten, Gesehen, Fortschritt, Merkliste, Bewertungen,
                                       Verlauf, Intro-Marken) - weiter ohne neues Scannen; schließt settings ein
  images    Bilder & Metadaten         Poster, Hintergründe, Episodenbilder (metadata/)
  avatars   Profilbilder               avatars/, avatar-library/
  secrets   Zugangsdaten & Schlüssel   NAS-Passwörter (shares/), E-Mail-Schlüssel (mail/), TV-Signaturschlüssel (tizen/)

Ziele: Ordner (auch eine eingebundene NAS-Freigabe), WebDAV (Nextcloud, ownCloud, Synology, …), S3 (AWS, Backblaze
B2, MinIO, Wasabi, …), OneDrive / Google Drive / Dropbox direkt (Anmeldung per Code, siehe cloud.py), rclone (alle
übrigen Anbieter, die rclone kann) oder direkt herunterladen. Einstellungen in der Einstellung "backup" (JSON), das Passwort in <config>/backup/password."""
import datetime
import hashlib
import hmac
import json
import logging
import os
import re
import shutil
import sqlite3
import struct
import subprocess
import tempfile
import threading
import time
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

from . import __version__, config, db

log = logging.getLogger("laterna.backup")

PREFIX = "laterna-backup-"
EXT = ".laterna"
# im Namen vermerkt, wie die Sicherung entstand (laterna-backup-20261227-020014-auto.laterna) - bleibt so auch auf einem
# anderen System erkennbar; ältere Sicherungen haben keinen Zusatz
KINDS = {"auto": "-auto", "manual": "-manuell"}
MAGIC = b"LATERNA-ENC1\n"
CHUNK = 1024 * 1024
PARTS = {
    "settings": ("Einstellungen & Benutzer (Datenbank)", "Die Datenbank mit Server-Einstellungen, Dienste, Netzwerkfreigaben, Benutzer, Profile, Haushalte, Webhooks, Geräte – und welche Mediatheken es gibt (Name, Art, Ordner). Die Titel darin, Gesehen-Status und Fortschritt sind nur mit „Mediathek & Gesehen-Status“ dabei; ohne das liest Laterna die Mediatheken nach dem Wiederherstellen neu ein"),
    "library": ("Mediathek & Gesehen-Status", "Alle Titel mit Metadaten, Gesehen-Status, Fortschritt, Merkliste, Bewertungen, Verlauf, Intro-Marken, selbst gewählte Standardbilder und die Bildauswahl für „Wechselnde Bilder“ – danach geht es ohne neues Scannen weiter"),
    "images": ("Bilder & Metadaten", "Poster, Hintergründe und Episodenbilder, auch selbst hochgeladene Standardbilder – ohne sie lädt Laterna die Bilder beim nächsten Scan neu"),
    "avatars": ("Profilbilder", "Profilbilder und die eigenen Bilder für alle"),
    "secrets": ("Zugangsdaten & Schlüssel", "Passwörter der Netzwerkfreigaben (NAS), E-Mail-Schlüssel, Signaturschlüssel der Samsung-TV-App"),
}
FILE_PARTS = {"images": ["metadata"], "avatars": ["avatars", "avatar-library"], "secrets": ["shares", "mail", "tizen"]}
# Tabellen mit Inhalten der Mediatheken: ohne "library" werden sie in der Sicherung geleert
MEDIA_TABLES = ("items", "progress", "watchlist", "reports", "playcheck", "plays", "optimized", "ratings", "segments", "fingerprints",
                "offline_inventory", "offline_requests")
TARGETS = ("folder", "webdav", "s3", "cloud", "rclone")
# Geheimnisse eines Ziels: nie an die Oberfläche, leer gelassen = bisheriges behalten
SECRETS = ("password", "secret_key", "rclone_conf", "token", "client_secret")
DEFAULTS = {"auto": True, "every_days": 3, "at": "", "keep": 5, "parts": ["settings", "library", "avatars", "secrets"],
            "target": {"type": "folder", "path": ""}}

_state = {"running": False, "action": "", "step": "", "done": 0, "total": 0, "unit": "", "phase": 0, "phases": 0, "error": "", "result": "", "finished_at": 0}
_lock = threading.Lock()


# ---------------------------------------------------------------- Einstellungen

def _dir() -> Path:
    d = config.CONFIG_DIR / "backup"
    d.mkdir(parents=True, exist_ok=True)
    return d


def settings() -> dict:
    try:
        s = json.loads(db.get_setting("backup") or "{}")
    except ValueError:
        s = {}
    from . import serverconf
    # bis 1.4.17: „Alle 3 Tage Sicherungskopie der Datenbank“ (backup_db/backup_dir/backup_keep) - als Vorgabe übernommen
    out = {**DEFAULTS, "auto": bool(serverconf.get("backup_db")), "keep": int(serverconf.get("backup_keep") or 5), **s}
    out["target"] = {**DEFAULTS["target"], **(s.get("target") or {})}
    if out["target"]["type"] == "folder" and not out["target"].get("path"):
        out["target"]["path"] = serverconf.get("backup_dir")
    out["parts"] = [p for p in out["parts"] if p in PARTS]
    if "library" in out["parts"] and "settings" not in out["parts"]:
        out["parts"].insert(0, "settings")
    return out


def public_settings() -> dict:
    """Für die Oberfläche: Geheimnisse nur als "gesetzt"."""
    s = settings()
    t = dict(s["target"])
    for k in SECRETS:
        if t.get(k):
            t[k] = ""
            t[k + "_set"] = True
    from . import cloud
    return {**s, "target": t, "password_set": bool(password()), "parts_info": {k: {"label": v[0], "hint": v[1]} for k, v in PARTS.items()},
            "rclone": bool(shutil.which("rclone")), "cloud": cloud.available(), "maint_start": _maint_start(), "next_at": next_run(s)}


def _maint_start() -> int:
    from . import serverconf
    return int(serverconf.get("maint_start") or 0)


def next_run(s: dict | None = None, now: float | None = None) -> int:
    """Wann die nächste automatische Sicherung voraussichtlich läuft (Unix-Zeit, 0 = keine). Die Wartung beginnt zur
    vollen Stunde ihres Fensters und sichert als Erstes; mit fester Uhrzeit zu dieser Zeit - jeweils sobald die Tage um sind."""
    s = s or settings()
    if not s["auto"]:
        return 0
    now = now or time.time()
    try:
        last = json.loads(db.get_setting("backup_last") or "{}").get("at", 0)
    except ValueError:
        last = 0
    if s.get("at"):
        h, m = map(int, s["at"].split(":"))
        earliest = max(now, last + s["every_days"] * 86400 - 6 * 3600)
    else:
        h, m = _maint_start(), 0
        earliest = max(now, last + s["every_days"] * 86400 - 3600)
    d = datetime.datetime.fromtimestamp(earliest)
    slot = d.replace(hour=h, minute=m, second=0, microsecond=0)
    if slot.timestamp() < earliest:
        slot += datetime.timedelta(days=1)
    return int(slot.timestamp())


def complete_target(t: dict, cur: dict | None = None) -> dict:
    """Ziel aus der Oberfläche vervollständigen: leer gelassene Geheimnisse aus dem gespeicherten Ziel (gleiche Art),
    eine eben abgeschlossene Cloud-Anmeldung ("login") gegen ihren Schlüssel tauschen."""
    cur = settings()["target"] if cur is None else cur
    t = dict(t)
    same = cur.get("type") == t.get("type") and (t.get("type") != "cloud" or cur.get("provider") == t.get("provider"))
    for k in SECRETS:
        if not t.get(k) and cur.get(k) and same:
            t[k] = cur[k]
        t.pop(k + "_set", None)
    if t.get("type") == "cloud":
        if t.get("login"):
            from . import cloud
            got = cloud.take_login(t["login"])
            if got["provider"] != t.get("provider"):
                raise ValueError("Die Anmeldung gehört zu einem anderen Cloud-Speicher")
            t.update(token=got["token"], account=got["account"])
        elif same and not t.get("account"):
            t["account"] = cur.get("account", "")
    t.pop("login", None)
    return t


def _save_secret(t: dict, key: str, old, new) -> None:
    """Ein Ziel hat einen Schlüssel erneuert (rclone, OneDrive …): im gespeicherten Ziel nachziehen, wenn es dasselbe ist -
    sonst stünde beim nächsten Lauf wieder der alte (irgendwann abgelaufene) da."""
    t[key] = new
    try:
        s = json.loads(db.get_setting("backup") or "{}")
        st = s.get("target") or {}
        if st.get("type") == t.get("type") and st.get(key) == old:
            st[key] = new
            db.set_setting("backup", json.dumps(s))
    except ValueError:
        pass


def save_settings(new: dict) -> dict:
    cur = settings()
    t_new = complete_target(new.get("target") or cur["target"], cur["target"])
    if t_new.get("type") not in TARGETS:
        raise ValueError("Unbekanntes Ziel")
    parts = [p for p in new.get("parts", cur["parts"]) if p in PARTS]
    if not parts:
        raise ValueError("Bitte mindestens einen Teil zum Sichern auswählen")
    if "library" in parts and "settings" not in parts:
        parts.insert(0, "settings")
    out = {"auto": bool(new.get("auto", cur["auto"])), "every_days": max(1, min(90, int(new.get("every_days", cur["every_days"])))),
           "at": _at(new.get("at", cur.get("at", ""))),
           "keep": max(1, min(100, int(new.get("keep", cur["keep"])))), "parts": parts, "target": t_new}
    db.set_setting("backup", json.dumps(out))
    if "new_password" in new:
        set_password(new.get("new_password") or "")
    return public_settings()


def password() -> str:
    f = _dir() / "password"
    try:
        return f.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def set_password(pw: str) -> None:
    f = _dir() / "password"
    if not pw:
        f.unlink(missing_ok=True)
        return
    if len(pw) < 8:
        raise ValueError("Das Passwort muss mindestens 8 Zeichen haben")
    f.write_text(pw, encoding="utf-8")
    try:
        os.chmod(f, 0o600)
    except OSError:
        pass


# ---------------------------------------------------------------- Verschlüsselung (AES-256-GCM, blockweise)

def _key(pw: str, salt: bytes) -> bytes:
    return hashlib.scrypt(pw.encode("utf-8"), salt=salt, n=2 ** 15, r=8, p=1, maxmem=64 * 1024 * 1024, dklen=32)


def encrypt_file(src: Path, dst: Path, pw: str, progress=None) -> None:
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt = os.urandom(16)
    aes = AESGCM(_key(pw, salt))
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        fo.write(MAGIC + salt)
        i, buf = 0, fi.read(CHUNK)
        while True:
            nxt = fi.read(CHUNK)
            last = not nxt
            nonce = os.urandom(12)
            ct = aes.encrypt(nonce, buf, struct.pack(">QB", i, 1 if last else 0))
            fo.write(struct.pack(">I", len(ct)) + nonce + ct)
            if progress:
                progress(min((i + 1) * CHUNK, src.stat().st_size))
            if last:
                break
            buf, i = nxt, i + 1


def is_encrypted(path: Path) -> bool:
    with open(path, "rb") as f:
        return f.read(len(MAGIC)) == MAGIC


def decrypt_file(src: Path, dst: Path, pw: str) -> None:
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        if fi.read(len(MAGIC)) != MAGIC:
            raise ValueError("Keine verschlüsselte Laterna-Sicherung")
        aes = AESGCM(_key(pw, fi.read(16)))
        i, done = 0, False
        while not done:
            head = fi.read(4)
            if len(head) < 4:
                raise ValueError("Die Sicherung ist unvollständig (abgeschnitten)")
            n = struct.unpack(">I", head)[0]
            nonce, ct = fi.read(12), fi.read(n)
            if len(ct) < n:
                raise ValueError("Die Sicherung ist unvollständig (abgeschnitten)")
            for last in (0, 1):
                try:
                    fo.write(aes.decrypt(nonce, ct, struct.pack(">QB", i, last)))
                    done = bool(last)
                    break
                except InvalidTag:
                    if last:
                        raise ValueError("Falsches Passwort oder beschädigte Sicherung") from None
            i += 1


# ---------------------------------------------------------------- Ziele

class _Reader:
    """Datei zum Hochladen, die mitzählt: progress(gesendet, gesamt) nach jedem gelesenen Stück."""

    def __init__(self, f, total: int, progress):
        self.f, self.total, self.progress, self.done = f, total, progress, 0

    def read(self, n: int = -1) -> bytes:
        b = self.f.read(n)
        self.done += len(b)
        if self.progress:
            self.progress(self.done, self.total)
        return b

    def __iter__(self):
        while b := self.read(CHUNK):
            yield b


class Target:
    progress = None  # progress(gesendet, gesamt) beim Hochladen - für den Fortschrittsbalken

    def __init__(self, t: dict):
        self.t = t

    def put(self, local: Path, name: str) -> None: raise NotImplementedError
    def list(self) -> list[dict]: raise NotImplementedError
    def get(self, name: str, local: Path) -> None: raise NotImplementedError
    def delete(self, name: str) -> None: raise NotImplementedError


def kind_of(name: str) -> str:
    """"auto", "manual" oder "" (vor 1.4.32 entstanden, unbekannt) - aus dem Dateinamen."""
    return next((k for k, s in KINDS.items() if name.endswith(s + EXT)), "")


def _ours(name: str) -> bool:
    return name.startswith(PREFIX) and name.endswith(EXT) and "/" not in name and ".." not in name


class FolderTarget(Target):
    def _p(self) -> Path:
        p = Path((self.t.get("path") or "").strip())
        if not str(p) or not p.is_absolute():
            raise ValueError("Bitte einen Ordner (vollständiger Pfad) angeben")
        return p

    def put(self, local, name):
        d = self._p()
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / (name + ".part")
        size = local.stat().st_size
        with open(local, "rb") as fi, open(tmp, "wb") as fo:
            for b in _Reader(fi, size, self.progress):
                fo.write(b)
        os.replace(tmp, d / name)

    def list(self):
        d = self._p()
        if not d.exists():
            return []
        return [{"name": f.name, "size": f.stat().st_size, "mtime": int(f.stat().st_mtime)} for f in d.iterdir() if f.is_file() and _ours(f.name)]

    def get(self, name, local):
        shutil.copyfile(self._p() / name, local)

    def delete(self, name):
        (self._p() / name).unlink(missing_ok=True)


class WebDavTarget(Target):
    def _url(self, name: str = "") -> str:
        base = (self.t.get("url") or "").strip()
        if not re.match(r"^https?://", base):
            raise ValueError("Bitte die WebDAV-Adresse angeben (https://…)")
        return base.rstrip("/") + "/" + urllib.parse.quote(name)

    def _client(self):
        import httpx
        return httpx.Client(auth=(self.t.get("user") or "", self.t.get("password") or ""), timeout=httpx.Timeout(60, read=600), follow_redirects=True)

    @staticmethod
    def _check(r, what):
        if r.status_code == 401:
            raise ValueError("WebDAV: Benutzer oder Passwort falsch")
        if r.status_code >= 400:
            raise ValueError(f"WebDAV: {what} fehlgeschlagen (HTTP {r.status_code})")

    def put(self, local, name):
        with self._client() as c:
            r = c.request("PROPFIND", self._url(), headers={"Depth": "0"})
            if r.status_code == 404:
                self._check(c.request("MKCOL", self._url()), "Ordner anlegen")
            with open(local, "rb") as f:
                self._check(c.put(self._url(name), content=_Reader(f, local.stat().st_size, self.progress), headers={"Content-Length": str(local.stat().st_size)}), "Hochladen")

    def list(self):
        with self._client() as c:
            r = c.request("PROPFIND", self._url(), headers={"Depth": "1"})
            if r.status_code == 404:
                return []
            self._check(r, "Auflisten")
        out = []
        ns = {"d": "DAV:"}
        for resp in ET.fromstring(r.content).findall("d:response", ns):
            name = urllib.parse.unquote((resp.findtext("d:href", "", ns) or "").rstrip("/").rsplit("/", 1)[-1])
            if not _ours(name):
                continue
            size = resp.findtext(".//d:getcontentlength", "0", ns)
            mod = resp.findtext(".//d:getlastmodified", "", ns)
            try:
                mt = int(datetime.datetime.strptime(mod, "%a, %d %b %Y %H:%M:%S %Z").replace(tzinfo=datetime.timezone.utc).timestamp())
            except ValueError:
                mt = 0
            out.append({"name": name, "size": int(size or 0), "mtime": mt})
        return out

    def get(self, name, local):
        with self._client() as c, c.stream("GET", self._url(name)) as r:
            self._check(r, "Herunterladen")
            with open(local, "wb") as f:
                for b in r.iter_bytes(CHUNK):
                    f.write(b)

    def delete(self, name):
        with self._client() as c:
            r = c.delete(self._url(name))
            if r.status_code not in (404,):
                self._check(r, "Löschen")


class S3Target(Target):
    """S3 mit Signatur V4 (pfadbasiert: <endpoint>/<bucket>/<key>) - AWS, Backblaze B2, MinIO, Wasabi, Cloudflare R2 …"""

    def _cfg(self):
        ep = (self.t.get("endpoint") or "").strip().rstrip("/")
        if not re.match(r"^https?://", ep):
            raise ValueError("Bitte den S3-Endpunkt angeben (z. B. https://s3.eu-central-1.amazonaws.com)")
        if not self.t.get("bucket") or not self.t.get("access_key") or not self.t.get("secret_key"):
            raise ValueError("Bitte Bucket, Access Key und Secret Key angeben")
        return ep, self.t["bucket"].strip(), (self.t.get("prefix") or "").strip().strip("/"), (self.t.get("region") or "us-east-1").strip()

    def _key(self, name: str) -> str:
        prefix = self._cfg()[2]
        return f"{prefix}/{name}" if prefix else name

    def _req(self, method: str, key: str = "", query: dict | None = None, body=None, length: int | None = None, stream: bool = False):
        import httpx
        ep, bucket, _, region = self._cfg()
        host = urllib.parse.urlparse(ep).netloc
        path = "/" + urllib.parse.quote(bucket) + ("/" + urllib.parse.quote(key, safe="/~") if key else "")
        q = "&".join(f"{urllib.parse.quote(k, safe='~')}={urllib.parse.quote(str(v), safe='~')}" for k, v in sorted((query or {}).items()))
        now = datetime.datetime.now(datetime.timezone.utc)
        amz, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
        payload = "UNSIGNED-PAYLOAD" if body is not None else hashlib.sha256(b"").hexdigest()
        headers = {"host": host, "x-amz-content-sha256": payload, "x-amz-date": amz}
        if length is not None:
            headers["content-length"] = str(length)
        signed = ";".join(sorted(headers))
        canon = "\n".join([method, path, q, "".join(f"{k}:{headers[k]}\n" for k in sorted(headers)), signed, payload])
        scope = f"{day}/{region}/s3/aws4_request"
        sts = "\n".join(["AWS4-HMAC-SHA256", amz, scope, hashlib.sha256(canon.encode()).hexdigest()])
        k = ("AWS4" + self.t["secret_key"]).encode()
        for part in (day, region, "s3", "aws4_request"):
            k = hmac.new(k, part.encode(), hashlib.sha256).digest()
        sig = hmac.new(k, sts.encode(), hashlib.sha256).hexdigest()
        headers["authorization"] = f"AWS4-HMAC-SHA256 Credential={self.t['access_key']}/{scope}, SignedHeaders={signed}, Signature={sig}"
        url = ep + path + (f"?{q}" if q else "")
        c = httpx.Client(timeout=httpx.Timeout(60, read=600))
        if stream:
            return c, c.stream(method, url, headers=headers)
        with c:
            r = c.request(method, url, headers=headers, content=body)
        if r.status_code == 403:
            raise ValueError("S3: Zugriff verweigert (Access Key, Secret Key oder Region falsch?)")
        if r.status_code >= 400 and not (method == "DELETE" and r.status_code == 404):
            raise ValueError(f"S3: {method} fehlgeschlagen (HTTP {r.status_code}) {r.text[:200]}")
        return r

    def put(self, local, name):
        if local.stat().st_size > 5 * 1024 ** 3:
            raise ValueError("S3: Sicherungen über 5 GB werden nicht unterstützt – „Bilder & Metadaten“ abwählen")
        with open(local, "rb") as f:
            self._req("PUT", self._key(name), body=_Reader(f, local.stat().st_size, self.progress), length=local.stat().st_size)

    def list(self):
        prefix = self._cfg()[2]
        r = self._req("GET", "", {"list-type": "2", "prefix": (prefix + "/" if prefix else "") + PREFIX})
        root = ET.fromstring(r.content)
        ns = {"s": root.tag.split("}")[0].strip("{")} if root.tag.startswith("{") else {}
        out = []
        for c in root.findall("s:Contents" if ns else "Contents", ns):
            key = c.findtext("s:Key" if ns else "Key", "", ns)
            name = key.rsplit("/", 1)[-1]
            if not _ours(name):
                continue
            mod = c.findtext("s:LastModified" if ns else "LastModified", "", ns)
            try:
                mt = int(datetime.datetime.fromisoformat(mod.replace("Z", "+00:00")).timestamp())
            except ValueError:
                mt = 0
            out.append({"name": name, "size": int(c.findtext("s:Size" if ns else "Size", "0", ns) or 0), "mtime": mt})
        return out

    def get(self, name, local):
        client, ctx = self._req("GET", self._key(name), stream=True)
        with client, ctx as r:
            if r.status_code >= 400:
                raise ValueError(f"S3: Herunterladen fehlgeschlagen (HTTP {r.status_code})")
            with open(local, "wb") as f:
                for b in r.iter_bytes(CHUNK):
                    f.write(b)

    def delete(self, name):
        self._req("DELETE", self._key(name))


class RcloneTarget(Target):
    """rclone: OneDrive, Google Drive, Dropbox, pCloud, Mega, … Die Konfiguration (ein Abschnitt aus rclone.conf, z. B. nach
    „rclone config“ auf dem PC) wird eingefügt; Laterna schreibt sie nach <config>/backup/rclone.conf."""

    def _remote(self) -> str:
        r = (self.t.get("remote") or "").strip()
        if ":" not in r:
            raise ValueError("Bitte das Ziel als <name>:<ordner> angeben, z. B. onedrive:Laterna")
        return r.rstrip("/")

    def _run(self, *args, timeout=3600) -> str:
        if not shutil.which("rclone"):
            raise ValueError("rclone fehlt noch – bitte den Laterna-Container aktualisieren (rclone ist darin enthalten)")
        conf = _dir() / "rclone.conf"
        text = (self.t.get("rclone_conf") or "").strip()
        if text:
            conf.write_text(text + "\n", encoding="utf-8")
            try:
                os.chmod(conf, 0o600)
            except OSError:
                pass
        r = subprocess.run(["rclone", "--config", str(conf), *args], capture_output=True, text=True, timeout=timeout)
        # rclone erneuert Anmelde-Schlüssel und schreibt sie in die Datei - übernehmen
        try:
            now = conf.read_text(encoding="utf-8").strip()
            if text and now and now != text:
                _save_secret(self.t, "rclone_conf", self.t.get("rclone_conf"), now)
        except OSError:
            pass
        if r.returncode != 0:
            raise ValueError("rclone: " + ((r.stderr or "").strip().splitlines() or [f"Fehler {r.returncode}"])[-1][:300])
        return r.stdout

    def put(self, local, name):
        self._run("copyto", str(local), f"{self._remote()}/{name}")

    def list(self):
        try:
            data = json.loads(self._run("lsjson", self._remote(), timeout=120) or "[]")
        except ValueError as e:
            if "directory not found" in str(e).lower():
                return []
            raise
        out = []
        for x in data:
            if not x.get("IsDir") and _ours(x.get("Name", "")):
                try:
                    mt = int(datetime.datetime.strptime(x.get("ModTime", "")[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=datetime.timezone.utc).timestamp())
                except ValueError:
                    mt = 0
                out.append({"name": x["Name"], "size": int(x.get("Size") or 0), "mtime": mt})
        return out

    def get(self, name, local):
        self._run("copyto", f"{self._remote()}/{name}", str(local))

    def delete(self, name):
        self._run("deletefile", f"{self._remote()}/{name}", timeout=120)


def target(t: dict | None = None) -> Target:
    t = t or settings()["target"]
    if t.get("type") == "cloud":
        from . import cloud
        return cloud.CloudTarget(t, save_token=lambda tt, old, new: _save_secret(tt, "token", old, new))
    return {"folder": FolderTarget, "webdav": WebDavTarget, "s3": S3Target, "rclone": RcloneTarget}.get(t.get("type"), FolderTarget)(t)


def test_target(t: dict) -> str:
    """Ziel prüfen: Testdatei schreiben, auflisten, löschen. Gibt eine Meldung zurück, wirft ValueError (deutsch)."""
    tg = target(complete_target(t))
    name = f"{PREFIX}test-{int(time.time())}{EXT}"
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / name
        p.write_bytes(b"laterna")
        try:
            tg.put(p, name)
        except (OSError, ValueError) as e:
            raise ValueError(f"Schreiben nicht möglich: {getattr(e, 'strerror', None) or e}") from None
    found = [x for x in tg.list() if x["name"] != name]
    tg.delete(name)
    return f"Verbindung in Ordnung – {len(found)} Sicherung{'en' if len(found) != 1 else ''} vorhanden"


# ---------------------------------------------------------------- Sichern

def _free_gb(p: Path) -> float:
    try:
        return shutil.disk_usage(p).free / 2 ** 30
    except OSError:
        return 0.0


def _work_dir() -> Path:
    d = _dir() / "work"
    d.mkdir(parents=True, exist_ok=True)
    return d


_est: dict = {"at": 0.0, "sizes": {}}


def estimate(parts: list[str] | None = None) -> dict:
    """Ungefähre Größe je Teil (unkomprimiert) für die Oberfläche - 10 Minuten zwischengespeichert (metadata/ hat
    Zehntausende Bilder)."""
    if time.time() - _est["at"] < 600 and _est["sizes"]:
        return dict(_est["sizes"])
    sizes = {}
    dbsize = config.DB_PATH.stat().st_size if config.DB_PATH.exists() else 0
    sizes["settings"] = min(dbsize, 20 * 1024 * 1024)
    sizes["library"] = dbsize
    for part, dirs in FILE_PARTS.items():
        total = 0
        for d in dirs:
            for root, _, files in os.walk(config.CONFIG_DIR / d):
                for f in files:
                    try:
                        total += os.path.getsize(os.path.join(root, f))
                    except OSError:
                        pass
        sizes[part] = total
    _est.update(at=time.time(), sizes=dict(sizes))
    return sizes


def create_archive(parts: list[str], pw: str = "", progress=None, kind: str = "") -> Path:
    """Erstellt die Sicherung als Datei im Arbeitsordner und gibt den Pfad zurück (Aufrufer räumt auf)."""
    parts = [p for p in parts if p in PARTS]
    if "library" in parts and "settings" not in parts:
        parts.insert(0, "settings")
    if not parts:
        raise ValueError("Nichts zum Sichern ausgewählt")
    work = _work_dir()
    need = sum(estimate(parts).get(p, 0) for p in parts) / 2 ** 30 * (2.2 if pw else 1.2)
    if _free_gb(work) < need + 1:
        raise ValueError(f"Zu wenig Platz für die Sicherung in {work}: etwa {need:.1f} GB nötig, {_free_gb(work):.1f} GB frei")
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = f"{PREFIX}{stamp}{KINDS.get(kind, '')}{EXT}"
    zpath = work / (name + ".zip")
    step = progress or (lambda *a: None)
    files = []
    for p in parts:
        for d in FILE_PARTS.get(p, []):
            base = config.CONFIG_DIR / d
            for root, _, fs in os.walk(base):
                for f in fs:
                    files.append(Path(root) / f)
    def _size(f: Path) -> int:
        try:
            return f.stat().st_size
        except OSError:
            return 0
    total = sum(_size(f) for f in files) + (_size(config.DB_PATH) if "settings" in parts else 0)
    dbcopy = None
    try:
        if "settings" in parts:
            step("Datenbank wird kopiert", 0, total)
            dbcopy = work / f"db-{stamp}.db"
            src = sqlite3.connect(str(config.DB_PATH), timeout=60)
            dst = sqlite3.connect(str(dbcopy))
            src.backup(dst)
            src.close()
            if "library" not in parts:
                have = {r[0] for r in dst.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
                dst.execute("PRAGMA foreign_keys = OFF")
                for t in MEDIA_TABLES:
                    if t in have:
                        dst.execute(f"DELETE FROM {t}")
                dst.commit()
                dst.execute("VACUUM")
            dst.close()
        manifest = {"format": 1, "app": "laterna", "version": __version__, "created": int(time.time()), "parts": parts,
                    "server_name": db.get_setting("server_name") or "Laterna", "db_uid": db.get_setting("db_uid") or "",
                    "files": len(files), "encrypted": bool(pw)}
        with zipfile.ZipFile(zpath, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6, allowZip64=True) as z:
            z.writestr("manifest.json", json.dumps(manifest, indent=1))
            done = 0
            if dbcopy:
                step("Datenbank wird gepackt", 0, total)
                z.write(dbcopy, "laterna.db")
                done = _size(config.DB_PATH)
            last = 0.0
            for f in files:
                if time.monotonic() - last > 0.5:
                    step("Dateien werden gepackt", done, total)
                    last = time.monotonic()
                done += _size(f)
                rel = f.relative_to(config.CONFIG_DIR).as_posix()
                try:
                    comp = zipfile.ZIP_STORED if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp", ".gz", ".zip") else zipfile.ZIP_DEFLATED
                    z.write(f, "files/" + rel, compress_type=comp)
                except OSError as e:
                    log.warning("Sicherung: %s übersprungen (%s)", f, e)
        if not pw:
            out = work / name
            os.replace(zpath, out)
            return out
        zsize = zpath.stat().st_size
        step("Wird verschlüsselt", 0, zsize)
        out = work / name
        encrypt_file(zpath, out, pw, progress=lambda d: step("Wird verschlüsselt", d, zsize))
        return out
    finally:
        if dbcopy:
            dbcopy.unlink(missing_ok=True)
        zpath.unlink(missing_ok=True)


def _set(**kw):
    _state.update(kw)


def run_backup(parts: list[str] | None = None, t: dict | None = None, kind: str = "manual") -> dict:
    """Sicherung erstellen und ins Ziel legen, alte über "keep" hinaus löschen. Synchron (Aufrufer startet den Thread)."""
    s = settings()
    parts = parts or s["parts"]
    tg = target(t or s["target"])
    local = None
    try:
        pw = password()
        phases = 3 if pw else 2
        local = create_archive(parts, pw, progress=lambda st, d, n: _set(step=st, done=d, total=n, unit="bytes", phase=2 if st == "Wird verschlüsselt" else 1, phases=phases), kind=kind)
        size = local.stat().st_size
        up = "Wird mit rclone übertragen" if isinstance(tg, RcloneTarget) else "Wird ins Ziel hochgeladen"
        _set(step=up, done=0, total=0 if isinstance(tg, RcloneTarget) else size, unit="bytes", phase=phases, phases=phases)
        tg.progress = lambda d, n: _set(done=d, total=n)
        tg.put(local, local.name)
        _set(step="Alte Sicherungen werden aufgeräumt", done=0, total=0)
        old = sorted((x for x in tg.list() if x["name"] != local.name), key=lambda x: x["name"])
        for x in old[:max(0, len(old) - (s["keep"] - 1))]:
            try:
                tg.delete(x["name"])
            except (OSError, ValueError) as e:
                log.warning("Alte Sicherung %s nicht gelöscht: %s", x["name"], e)
        db.set_setting("backup_last", json.dumps({"at": int(time.time()), "name": local.name, "size": local.stat().st_size, "ok": True, "kind": kind,
                                                  "parts": [p for p in PARTS if p in parts or (p == "settings" and "library" in parts)]}))
        log.info("Sicherung erstellt: %s (%.1f MB)", local.name, local.stat().st_size / 2 ** 20)
        return {"name": local.name, "size": local.stat().st_size}
    except Exception as e:
        db.set_setting("backup_last", json.dumps({"at": int(time.time()), "ok": False, "error": str(e)[:300]}))
        raise
    finally:
        if local:
            local.unlink(missing_ok=True)


def start(action: str, fn, *args) -> dict:
    with _lock:
        if _state["running"]:
            raise ValueError("Es läuft bereits eine Sicherung oder Wiederherstellung")
        _state.update(running=True, action=action, step="Wird vorbereitet", done=0, total=0, unit="", phase=0, phases=0, error="", result="", finished_at=0)

    def go():
        try:
            r = fn(*args)
            _state["result"] = json.dumps(r) if r is not None else ""
        except Exception as e:  # noqa: BLE001
            log.exception("%s fehlgeschlagen", action)
            _state["error"] = str(e) or e.__class__.__name__
        finally:
            _state.update(running=False, step="", finished_at=int(time.time()))
    threading.Thread(target=go, daemon=True, name=f"laterna-{action}").start()
    return status()


def status() -> dict:
    last = {}
    try:
        last = json.loads(db.get_setting("backup_last") or "{}")
    except ValueError:
        pass
    return {**_state, "last": last}


def _at(v) -> str:
    """Uhrzeit "HH:MM" oder "" (= während der nächtlichen Wartung)."""
    v = str(v or "").strip()
    if not v:
        return ""
    m = re.match(r"^(\d{1,2}):(\d{2})$", v)
    if not m or int(m[1]) > 23 or int(m[2]) > 59:
        raise ValueError("Bitte die Uhrzeit als HH:MM angeben, z. B. 03:30")
    return f"{int(m[1]):02d}:{m[2]}"


def _slot_today(at: str) -> float:
    h, m = map(int, at.split(":"))
    now = time.localtime()
    return time.mktime((now.tm_year, now.tm_mon, now.tm_mday, h, m, 0, 0, 0, -1))


def tick() -> None:
    """Jede Minute: mit fester Uhrzeit sichern, sobald sie heute erreicht ist (und die Sicherung fällig)."""
    s = settings()
    if not s["auto"] or not s.get("at") or time.time() < _slot_today(s["at"]):
        return
    if not due(s):
        return
    threading.Thread(target=run_scheduled, kwargs={"maintenance": False}, daemon=True, name="laterna-backup").start()


def run_scheduled(maintenance: bool = True) -> str | None:
    """Automatische Sicherung, wenn fällig und nichts anderes läuft - aus der nächtlichen Wartung (ohne feste Uhrzeit)
    oder aus tick() (mit fester Uhrzeit)."""
    s = settings()
    if bool(s.get("at")) == maintenance or not due(s):
        return None
    with _lock:
        if _state["running"]:
            return None
        _state.update(running=True, action="backup", step="Wird vorbereitet", done=0, total=0, unit="", phase=0, phases=0, error="", result="", finished_at=0)
    try:
        return run_backup(kind="auto")["name"]
    except Exception as e:  # noqa: BLE001
        log.warning("Automatische Sicherung fehlgeschlagen: %s", e)
        from . import events
        events.record("error", f"Automatische Sicherung fehlgeschlagen: {e}")
        _state["error"] = str(e)
        return None
    finally:
        _state.update(running=False, step="", finished_at=int(time.time()))


def due(s: dict | None = None) -> bool:
    s = s or settings()
    if not s["auto"]:
        return False
    try:
        last = json.loads(db.get_setting("backup_last") or "{}").get("at", 0)
    except ValueError:
        last = 0
    if s.get("at"):  # feste Uhrzeit: heute noch nicht zu dieser Zeit gesichert und die Tage um
        return last < _slot_today(s["at"]) and time.time() - last > s["every_days"] * 86400 - 6 * 3600
    return time.time() - last > s["every_days"] * 86400 - 3600


# ---------------------------------------------------------------- Wiederherstellen

def open_archive(path: Path, pw: str = "") -> tuple[Path, dict]:
    """Entschlüsselt (wenn nötig) und prüft die Sicherung. Gibt (zip-Pfad, manifest) zurück; der zip-Pfad ist eine
    eigene Datei im Arbeitsordner, wenn entschlüsselt wurde (sonst path)."""
    z = path
    if is_encrypted(path):
        if not pw:
            raise ValueError("Diese Sicherung ist mit einem Passwort geschützt – bitte das Passwort eingeben")
        z = _work_dir() / (path.name + ".open.zip")
        try:
            decrypt_file(path, z, pw)
        except Exception:
            z.unlink(missing_ok=True)
            raise
    try:
        with zipfile.ZipFile(z) as zf:
            man = json.loads(zf.read("manifest.json"))
            if man.get("app") != "laterna":
                raise ValueError("Das ist keine Laterna-Sicherung")
            bad = zf.testzip()
            if bad:
                raise ValueError(f"Die Sicherung ist beschädigt ({bad})")
    except (zipfile.BadZipFile, KeyError):
        if z != path:
            z.unlink(missing_ok=True)
        raise ValueError("Die Datei ist keine (vollständige) Laterna-Sicherung") from None
    return z, man


def inspect(path: Path, pw: str = "") -> dict:
    z, man = open_archive(path, pw)
    if z != path:
        z.unlink(missing_ok=True)
    return {**man, "parts_info": {k: PARTS[k][0] for k in man.get("parts", []) if k in PARTS}}


def restore(path: Path, pw: str = "", parts: list[str] | None = None) -> dict:
    """Spielt die Sicherung ein: Datenbank ersetzen (die bisherige bleibt als laterna.db.before-restore-<zeit>), Ordner
    zurückkopieren. Danach startet Laterna neu (restart_soon)."""
    z, man = open_archive(path, pw)
    try:
        have = man.get("parts", [])
        use = [p for p in (parts or have) if p in have]
        if "library" in use and "settings" not in use:
            use.insert(0, "settings")
        with zipfile.ZipFile(z) as zf:
            names = zf.namelist()
            files = [n for n in names if n.startswith("files/")]
            _set(step="Sicherung wird geprüft", done=0, total=len(files) + 1)
            if "settings" in use and "laterna.db" in names:
                staged = _work_dir() / "restore.db"
                with zf.open("laterna.db") as src, open(staged, "wb") as dst:
                    shutil.copyfileobj(src, dst, CHUNK)
                chk = sqlite3.connect(str(staged))
                ok = chk.execute("PRAGMA quick_check").fetchone()[0]
                chk.close()
                if ok != "ok":
                    staged.unlink(missing_ok=True)
                    raise ValueError(f"Die Datenbank in der Sicherung ist beschädigt ({ok})")
                _set(step="Datenbank wird eingespielt")
                if config.DB_PATH.exists() and db.q1("SELECT 1 FROM users LIMIT 1"):
                    keep = config.DB_PATH.with_name(f"laterna.db.before-restore-{time.strftime('%Y%m%d-%H%M%S')}")
                    s = sqlite3.connect(str(config.DB_PATH), timeout=60)
                    d = sqlite3.connect(str(keep))
                    s.backup(d)
                    d.close(), s.close()
                src = sqlite3.connect(str(staged))
                dst = sqlite3.connect(str(config.DB_PATH), timeout=120)
                src.backup(dst)
                dst.close(), src.close()
                staged.unlink(missing_ok=True)
            allowed = {d for p in use for d in FILE_PARTS.get(p, [])}
            for i, n in enumerate(files):
                rel = n[len("files/"):]
                top = rel.split("/", 1)[0]
                if top not in allowed or ".." in rel.split("/") or rel.startswith("/"):
                    continue
                if i % 200 == 0:
                    _set(step="Dateien werden zurückkopiert", done=i + 1)
                out = config.CONFIG_DIR / rel
                out.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(n) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst, CHUNK)
        if "settings" in use and "library" not in use:
            db.set_setting("restore_rescan", "1")  # nach dem Neustart alle Mediatheken scannen
        log.info("Sicherung %s wiederhergestellt (%s)", path.name, ", ".join(use))
        return {"parts": use, "restart": True}
    finally:
        if z != path:
            z.unlink(missing_ok=True)


def restart_soon(delay: float = 2.0) -> None:
    """Laterna neu starten (Prozess ersetzt sich selbst - alle Caches und Hintergrund-Aufgaben beginnen neu)."""
    import sys

    def go():
        time.sleep(delay)
        log.info("Neustart nach dem Wiederherstellen")
        logging.shutdown()
        try:
            os.execv(sys.executable, [sys.executable, "-m", "uvicorn", *sys.argv[1:]] if sys.argv and sys.argv[0].endswith("uvicorn/__main__.py")
                     else [sys.executable, *sys.argv])
        except OSError:
            os._exit(3)  # Docker startet den Container neu (restart: unless-stopped)
    threading.Thread(target=go, daemon=True).start()


def work_file(suffix: str = EXT) -> Path:
    return _work_dir() / f"upload-{int(time.time() * 1000)}{suffix}"


def cleanup_work() -> None:
    """Übriggebliebenes im Arbeitsordner (abgebrochene Sicherungen/Hochladungen) nach einem Tag weg."""
    for f in _work_dir().iterdir():
        try:
            if f.stat().st_mtime < time.time() - 86400:
                f.unlink()
        except OSError:
            pass

