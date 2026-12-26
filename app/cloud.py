"""Cloud-Speicher für Sicherungen ohne Zusatzsoftware: OneDrive, Google Drive, Dropbox.

Anmeldung:
  OneDrive, Google Drive  Gerätecode - Laterna zeigt einen Code, der Admin öffnet die Anmeldeseite des Anbieters (auf
                          einem beliebigen Gerät), gibt ihn ein und erlaubt den Zugriff. Laterna fragt so lange nach,
                          bis das passiert ist.
  Dropbox                 Laterna zeigt einen Link zur Dropbox-Seite, dort „Zulassen“, den angezeigten Code kopieren und
                          in Laterna einfügen (PKCE, ohne App-Geheimnis).

Laterna bekommt dabei nur Zugriff auf den eigenen Ordner (OneDrive: Apps › Laterna, Google Drive: nur von Laterna angelegte
Dateien, Dropbox: Apps › <App-Name>). Gespeichert wird der Erneuerungs-Schlüssel (refresh_token) in den
Sicherungs-Einstellungen; das Passwort des Kontos sieht Laterna nie.

Die App-Kennungen (Client-ID) sind bei solchen Apps ohne eigenen Server öffentlich - sie stehen in BUILTIN, lassen sich
per Umgebungsvariable oder pro Ziel (eigene App) überschreiben."""
import base64
import hashlib
import os
import secrets
import threading
import time
import urllib.parse
from pathlib import Path

CHUNK = 8 * 1024 * 1024  # Vielfaches von 320 KiB (OneDrive) und 256 KiB (Google)
FOLDER = "Laterna"
PROVIDERS = {
    "onedrive": {"label": "OneDrive", "flow": "device", "where": "Ordner Apps › Laterna in deinem OneDrive",
                 "app_help": "https://learn.microsoft.com/entra/identity-platform/quickstart-register-app"},
    "gdrive": {"label": "Google Drive", "flow": "device", "where": "Ordner „Laterna“ in deinem Google Drive (Laterna sieht nur die eigenen Dateien)",
               "app_help": "https://developers.google.com/identity/protocols/oauth2/limited-input-device"},
    "dropbox": {"label": "Dropbox", "flow": "code", "where": "Ordner Apps › Laterna-Backup in deiner Dropbox",
                "app_help": "https://www.dropbox.com/developers/apps"},
}


def _built_secret(key: str) -> str:
    """App-Geheimnisse des Projekts (nur Google): nicht im Repo, der Release-Build legt sie als cloud_builtin.json ins Image."""
    import json
    try:
        return (json.loads((Path(__file__).with_name("cloud_builtin.json")).read_text("utf-8")).get(key) or "").strip()
    except (OSError, ValueError, AttributeError):
        return ""


# Öffentliche App-Kennungen des Laterna-Projekts; leer = der Admin trägt unter „Eigene App“ eine eigene ein
BUILTIN = {"onedrive": ("596ca611-2ca7-4e14-8469-91e60404c684", ""),
           "gdrive": ("1030364377122-8t6o8m65oq50rv13ekcrs0ak7b45gk1b.apps.googleusercontent.com", _built_secret("gdrive_secret")),
           "dropbox": ("658q10ov486p5f1", "")}
ENV = {"onedrive": ("LATERNA_ONEDRIVE_CLIENT_ID", ""), "gdrive": ("LATERNA_GDRIVE_CLIENT_ID", "LATERNA_GDRIVE_CLIENT_SECRET"),
       "dropbox": ("LATERNA_DROPBOX_APP_KEY", "")}

MS_AUTH = "https://login.microsoftonline.com/common/oauth2/v2.0"
# nur der App-Ordner (Apps › Laterna); openid/profile/email liefern den Kontonamen zur Anzeige
MS_SCOPE = "Files.ReadWrite.AppFolder offline_access openid profile email"
MS_SCOPE_OLD = "Files.ReadWrite User.Read offline_access"  # Anmeldungen vor 1.4.26: Ordner „Laterna“ im OneDrive
GRAPH = "https://graph.microsoft.com/v1.0"
G_SCOPE = "https://www.googleapis.com/auth/drive.file"
G_FILES = "https://www.googleapis.com/drive/v3/files"
G_UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
DBX_API = "https://api.dropboxapi.com"
DBX_CONTENT = "https://content.dropboxapi.com"
DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"


def _http():
    import httpx
    return httpx.Client(timeout=httpx.Timeout(60, read=600), follow_redirects=True)


def client(provider: str, t: dict | None = None) -> tuple[str, str]:
    """(client_id, client_secret): eigene App des Ziels > Umgebungsvariable > eingebaute Kennung."""
    if provider not in PROVIDERS:
        raise ValueError("Unbekannter Cloud-Speicher")
    t = t or {}
    if (t.get("client_id") or "").strip():
        return t["client_id"].strip(), (t.get("client_secret") or "").strip()
    e1, e2 = ENV[provider]
    if os.environ.get(e1):
        return os.environ[e1].strip(), (os.environ.get(e2) or "").strip() if e2 else ""
    cid, csec = BUILTIN[provider]
    if provider == "gdrive" and not csec:  # selbst gebaut ohne das Geheimnis des Projekts: Google geht dann nur mit eigener App
        return "", ""
    return cid, csec


def available() -> dict:
    """Für die Oberfläche: welche Anbieter ohne eigene App gehen."""
    return {p: {**info, "builtin": bool(client(p)[0])} for p, info in PROVIDERS.items()}


def _oauth_error(r, label: str) -> ValueError:
    try:
        j = r.json()
    except ValueError:
        j = {}
    code = j.get("error") if isinstance(j.get("error"), str) else ""
    text = j.get("error_description") or ""
    if code in ("invalid_client", "unauthorized_client"):
        return ValueError(f"{label} kennt diese App-Kennung nicht (oder sie ist nicht für diese Anmeldung freigegeben)")
    if code == "invalid_grant":
        return ValueError(f"{label}: Die Anmeldung ist abgelaufen oder wurde widerrufen – bitte neu anmelden")
    return ValueError(f"{label}: Anmeldung fehlgeschlagen (HTTP {r.status_code}) {(text or code)[:200]}".rstrip())


# ---------------------------------------------------------------- Anmeldung

_flows: dict[str, dict] = {}
_flock = threading.Lock()


def _gc():
    now = time.time()
    for k in [k for k, f in _flows.items() if f["expires"] < now - 3600]:
        _flows.pop(k, None)


def start_login(provider: str, client_id: str = "", client_secret: str = "") -> dict:
    cid, csec = client(provider, {"client_id": client_id, "client_secret": client_secret})
    label = PROVIDERS[provider]["label"]
    if not cid:
        raise ValueError(f"Für {label} fehlt noch die App-Kennung – auf „Bei {label} anmelden“ klicken, Laterna führt dich durch die Einrichtung")
    flow = {"provider": provider, "client_id": cid, "client_secret": csec, "state": "pending", "error": "",
            "token": None, "account": "", "next": 0}
    out = {}
    with _http() as c:
        if provider == "onedrive":
            r = c.post(f"{MS_AUTH}/devicecode", data={"client_id": cid, "scope": MS_SCOPE})
            if r.status_code >= 400:
                raise _oauth_error(r, label)
            j = r.json()
            flow.update(device_code=j["device_code"], interval=int(j.get("interval") or 5), expires=time.time() + int(j.get("expires_in") or 900))
            out = {"user_code": j["user_code"], "url": j.get("verification_uri") or "https://microsoft.com/devicelogin"}
        elif provider == "gdrive":
            if not csec:
                raise ValueError("Google Drive braucht zur App-Kennung auch das App-Geheimnis (Client secret)")
            r = c.post("https://oauth2.googleapis.com/device/code", data={"client_id": cid, "scope": G_SCOPE})
            if r.status_code >= 400:
                raise _oauth_error(r, label)
            j = r.json()
            flow.update(device_code=j["device_code"], interval=int(j.get("interval") or 5), expires=time.time() + int(j.get("expires_in") or 1800))
            out = {"user_code": j["user_code"], "url": j.get("verification_url") or "https://www.google.com/device"}
        else:
            verifier = secrets.token_urlsafe(64)[:96]
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
            flow.update(verifier=verifier, interval=0, expires=time.time() + 1800)
            out = {"auth_url": "https://www.dropbox.com/oauth2/authorize?" + urllib.parse.urlencode(
                {"client_id": cid, "response_type": "code", "code_challenge": challenge, "code_challenge_method": "S256",
                 "token_access_type": "offline"}), "needs_code": True}
    fid = secrets.token_urlsafe(16)
    with _flock:
        _gc()
        _flows[fid] = flow
    return {"flow": fid, "provider": provider, "label": label, **out}


def _finish(flow: dict, j: dict) -> None:
    tok = {"access_token": j["access_token"], "refresh_token": j.get("refresh_token") or "",
           "expires": time.time() + int(j.get("expires_in") or 3600)}
    if flow["provider"] == "onedrive":
        tok["app"] = True
    flow["token"] = tok
    try:
        flow["account"] = _id_name(j.get("id_token")) or _account(flow["provider"], tok["access_token"])
    except Exception:  # Kontoname nur zur Anzeige
        flow["account"] = ""
    flow["state"] = "done"


def poll_login(fid: str, code: str = "") -> dict:
    """Gerätecode: nachfragen, ob der Admin schon zugestimmt hat. Dropbox: den eingefügten Code einlösen."""
    with _flock:
        flow = _flows.get(fid)
    if not flow:
        raise ValueError("Diese Anmeldung ist abgelaufen – bitte neu starten")
    label = PROVIDERS[flow["provider"]]["label"]
    if flow["state"] != "pending":
        return {"state": flow["state"], "account": flow["account"], "error": flow["error"]}
    if time.time() > flow["expires"]:
        flow.update(state="error", error="Der Code ist abgelaufen – bitte neu anmelden")
        return {"state": "error", "error": flow["error"]}
    with _http() as c:
        if flow["provider"] == "dropbox":
            if not code.strip():
                return {"state": "pending"}
            r = c.post(f"{DBX_API}/oauth2/token", data={"code": code.strip(), "grant_type": "authorization_code",
                                                         "client_id": flow["client_id"], "code_verifier": flow["verifier"]})
            if r.status_code >= 400:
                e = _oauth_error(r, label)
                return {"state": "pending", "error": "Der Code passt nicht – bitte genau den von Dropbox angezeigten Code einfügen"
                        if "invalid_grant" in r.text else str(e)}
            _finish(flow, r.json())
        else:
            if time.time() < flow["next"]:
                return {"state": "pending"}
            url = f"{MS_AUTH}/token" if flow["provider"] == "onedrive" else "https://oauth2.googleapis.com/token"
            data = {"client_id": flow["client_id"], "device_code": flow["device_code"], "grant_type": DEVICE_GRANT}
            if flow["client_secret"]:
                data["client_secret"] = flow["client_secret"]
            r = c.post(url, data=data)
            flow["next"] = time.time() + flow["interval"]
            if r.status_code >= 400:
                try:
                    err = r.json().get("error")
                except ValueError:
                    err = ""
                if err == "authorization_pending":
                    return {"state": "pending"}
                if err == "slow_down":
                    flow["interval"] += 5
                    return {"state": "pending"}
                flow["state"] = "error"
                flow["error"] = {"access_denied": "Zugriff wurde abgelehnt", "authorization_declined": "Zugriff wurde abgelehnt",
                                 "expired_token": "Der Code ist abgelaufen – bitte neu anmelden"}.get(err) or str(_oauth_error(r, label))
                return {"state": "error", "error": flow["error"]}
            _finish(flow, r.json())
    return {"state": "done", "account": flow["account"]}


def take_login(fid: str) -> dict:
    """Ergebnis einer abgeschlossenen Anmeldung für das Ziel: token, account (und die eigene App, falls verwendet)."""
    with _flock:
        flow = _flows.get(fid)
    if not flow or flow["state"] != "done":
        raise ValueError("Die Anmeldung ist nicht (mehr) gültig – bitte neu anmelden")
    return {"provider": flow["provider"], "token": dict(flow["token"]), "account": flow["account"]}


def _id_name(id_token: str | None) -> str:
    """Kontoname aus dem Anmelde-Ausweis (id_token) - nur zur Anzeige, daher ohne Signaturprüfung."""
    import json
    try:
        p = id_token.split(".")[1]
        j = json.loads(base64.urlsafe_b64decode(p + "=" * (-len(p) % 4)))
        return j.get("preferred_username") or j.get("email") or j.get("name") or ""
    except Exception:
        return ""


def _account(provider: str, access: str) -> str:
    h = {"Authorization": f"Bearer {access}"}
    with _http() as c:
        if provider == "onedrive":
            j = c.get(f"{GRAPH}/me", headers=h).json()
            return j.get("userPrincipalName") or j.get("mail") or j.get("displayName") or ""
        if provider == "gdrive":
            u = c.get("https://www.googleapis.com/drive/v3/about", params={"fields": "user"}, headers=h).json().get("user") or {}
            return u.get("emailAddress") or u.get("displayName") or ""
        j = c.post(f"{DBX_API}/2/users/get_current_account", headers=h).json()
        return j.get("email") or (j.get("name") or {}).get("display_name") or ""


def refresh(provider: str, tok: dict, t: dict | None = None) -> dict:
    label = PROVIDERS[provider]["label"]
    if not tok.get("refresh_token"):
        raise ValueError(f"{label}: Bitte neu anmelden")
    cid, csec = client(provider, t)
    data = {"client_id": cid, "refresh_token": tok["refresh_token"], "grant_type": "refresh_token"}
    if provider == "onedrive":
        url, data["scope"] = f"{MS_AUTH}/token", MS_SCOPE if tok.get("app") else MS_SCOPE_OLD
    elif provider == "gdrive":
        url, data["client_secret"] = "https://oauth2.googleapis.com/token", csec
    else:
        url = f"{DBX_API}/oauth2/token"
    with _http() as c:
        r = c.post(url, data=data)
    if r.status_code >= 400:
        raise _oauth_error(r, label)
    j = r.json()
    # Microsoft schickt einen neuen Erneuerungs-Schlüssel mit, Google und Dropbox behalten den alten
    return {**tok, "access_token": j["access_token"], "refresh_token": j.get("refresh_token") or tok["refresh_token"],
            "expires": time.time() + int(j.get("expires_in") or 3600)}


# ---------------------------------------------------------------- Ziel

class CloudTarget:
    """Sicherungsziel OneDrive / Google Drive / Dropbox. save_token(t, alt, neu) speichert einen erneuerten Schlüssel."""

    def __init__(self, t: dict, save_token=None):
        self.t = t
        self.save_token = save_token
        self.p = t.get("provider")
        if self.p not in PROVIDERS:
            raise ValueError("Bitte einen Cloud-Speicher wählen")
        self.label = PROVIDERS[self.p]["label"]
        self.progress = None  # progress(gesendet, gesamt) beim Hochladen

    # --- Hilfen
    def _access(self) -> str:
        tok = self.t.get("token") or {}
        if not tok.get("refresh_token") and not tok.get("access_token"):
            raise ValueError(f"Bitte zuerst bei {self.label} anmelden")
        if tok.get("access_token") and float(tok.get("expires") or 0) > time.time() + 120:
            return tok["access_token"]
        new = refresh(self.p, tok, self.t)
        if self.save_token:
            self.save_token(self.t, tok, new)
        self.t["token"] = new
        return new["access_token"]

    def _h(self, **extra) -> dict:
        return {"Authorization": f"Bearer {self._access()}", **extra}

    def _check(self, r, what: str, ok404: bool = False):
        if ok404 and r.status_code == 404:
            return r
        if r.status_code == 401:
            raise ValueError(f"{self.label}: Anmeldung ungültig – bitte neu anmelden")
        if r.status_code == 507 or "insufficient" in r.text[:500].lower() or "storageQuotaExceeded" in r.text[:500]:
            raise ValueError(f"{self.label}: Kein Speicherplatz mehr frei")
        if r.status_code >= 400:
            raise ValueError(f"{self.label}: {what} fehlgeschlagen (HTTP {r.status_code}) {r.text[:200]}")
        return r

    def _chunks(self, local: Path):
        size = local.stat().st_size
        with open(local, "rb") as f:
            pos = 0
            while True:
                b = f.read(CHUNK)
                if not b and pos:
                    return
                yield pos, b, size
                pos += len(b)
                if self.progress:
                    self.progress(pos, size)
                if pos >= size:
                    return

    @staticmethod
    def _mtime(s: str) -> int:
        import datetime
        try:
            return int(datetime.datetime.fromisoformat((s or "").replace("Z", "+00:00")).timestamp())
        except ValueError:
            return 0

    # --- OneDrive
    def _od(self, name: str) -> str:
        if (self.t.get("token") or {}).get("app"):
            return f"{GRAPH}/me/drive/special/approot:/{urllib.parse.quote(name)}"
        return f"{GRAPH}/me/drive/root:/{FOLDER}/{urllib.parse.quote(name)}"

    def _od_children(self) -> str:
        if (self.t.get("token") or {}).get("app"):
            return f"{GRAPH}/me/drive/special/approot/children"
        return f"{GRAPH}/me/drive/root:/{FOLDER}:/children"

    # --- Google Drive
    def _g_folder(self, c, create: bool) -> str | None:
        q = f"name='{FOLDER}' and mimeType='application/vnd.google-apps.folder' and trashed=false and 'root' in parents"
        r = self._check(c.get(G_FILES, params={"q": q, "fields": "files(id)", "spaces": "drive"}, headers=self._h()), "Ordner suchen")
        files = r.json().get("files") or []
        if files:
            return files[0]["id"]
        if not create:
            return None
        r = self._check(c.post(G_FILES, json={"name": FOLDER, "mimeType": "application/vnd.google-apps.folder"}, headers=self._h()), "Ordner anlegen")
        return r.json()["id"]

    def _g_list(self, c) -> list[dict]:
        fid = self._g_folder(c, False)
        if not fid:
            return []
        out, page = [], None
        while True:
            params = {"q": f"'{fid}' in parents and trashed=false", "fields": "nextPageToken,files(id,name,size,modifiedTime)", "pageSize": 1000}
            if page:
                params["pageToken"] = page
            j = self._check(c.get(G_FILES, params=params, headers=self._h()), "Auflisten").json()
            out += j.get("files") or []
            page = j.get("nextPageToken")
            if not page:
                return out

    def _g_id(self, c, name: str) -> str | None:
        return next((f["id"] for f in self._g_list(c) if f["name"] == name), None)

    # --- Dropbox
    def _dbx_arg(self, **kw) -> dict:
        import json
        return {"Dropbox-API-Arg": json.dumps(kw), "Content-Type": "application/octet-stream"}

    # --- Schnittstelle wie backup.Target
    def put(self, local: Path, name: str) -> None:
        with _http() as c:
            if self.p == "onedrive":
                r = self._check(c.post(self._od(name) + ":/createUploadSession",
                                       json={"item": {"@microsoft.graph.conflictBehavior": "replace"}}, headers=self._h()), "Hochladen")
                url = r.json()["uploadUrl"]
                for pos, b, size in self._chunks(local):  # die Upload-Adresse trägt ihre Berechtigung selbst
                    self._check(c.put(url, content=b, headers={"Content-Length": str(len(b)),
                                                                "Content-Range": f"bytes {pos}-{pos + len(b) - 1}/{size}"}), "Hochladen")
            elif self.p == "gdrive":
                fid = self._g_folder(c, True)
                size = local.stat().st_size
                r = self._check(c.post(G_UPLOAD, params={"uploadType": "resumable"}, json={"name": name, "parents": [fid]},
                                       headers=self._h(**{"X-Upload-Content-Length": str(size)})), "Hochladen")
                url = r.headers["Location"]
                for pos, b, size in self._chunks(local):
                    r = c.put(url, content=b, headers=self._h(**{"Content-Length": str(len(b)),
                                                                 "Content-Range": f"bytes {pos}-{pos + len(b) - 1}/{size}"}))
                    if r.status_code != 308:
                        self._check(r, "Hochladen")
            else:
                sid, last = None, None
                for pos, b, size in self._chunks(local):
                    end = pos + len(b) >= size
                    if sid is None:
                        r = self._check(c.post(f"{DBX_CONTENT}/2/files/upload_session/start", content=b,
                                               headers=self._h(**self._dbx_arg(close=False))), "Hochladen")
                        sid = r.json()["session_id"]
                        last = len(b)
                        if not end:
                            continue
                        b = b""
                        pos = last
                    if end:
                        self._check(c.post(f"{DBX_CONTENT}/2/files/upload_session/finish", content=b, headers=self._h(**self._dbx_arg(
                            cursor={"session_id": sid, "offset": pos}, commit={"path": f"/{name}", "mode": "overwrite"}))), "Hochladen")
                    else:
                        self._check(c.post(f"{DBX_CONTENT}/2/files/upload_session/append_v2", content=b, headers=self._h(**self._dbx_arg(
                            cursor={"session_id": sid, "offset": pos}, close=False))), "Hochladen")

    def list(self) -> list[dict]:
        from .backup import _ours
        out = []
        with _http() as c:
            if self.p == "onedrive":
                url = self._od_children() + "?$select=name,size,lastModifiedDateTime,file&$top=200"
                while url:
                    r = self._check(c.get(url, headers=self._h()), "Auflisten", ok404=True)
                    if r.status_code == 404:
                        return []
                    j = r.json()
                    out += [{"name": x["name"], "size": int(x.get("size") or 0), "mtime": self._mtime(x.get("lastModifiedDateTime"))}
                            for x in j.get("value") or [] if "file" in x]
                    url = j.get("@odata.nextLink")
            elif self.p == "gdrive":
                out = [{"name": x["name"], "size": int(x.get("size") or 0), "mtime": self._mtime(x.get("modifiedTime"))} for x in self._g_list(c)]
            else:
                r = c.post(f"{DBX_API}/2/files/list_folder", json={"path": "", "limit": 2000}, headers=self._h())
                while True:
                    self._check(r, "Auflisten")
                    j = r.json()
                    out += [{"name": x["name"], "size": int(x.get("size") or 0), "mtime": self._mtime(x.get("server_modified"))}
                            for x in j.get("entries") or [] if x.get(".tag") == "file"]
                    if not j.get("has_more"):
                        break
                    r = c.post(f"{DBX_API}/2/files/list_folder/continue", json={"cursor": j["cursor"]}, headers=self._h())
        return [x for x in out if _ours(x["name"])]

    def get(self, name: str, local: Path) -> None:
        with _http() as c:
            if self.p == "onedrive":
                ctx = c.stream("GET", self._od(name) + ":/content", headers=self._h())
            elif self.p == "gdrive":
                fid = self._g_id(c, name)
                if not fid:
                    raise ValueError(f"{self.label}: {name} nicht gefunden")
                ctx = c.stream("GET", f"{G_FILES}/{fid}", params={"alt": "media"}, headers=self._h())
            else:
                h = self._h(**self._dbx_arg(path=f"/{name}"))
                h.pop("Content-Type")
                ctx = c.stream("POST", f"{DBX_CONTENT}/2/files/download", headers=h)
            with ctx as r:
                if r.status_code >= 400:
                    r.read()
                    self._check(r, "Herunterladen")
                with open(local, "wb") as f:
                    for b in r.iter_bytes(1024 * 1024):
                        f.write(b)

    def delete(self, name: str) -> None:
        with _http() as c:
            if self.p == "onedrive":
                self._check(c.delete(self._od(name) + ":", headers=self._h()), "Löschen", ok404=True)
            elif self.p == "gdrive":
                fid = self._g_id(c, name)
                if fid:
                    self._check(c.delete(f"{G_FILES}/{fid}", headers=self._h()), "Löschen", ok404=True)
            else:
                r = c.post(f"{DBX_API}/2/files/delete_v2", json={"path": f"/{name}"}, headers=self._h())
                if not (r.status_code == 409 and "not_found" in r.text):
                    self._check(r, "Löschen")
