"""Samsung TV page: discovery, pairing, Samsung login (with a tiny helper on the user's PC), certificate, install."""
import asyncio

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from .. import auth, tizen

router = APIRouter(tags=["samsung-tv"])


def tv_user(user: dict = Depends(auth.current_user)) -> dict:
    """Every account may set up its own TVs; only the shared guest account may not."""
    if user.get("is_guest"):
        raise HTTPException(403, "Der Gastzugang kann keine Apps installieren")
    return user


def _visible(tv: dict, user: dict) -> bool:
    """The household sees the household's TVs; a user outside the household only their own."""
    return tizen.tv_space(tv) == tizen.user_space(user)


def _get_tv(ip: str, user: dict) -> dict:
    same = [t for t in tizen.tvs() if t["ip"] == ip]  # TVs behind a helper may share an address with a local one
    tv = next((t for t in same if _visible(t, user)), None) or (same[0] if same and user["is_admin"] else None)
    if not tv:
        raise HTTPException(404, "Fernseher ist nicht verbunden")
    return tv


def _ps_command(url: str) -> str:
    """One-liner for Windows. Not "irm | iex": Windows PowerShell 5.1 may run piped text line by line, which breaks
    multi-line blocks; a script block built from the whole text always runs as one script (5.1 and 7)."""
    return f"powershell -NoProfile -ExecutionPolicy Bypass -Command \"& ([scriptblock]::Create((irm '{url}') -join [char]10))\""


def _private_ip(ip: str) -> bool:
    import ipaddress
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return a.is_private and not a.is_loopback


def _base(request: Request) -> str:
    """Address the user's browser uses for Laterna - reachable from the PC that runs the login helper."""
    return str(request.base_url).rstrip("/")


@router.get("/api/tizen/status")
def api_status(request: Request, user: dict = Depends(tv_user)):
    space = tizen.user_space(user)
    cert = tizen.cert_info(space)
    all_tvs = tizen.tvs()
    tvs = [t for t in all_tvs if _visible(t, user)]
    others = [t for t in all_tvs if not _visible(t, user)] if user["is_admin"] else []  # admins keep an overview
    from .. import db
    names = {u["id"]: u["full_name"] or u["username"] for u in db.q("SELECT id, username, full_name FROM users")}
    for t in others:
        t["added_by_name"] = names.get(t.get("added_by"))
        t["developer_mode"] = None if t.get("remote") else tizen.probe_port(t["ip"], timeout=1)
        t["can_remove"] = bool(user["is_admin"])
    for t in tvs:
        t["developer_mode"] = None if t.get("remote") else tizen.probe_port(t["ip"], timeout=1)  # remote: only via the helper
        t["covered"] = bool(cert and t["duid"] in cert.get("duids", []))
        t["added_by_me"] = t.get("added_by") == user["id"]
        t["added_by_name"] = names.get(t.get("added_by"))
        t["can_remove"] = auth.is_household_admin(user)  # the admin / the household's admin removes/updates TVs
    from .. import dlna
    try:
        server_ip = dlna.lan_ip()
    except OSError:
        server_ip = None
    if cert and space == "home" and not user["is_admin"]:
        cert = {k: v for k, v in cert.items() if k != "email"}  # the household's Samsung account belongs to whoever set it up
    from ..main import is_local_address
    local = bool(request.client and is_local_address(request.client.host))  # installing needs the TV in the server's network
    return {"server_ip": server_ip, "local": local, "version": tizen.TVAPP_VERSION, "shell": tizen.TVSHELL_VERSION, "auto_update": _auto_update(), "space": space, "tvs": tvs, "others": others, "certificate": cert, "apps": {k: {kk: v[kk] for kk in ("name", "description")} for k, v in tizen.APPS.items()}}


@router.post("/api/tizen/discover")
async def api_discover(user: dict = Depends(tv_user)):
    found = await asyncio.to_thread(tizen.discover)
    local = [t for t in tizen.tvs() if not t.get("remote")]
    mine = {t["ip"] for t in local if _visible(t, user)}
    taken = {t["ip"] for t in local} - mine
    found = [f for f in found if f["ip"] not in taken]  # TVs of other users are not shown at all
    for f in found:
        f["known"] = f["ip"] in mine
    return found


class IpBody(BaseModel):
    ip: str


@router.post("/api/tizen/tvs")
async def api_add_tv(body: IpBody, user: dict = Depends(tv_user)):
    ip = body.ip.strip()
    if not _private_ip(ip):
        raise HTTPException(400, "Bitte die IP-Adresse des Fernsehers im Heimnetz angeben (z. B. 192.168.x.x)")
    if not await asyncio.to_thread(tizen.probe_port, ip):
        raise HTTPException(400, f"{ip} antwortet nicht auf Port {tizen.SDB_PORT}. Ist der Entwicklermodus eingeschaltet, die IP dieses Servers "
                                 "eingetragen und der Fernseher danach neu gestartet worden?")
    try:
        info = await asyncio.to_thread(tizen.add_tv, ip, user)
    except tizen.SdbError as e:
        raise HTTPException(400, str(e))
    return info


@router.delete("/api/tizen/tvs/{ip}")
def api_remove_tv(ip: str, user: dict = Depends(auth.household_admin)):
    tv = _get_tv(ip, user)  # household admin: only TVs of the own household are found here
    if not auth.is_household_admin(user) and tv.get("added_by") != user["id"]:
        raise HTTPException(403, "Diesen Fernseher hat jemand anderer hinzugefügt. Entfernen kann ihn nur diese Person oder ein Admin.")
    tizen.save_tvs([t for t in tizen.tvs() if t["ip"] != ip])
    return {"ok": True}


class LabelBody(BaseModel):
    label: str


@router.patch("/api/tizen/tvs/{ip}")
def api_label_tv(ip: str, body: LabelBody, user: dict = Depends(tv_user)):
    """Own name for a TV, e.g. "Wohnzimmer" or "Kinderzimmer Anna"."""
    _get_tv(ip, user)
    items = tizen.tvs()
    for t in items:
        if t["ip"] == ip:
            t["label"] = body.label.strip()[:60] or None
    tizen.save_tvs(items)
    return {"ok": True}


# ---------------------------------------------------------------- Samsung login

@router.post("/api/tizen/login")
def api_login_start(request: Request, user: dict = Depends(tv_user)):
    if not any(_visible(t, user) for t in tizen.tvs()):
        raise HTTPException(400, "Zuerst mindestens einen Fernseher verbinden: das Zertifikat wird für die Geräte-IDs ausgestellt")
    t = tizen.new_ticket(tizen.user_space(user))
    base = _base(request)
    return {"ticket": t, "login_url": tizen.login_url(),
            "windows": _ps_command(f"{base}/tizen/helper.ps1?ticket={t}"),
            "unix": f"curl -s '{base}/tizen/helper.py?ticket={t}' | python3"}


@router.get("/api/tizen/login/{ticket}")
def api_login_status(ticket: str, user: dict = Depends(tv_user)):
    st = tizen.ticket_status(ticket)
    if not st:
        raise HTTPException(404, "Unbekannte oder abgelaufene Anmeldung")
    return st


@router.post("/api/tizen/login/callback", include_in_schema=False)
async def api_login_callback(ticket: str, request: Request):
    """Called by the login helper on the user's PC (no Laterna session there): the one-time ticket authorizes it."""
    body = (await request.body()).decode(errors="replace")
    try:
        tizen.receive_login(ticket, body)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


class ManualBody(BaseModel):
    ticket: str
    payload: str


@router.post("/api/tizen/login/manual")
def api_login_manual(body: ManualBody, user: dict = Depends(tv_user)):
    try:
        tizen.receive_login(body.ticket, body.payload)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


def _check_ticket(ticket: str) -> None:
    if not tizen.ticket_status(ticket):
        raise HTTPException(404, "Ticket abgelaufen: in Laterna unter Einstellungen › Samsung TV neu starten")


@router.get("/tizen/helper.ps1", include_in_schema=False)
def helper_ps1(ticket: str, request: Request):
    _check_ticket(ticket)
    base, login = _base(request), tizen.login_url()
    script = f"""# Laterna: Samsung-Login-Helfer. Wartet einmalig auf die Antwort der Samsung-Anmeldung (localhost:4794)
# und reicht sie an Laterna weiter. Danach beendet er sich. Keine Installation, keine Admin-Rechte.
$ErrorActionPreference = 'Stop'
$laterna = '{base}'; $ticket = '{ticket}'
$listener = [System.Net.Sockets.TcpListener]::new([System.Net.IPAddress]::Loopback, 4794)
try {{ $listener.Start() }} catch {{ Write-Host 'Port 4794 ist belegt (laeuft der Helfer schon?).' -ForegroundColor Red; return }}
Write-Host 'Laterna-Login-Helfer: Browser oeffnet die Samsung-Anmeldung. Bitte dort anmelden...' -ForegroundColor Cyan
Write-Host 'Falls sich kein Browser oeffnet, diese Adresse aufrufen:'; Write-Host '{login}'
try {{ Start-Process '{login}' }} catch {{ }}
$deadline = (Get-Date).AddMinutes(15)
while ((Get-Date) -lt $deadline) {{
  if (-not $listener.Pending()) {{ Start-Sleep -Milliseconds 200; continue }}
  $client = $listener.AcceptTcpClient(); $stream = $client.GetStream()
  $reader = New-Object System.IO.StreamReader($stream, [System.Text.Encoding]::ASCII)
  $first = $reader.ReadLine(); $len = 0
  while (($h = $reader.ReadLine()) -ne '') {{ if ($h -match '^Content-Length:\\s*(\\d+)') {{ $len = [int]$matches[1] }} }}
  $buf = New-Object char[] $len; $read = 0
  while ($read -lt $len) {{ $n = $reader.Read($buf, $read, $len - $read); if ($n -le 0) {{ break }}; $read += $n }}
  $body = -join $buf; $ok = $false
  if ($first -like 'POST /signin/callback*') {{
    try {{ Invoke-RestMethod -Method Post -Uri "$laterna/api/tizen/login/callback?ticket=$ticket" -ContentType 'text/plain' -Body $body | Out-Null
          $msg = 'Anmeldung an Laterna uebergeben. Du kannst dieses Fenster schliessen.'; $ok = $true }}
    catch {{ $msg = 'Fehler beim Weiterreichen an Laterna: ' + $_.Exception.Message }}
    $html = "<html><head><meta charset='utf-8'></head><body style='font-family:sans-serif;background:#1f2326;color:#eee;padding:3em'><h2>$msg</h2><p><a style='color:#8f84ff' href='$laterna/settings#samsungtv'>Zurueck zu Laterna</a></p></body></html>"
    $bytes = [System.Text.Encoding]::UTF8.GetBytes($html)
  }} else {{ $bytes = [System.Text.Encoding]::UTF8.GetBytes('nicht gefunden') }}
  $head = [System.Text.Encoding]::ASCII.GetBytes("HTTP/1.1 200 OK`r`nContent-Type: text/html; charset=utf-8`r`nContent-Length: $($bytes.Length)`r`nConnection: close`r`n`r`n")
  $stream.Write($head, 0, $head.Length); $stream.Write($bytes, 0, $bytes.Length); $stream.Flush(); $client.Close()
  if ($ok) {{ Write-Host $msg -ForegroundColor Green; break }}
}}
$listener.Stop()
"""
    return PlainTextResponse(script, media_type="text/plain; charset=utf-8")


@router.get("/tizen/helper.py", include_in_schema=False)
def helper_py(ticket: str, request: Request):
    _check_ticket(ticket)
    base, login = _base(request), tizen.login_url()
    script = f'''# Laterna: Samsung-Login-Helfer (macOS/Linux). Nimmt einmalig die Antwort der Samsung-Anmeldung auf
# localhost:4794 entgegen, reicht sie an Laterna weiter und beendet sich.
import http.server, urllib.request, webbrowser, sys
LATERNA, TICKET, LOGIN = {base!r}, {ticket!r}, {login!r}
class H(http.server.BaseHTTPRequestHandler):
    done = False
    def log_message(self, *a): pass
    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        try:
            req = urllib.request.Request(LATERNA + "/api/tizen/login/callback?ticket=" + TICKET, data=body, headers={{"Content-Type": "text/plain"}})
            urllib.request.urlopen(req, timeout=30).read()
            msg, H.done = "Anmeldung an Laterna übergeben. Du kannst dieses Fenster schließen.", True
        except Exception as e:
            msg = "Fehler beim Weiterreichen an Laterna: %s" % e
        html = ("<html><head><meta charset='utf-8'></head><body style='font-family:sans-serif;background:#1f2326;color:#eee;padding:3em'>"
                "<h2>%s</h2><p><a style='color:#8f84ff' href='%s/settings#samsungtv'>Zurück zu Laterna</a></p></body></html>" % (msg, LATERNA)).encode()
        self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8"); self.send_header("Content-Length", str(len(html))); self.end_headers()
        self.wfile.write(html)
        print(msg)
try:
    srv = http.server.HTTPServer(("127.0.0.1", 4794), H)
except OSError:
    sys.exit("Port 4794 ist belegt (läuft der Helfer schon?)")
print("Laterna-Login-Helfer: Browser öffnet die Samsung-Anmeldung. Bitte dort anmelden…")
print("Falls sich kein Browser öffnet, diese Adresse aufrufen:\\n" + LOGIN)
try:
    webbrowser.open(LOGIN)
except Exception:
    pass
srv.timeout = 900
while not H.done:
    srv.handle_request()
'''
    return PlainTextResponse(script, media_type="text/plain; charset=utf-8")


# ---------------------------------------------------------------- install

def _check_tv(ip: str, user: dict) -> dict:
    return _get_tv(ip, user)


class InstallBody(BaseModel):
    ip: str
    app: str = "test"


@router.post("/api/tizen/install")
def api_install(body: InstallBody, request: Request, user: dict = Depends(auth.household_admin)):
    if body.app not in tizen.APPS:
        raise HTTPException(400, "Unbekannte App")
    _check_tv(body.ip, user)
    from .. import db
    server = (db.get_setting("tizen_server_url") or "").strip() or _lan_url(request)
    return {"job": tizen.start_install(body.ip, body.app, server)}


def _lan_url(request: Request) -> str:
    """The TV talks to Laterna inside the home network: prefer the LAN address over a public URL."""
    from .. import config, dlna
    try:
        return f"http://{dlna.lan_ip()}:{config.PORT}"
    except OSError:
        return _base(request)


def _auto_update() -> bool:
    from .. import db
    return (db.get_setting("tizen_auto_update") or "1") == "1"


class AutoBody(BaseModel):
    auto_update: bool


@router.get("/tv/app/{name}", include_in_schema=False)
def tv_app_file(name: str):
    """Code of the Samsung TV app, fetched by the installed shell at every start: UI updates without reinstalling."""
    from fastapi.responses import Response
    try:
        data = tizen.hosted_file(name)
    except FileNotFoundError:
        raise HTTPException(404)
    return Response(data, media_type="application/javascript; charset=utf-8" if name.endswith(".js") else "text/css; charset=utf-8",
                    headers={"Cache-Control": "no-cache"})


@router.post("/api/tizen/settings")
def api_tizen_settings(body: AutoBody, user: dict = Depends(auth.admin_user)):
    from .. import db
    db.set_setting("tizen_auto_update", "1" if body.auto_update else "0")
    return {"auto_update": body.auto_update}


class SelfUpdateBody(BaseModel):
    when: str = "now"     # now = install and restart the app · exit / hidden = the app is going away: install, do not relaunch
    check: bool = False   # only report whether an update is ready for this TV


@router.post("/api/tv/self-update")
def api_self_update(request: Request, body: SelfUpdateBody | None = None, user: dict = Depends(auth.current_user)):
    """Called by the Laterna TV app when the server has a newer TV app. Since TV app 1.12 the app only asks
    (check) at start and installs when it is closed or sent to the background, so nobody sees it restart.
    The TV is identified by the address the request comes from; only known TVs in the home network are updated."""
    body = body or SelfUpdateBody()
    ip = request.client.host if request.client else ""
    tv = next((t for t in tizen.tvs() if t["ip"] == ip and not t.get("remote")), None)
    if not tv:
        # TVs outside the server's network can only be updated by running the helper again
        space = tizen.user_space(user)
        if any(t.get("remote") and tizen.tv_space(t) == space for t in tizen.tvs()):
            return {"ok": False, "reason": "remote"}
        return {"ok": False, "reason": "unknown_tv"}
    if not _auto_update():
        return {"ok": False, "reason": "disabled"}
    inst = (tv.get("apps") or {}).get("laterna")
    if not inst:  # unknown which app is on the TV (e.g. connected again): never replace it automatically
        return {"ok": False, "reason": "unknown"}
    if tizen.install_current(inst):
        return {"ok": False, "reason": "current"}
    if tv.get("auto_failed") == tizen.TVAPP_VERSION:
        return {"ok": False, "reason": "failed"}
    if not tizen.certs_cover(tv["duid"], tizen.tv_space(tv)):
        return {"ok": False, "reason": "certificate"}
    if not tizen.probe_port(ip, timeout=2):
        return {"ok": False, "reason": "developer_mode"}
    if body.check:
        return {"ok": True, "pending": True, "version": tizen.TVAPP_VERSION, "installed": inst.get("version")}
    deferred = body.when in ("exit", "hidden")
    job = tizen.running_job(ip)
    if not job:
        from .. import db, events
        server = (db.get_setting("tizen_server_url") or "").strip() or _lan_url(request)
        job = tizen.start_install(ip, "laterna", server, auto=True, launch=not deferred, delay=4.0 if deferred else 10.0)  # "now": the TV shows its update screen for a readable moment
        events.record("server", f"Samsung-TV {ip}: Laterna-App wird auf {tizen.TVAPP_VERSION} aktualisiert"
                      + (" (im Hintergrund, App wurde beendet)" if deferred else " (App startet neu)"))
    return {"ok": True, "job": job, "version": tizen.TVAPP_VERSION, "deferred": deferred}


@router.get("/api/tizen/jobs/{job_id}")
def api_job(job_id: str, user: dict = Depends(tv_user)):
    j = tizen.job(job_id)
    if not j:
        raise HTTPException(404)
    _get_tv(j["ip"], user)
    return j


@router.post("/api/tizen/uninstall")
async def api_uninstall(body: InstallBody, user: dict = Depends(auth.household_admin)):
    tv = _check_tv(body.ip, user)
    if not auth.is_household_admin(user) and tv.get("added_by") != user["id"]:
        raise HTTPException(403, "Löschen kann die App nur, wer den Fernseher eingerichtet hat, oder ein Admin")
    try:
        return {"output": await asyncio.to_thread(tizen.uninstall, body.ip, body.app)}
    except tizen.SdbError as e:
        raise HTTPException(400, str(e))


# ---------------------------------------------------------------- remote install (TV outside the server's network)

def _public_base(request: Request) -> str:
    """The helper and the TV app reach Laterna from outside: prefer the public address."""
    from .. import db
    return (db.get_setting("public_url") or "").rstrip("/") or _base(request)


@router.post("/api/tizen/remote")
def api_remote_start(request: Request, user: dict = Depends(tv_user)):
    t = tizen.new_ticket(tizen.user_space(user), user["id"])
    base = _public_base(request)
    return {"ticket": t,
            "windows": _ps_command(f"{base}/tizen/remote.ps1?ticket={t}"),
            "unix": f"python3 -c \"$(curl -fsSL '{base}/tizen/remote.py?ticket={t}')\""}


@router.post("/api/tizen/remote/{ticket}/begin", include_in_schema=False)
def api_remote_begin(ticket: str, body: IpBody, request: Request):
    """Called by the helper (no Laterna session there): the one-time ticket authorizes it."""
    _check_ticket(ticket)
    if not _private_ip(body.ip.strip()):
        raise HTTPException(400, "Bitte die IP-Adresse des Fernsehers im Heimnetz angeben")
    try:
        tizen.remote_begin(ticket, body.ip.strip(), _public_base(request))
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


class PollBody(BaseModel):
    up: str = ""
    closed: bool = False
    log_from: int = 0


@router.post("/api/tizen/remote/{ticket}/poll", include_in_schema=False)
def api_remote_poll(ticket: str, body: PollBody):
    import base64
    sess = tizen.remote_session(ticket)
    if not sess:
        raise HTTPException(404, "Keine laufende Installation")
    try:
        up = base64.b64decode(body.up) if body.up else b""
    except ValueError:
        raise HTTPException(400, "Ungültige Daten")
    down, finished = sess["relay"].exchange(up, body.closed)
    return {"down": base64.b64encode(down).decode(), "finished": finished, "status": sess["status"], "log": sess["log"][body.log_from:]}


@router.get("/api/tizen/remote/{ticket}/login", include_in_schema=False)
def api_remote_login_status(ticket: str):
    st = tizen.ticket_status(ticket)
    if not st:
        raise HTTPException(404, "Ticket abgelaufen")
    return st


@router.get("/tizen/remote.py", include_in_schema=False)
def remote_py(ticket: str, request: Request):
    _check_ticket(ticket)
    from ..tizen_helper import remote_py as script
    return PlainTextResponse(script(_public_base(request), ticket, tizen.login_url()), media_type="text/plain; charset=utf-8")


@router.get("/tizen/remote.ps1", include_in_schema=False)
def remote_ps1(ticket: str, request: Request):
    _check_ticket(ticket)
    from ..tizen_helper import remote_ps1 as script
    return PlainTextResponse(script(_public_base(request), ticket, tizen.login_url()), media_type="text/plain; charset=utf-8")
