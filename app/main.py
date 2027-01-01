"""Laterna application entry point."""
import gzip
import ipaddress
import json
import logging
import threading
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from . import __version__, auth, config, db, ffmpeg, langverify, metadata, names, oauth, scanner, serverconf, shares, streaming
from .api.routes import router as api_router
from .api.me import router as me_router
from .api.dlna import router as dlna_router
from .api.tizen import router as tizen_router
from .api.desktop import router as desktop_router
from .api.jellyfin import router as jellyfin_router
from .api.offline import router as offline_router
from .api.backup import router as backup_router
from .api.discover import router as discover_router

logging.basicConfig(level=getattr(logging, config.LOG_LEVEL.upper(), logging.INFO),
                    format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("laterna")
from . import logbuffer  # noqa: E402
logbuffer.install()

BASE = Path(__file__).parent / "web"
templates = Jinja2Templates(directory=str(BASE / "templates"))
_stop = threading.Event()


def _scheduler() -> None:
    from . import serverconf
    last_scan = time.time() if config.SCAN_ON_STARTUP else 0
    if config.SCAN_ON_STARTUP:
        scanner.scan_async(scheduled=True)
    signatures: dict[int, str] = {}
    unit_sigs: dict[int, dict[str, str]] = {}
    last_check = time.time()
    while not _stop.is_set():
        _stop.wait(60)
        streaming.cleanup()
        try:
            from . import maintenance
            maintenance.tick()
        except Exception:  # noqa: BLE001
            log.exception("Wartung")
        try:
            from . import backup
            backup.tick()
        except Exception:  # noqa: BLE001
            log.exception("Sicherung")
        try:
            from . import playcheck
            playcheck.resume()  # gründliche Prüfung, die ein Neustart/Update unterbrochen hat, fortsetzen
        except Exception:  # noqa: BLE001
            log.exception("Abspiel-Check fortsetzen")
        try:
            from . import artrotate
            artrotate.tick()  # wechselnde Bilder: alle x Tage ein neues Poster/Hintergrund
        except Exception:  # noqa: BLE001
            log.exception("Wechselnde Bilder")
        try:
            from . import segments
            segments.resume()  # ebenso eine unterbrochene Intro-/Abspann-Erkennung
        except Exception:  # noqa: BLE001
            log.exception("Intro-Erkennung fortsetzen")
        try:
            hours = serverconf.get("scan_interval_hours")
            if serverconf.get("scan_periodic") and hours > 0 and time.time() - last_scan > hours * 3600:
                last_scan = time.time()
                scanner.scan_async(scheduled=True)
            elif serverconf.get("scan_auto_changes") and time.time() - last_check >= 55 and not scanner.scan_state["running"]:
                # change detection every minute: folder modification times (works on SMB/NFS where inotify does not).
                # Films/series: per movie/show folder incl. its season folders -> only that folder is rescanned.
                last_check = time.time()
                changed = []
                for lib in db.q("SELECT * FROM libraries"):
                    if not scanner.library_options(lib)["auto_scan"]:
                        continue
                    if lib["type"] in ("tv", "movie"):
                        units = scanner.unit_signatures(lib["id"])
                        if units is None:
                            continue  # share offline: keep the old state, don't flag everything as changed
                        old = unit_sigs.get(lib["id"])
                        unit_sigs[lib["id"]] = units
                        if old is not None:
                            diff = sorted(u for u in set(old) | set(units) if old.get(u) != units.get(u))
                            if diff:
                                log.info("Änderungen erkannt in %s", ", ".join(os.path.basename(u) for u in diff[:10]))
                                scanner.queue_units(lib["id"], diff)
                        continue
                    sig = scanner.folder_signature(lib["id"])
                    if lib["id"] in signatures and signatures[lib["id"]] != sig:
                        changed.append(lib["id"])
                    signatures[lib["id"]] = sig
                if changed:
                    log.info("Änderungen erkannt, scanne Mediatheken %s", changed)
                    scanner.scan_many_async(changed)
        except Exception:  # noqa: BLE001
            log.exception("Scheduler-Fehler")


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init()
    scanner.resort_titles()  # sort titles follow the title on screen (shows sorted by folder name until 0.94.2)
    scanner.ensure_initial_libraries()
    shares.probe_sweep(all_=True)  # leftovers of the share browser from a previous run
    shares.mount_all()  # before the first scan, so share-based libraries are reachable
    threading.Thread(target=shares.watch_loop, args=(_stop,), daemon=True, name="laterna-share-watch").start()
    from . import health  # TMDB, Sonarr, Radarr ... with a wrong key or gone: notice for the admins
    threading.Thread(target=langverify.loop, args=(_stop,), daemon=True, name="laterna-langverify").start()
    threading.Thread(target=health.loop, args=(_stop,), daemon=True, name="laterna-health").start()
    from . import discover  # Seerr: Auto-Approve only for the Hauptadmins
    threading.Thread(target=discover.seerr_loop, args=(_stop,), daemon=True, name="laterna-seerr-perms").start()
    from . import mover  # copies of a move cut off by a restart go (the originals were never touched)
    threading.Thread(target=mover.cleanup_leftovers, daemon=True, name="laterna-move-cleanup").start()
    from . import hls
    hls.reset()
    threading.Thread(target=ffmpeg.detect_hardware, daemon=True, name="laterna-hwdetect").start()
    threading.Thread(target=_scheduler, daemon=True, name="laterna-scheduler").start()
    from . import clients
    threading.Thread(target=clients.loop, daemon=True, name="laterna-clients").start()
    threading.Thread(target=metadata.related_backfill, daemon=True, name="laterna-related").start()
    threading.Thread(target=metadata.logo_backfill, daemon=True, name="laterna-logos").start()
    threading.Thread(target=metadata.title_logo_backfill, daemon=True, name="laterna-titlelogos").start()
    threading.Thread(target=metadata.arr_loop, daemon=True, name="laterna-arr").start()
    from . import completeness  # Sonarr/Lidarr lists right at the start, so the first start page never waits for them
    threading.Thread(target=lambda: completeness.annotate([{"id": 0, "type": "show"}]), daemon=True, name="laterna-completeness").start()
    log.info("Laterna %s gestartet auf Port %s (Config: %s)", __version__, config.PORT, config.CONFIG_DIR)
    from . import events, optimize
    events.record("server", f"{db.get_setting('server_name') or 'Laterna'} {__version__} gestartet, wartet auf Ereignisse.")
    optimize.start_worker()
    from . import dlna
    threading.Thread(target=dlna.start, daemon=True, name="laterna-dlna-start").start()
    if db.get_setting("restore_rescan") == "1":  # aus einer Sicherung ohne Mediathek-Inhalte: einmal alles einlesen
        db.set_setting("restore_rescan", "0")
        threading.Thread(target=scanner.scan_all, daemon=True, name="laterna-restore-scan").start()
    yield
    try:
        from . import dlna
        dlna.stop()
    except Exception:  # noqa: BLE001
        pass
    _stop.set()
    for s in streaming.active_sessions():
        streaming.stop_session(s["id"])
    shares.probe_sweep(all_=True)
    shares.unmount_all()


app = FastAPI(title="Laterna", version=__version__, lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")
app.include_router(api_router)
app.include_router(me_router)
app.include_router(dlna_router)
app.include_router(tizen_router)
app.include_router(desktop_router)
app.include_router(offline_router)
app.include_router(backup_router)
app.include_router(discover_router)
app.include_router(jellyfin_router)  # Jellyfin-compatible subset for Seerr
app.mount("/static", StaticFiles(directory=str(BASE / "static")), name="static")

CGNAT = ipaddress.ip_network("100.64.0.0/10")  # Tailscale & co. count as "home network"


def is_local_address(ip: str) -> bool:
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    if a.is_private or a.is_loopback or a.is_link_local or (a.version == 4 and a in CGNAT):
        return True
    try:
        from . import serverconf
        return serverconf.in_networks(str(a), "lan_networks")
    except Exception:  # noqa: BLE001
        return False


def remote_access_enabled() -> bool:
    v = db.get_setting("remote_access")
    return config.REMOTE_ACCESS_DEFAULT if v is None else v == "1"


class ClientAddressMiddleware:
    """Reverse proxy headers are only trusted when the direct peer is in a private network (e.g. NPM).
    The client address is the right-most public entry of X-Forwarded-For (the one our proxy appended).
    With remote access switched off, clients outside private networks get a 403."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket") and scope.get("client"):
            peer = scope["client"][0]
            headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
            if is_local_address(peer) and headers.get("x-forwarded-for"):
                chain = [h.strip() for h in headers["x-forwarded-for"].split(",") if h.strip()]
                client = next((h for h in reversed(chain) if not is_local_address(h)), chain[0] if chain else peer)
                scope = {**scope, "client": (client, scope["client"][1])}
                proto = (headers.get("x-forwarded-proto") or "").split(",")[0].strip()
                if proto in ("http", "https") and scope["type"] == "http":
                    scope["scheme"] = proto
            path = scope.get("path", "")
            if not path.startswith("/api/health") and not is_local_address(scope["client"][0]):
                try:
                    allowed = remote_access_enabled()
                except Exception:  # noqa: BLE001  (database not ready yet)
                    allowed = True
                if not allowed:
                    resp = PlainTextResponse("Zugriff von außerhalb des Heimnetzes ist auf diesem Laterna-Server deaktiviert.", status_code=403)
                    await resp(scope, receive, send)
                    return
        await self.inner(scope, receive, send)


from fastapi.middleware.cors import CORSMiddleware  # noqa: E402

# The Samsung TV app runs from its own origin. It authenticates with the X-Laterna-Token header, never with cookies
# (allow_credentials=False), so cross-origin access cannot ride on a browser login.
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=False, allow_methods=["*"],
                   allow_headers=["Content-Type", "X-Laterna-Token", "Range"], expose_headers=["Content-Range", "Content-Length", "X-Laterna-Session"])
app.add_middleware(ClientAddressMiddleware)


class TextGzipMiddleware:
    """gzip for JSON and text answers only (2026-11-23: the start page is ~490 KB of JSON, a tenth of that gzipped -
    matters for TVs, phones on mobile data and remote access). Starlette's GZipMiddleware (0.41) would also compress
    video, audio and range responses, which breaks seeking; anything else passes through untouched."""
    TYPES = ("application/json", "text/html", "text/css", "text/plain", "text/xml", "application/xml",
             "application/javascript", "text/javascript", "image/svg+xml", "application/manifest+json")

    def __init__(self, app, minimum_size: int = 1400, level: int = 5) -> None:
        self.app, self.minimum_size, self.level = app, minimum_size, level

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or b"gzip" not in dict(scope.get("headers") or []).get(b"accept-encoding", b""):
            return await self.app(scope, receive, send)
        start, chunks, passthrough = None, [], False

        async def wrapped(msg):
            nonlocal start, passthrough
            if msg["type"] == "http.response.start":
                h = {k.lower(): v for k, v in msg.get("headers") or []}
                ct = h.get(b"content-type", b"").decode("latin-1").lower()
                if (msg["status"] != 200 or b"content-encoding" in h or b"content-range" in h
                        or not ct.startswith(self.TYPES)):
                    passthrough = True
                    await send(msg)
                else:
                    start = msg
                return
            if passthrough or msg["type"] != "http.response.body":
                await send(msg)
                return
            chunks.append(msg.get("body", b""))
            if msg.get("more_body"):
                return  # JSON/text answers are small enough to collect
            body = b"".join(chunks)
            headers = [(k, v) for k, v in start.get("headers") or [] if k.lower() != b"content-length"]
            if len(body) >= self.minimum_size:
                body = gzip.compress(body, self.level)
                headers += [(b"content-encoding", b"gzip"), (b"vary", b"Accept-Encoding")]
            await send({**start, "headers": headers + [(b"content-length", str(len(body)).encode())]})
            await send({"type": "http.response.body", "body": body})

        await self.app(scope, receive, wrapped)


app.add_middleware(TextGzipMiddleware)


class CookieRenewMiddleware:
    """A sign-in in use was given a new lifetime (auth.current_user): the browser's cookie gets it too. Plain ASGI, so
    streamed video is passed on untouched."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def send_renewed(msg):
            if msg["type"] == "http.response.start":
                token = (scope.get("state") or {}).get("renew_cookie")
                if token:
                    from starlette.requests import Request as _Req
                    from starlette.responses import Response as _Resp
                    from . import serverconf
                    r = _Resp()
                    r.set_cookie(auth.COOKIE_NAME, token, max_age=serverconf.session_seconds(), httponly=True, samesite="lax",
                                 secure=serverconf.secure_cookie(_Req(scope)))
                    msg = {**msg, "headers": list(msg.get("headers") or []) + [h for h in r.raw_headers if h[0] == b"set-cookie"]}
            await send(msg)
        await self.app(scope, receive, send_renewed)


app.add_middleware(CookieRenewMiddleware)


def base_url(request: Request) -> str:
    """Public address for links and OAuth redirects: setting public_url, else the address the browser used."""
    return (db.get_setting("public_url") or str(request.base_url)).rstrip("/")


def user_prefs(user: dict) -> dict:
    try:
        return json.loads(user.get("prefs") or "{}")
    except ValueError:
        return {}


def _asset_rev() -> str:
    """Version plus the newest change of the web files: ?v= in the page changes with every edit, so no browser keeps an
    old script after an update - not even when files changed under the same version (development)."""
    try:
        static = Path(__file__).parent / "web" / "static"
        return f"{__version__}-{max(int(f.stat().st_mtime) for f in static.iterdir() if f.is_file()):x}"
    except (OSError, ValueError):
        return __version__


ASSET_REV = _asset_rev()


def _render(request: Request, name: str, **ctx) -> HTMLResponse:
    user = auth.resolve_user(request)
    ctx.update({"request": request, "user": auth.public_user(user) if user else None,
                "prefs": user_prefs(user) if user else {}, "providers": oauth.status(),
                "password_rules": [label for _, label, _ in auth.PASSWORD_RULES],
                "server_name": db.get_setting("server_name") or "Laterna", "version": ASSET_REV,
                "downloads_shared": db.get_setting("downloads_shared") == "1"})
    if user and "startscreen" not in ctx:
        from .api.me import startscreen
        ctx["startscreen"] = startscreen(user)
    return templates.TemplateResponse(request, name, ctx)


def _guard(request: Request):
    """Redirect to setup/login/password change when needed. Returns a response or None."""
    if auth.user_count() == 0:
        return RedirectResponse("/setup", status_code=303)
    user = auth.resolve_user(request)
    from urllib.parse import quote
    nxt = quote(request.url.path + (f"?{request.url.query}" if request.url.query else ""), safe="/")  # keep e.g. /link?code=… through the login
    if not user:
        return RedirectResponse(f"/login?next={nxt}", status_code=303)
    if user.get("must_change_password") and request.url.path != "/password":
        return RedirectResponse(f"/password?next={nxt}", status_code=303)
    if request.url.path not in ("/rename", "/logout", "/switch") and names.offending(user):
        # the name of the signed-in profile is blocked since: the others in the household stay usable, so first "Wer schaut
        # gerade?" - choosing this profile there leads to the rename; alone in the household it goes there directly
        others = len(auth.household_members(user)) > 1
        return RedirectResponse("/switch?rename=1" if others else f"/rename?next={nxt}", status_code=303)
    if request.url.path == "/":
        # first-run flow: server setup (admins), then the per-user web setup
        if user["is_admin"] and db.get_setting("setup_done") != "1":
            return RedirectResponse("/setup/server", status_code=303)
        if not user_prefs(user).get("web_setup_done"):
            return RedirectResponse("/setup/web", status_code=303)
    return None


PENDING_COOKIE = "laterna_2fa"


def _login_response(request: Request, user_id: int, target: str, skip_2fa: bool = False) -> RedirectResponse:
    """Session cookie + redirect. Users with two-factor authentication first get the code prompt."""
    target = target if target.startswith("/") else "/"
    user = db.q1("SELECT totp_enabled FROM users WHERE id = ?", (user_id,))
    if user and user["totp_enabled"] and not skip_2fa:
        import secrets as _s
        pending = _s.token_urlsafe(32)
        db.ex("DELETE FROM pending_logins WHERE created_at < ?", (db.now() - 300,))
        db.ex("INSERT INTO pending_logins(token, user_id, next, created_at) VALUES(?,?,?,?)", (pending, user_id, target, db.now()))
        resp = RedirectResponse("/login/2fa", status_code=303)
        resp.set_cookie(PENDING_COOKIE, pending, max_age=300, httponly=True, samesite="lax", secure=serverconf.secure_cookie(request))
        return resp
    token = auth.create_session(user_id, request)
    resp = RedirectResponse(target, status_code=303)
    resp.set_cookie(auth.COOKIE_NAME, token, max_age=serverconf.session_seconds(), httponly=True, samesite="lax", secure=serverconf.secure_cookie(request))
    resp.delete_cookie(PENDING_COOKIE)
    return resp


def _pending(request: Request) -> dict | None:
    t = request.cookies.get(PENDING_COOKIE)
    row = db.q1("SELECT * FROM pending_logins WHERE token = ?", (t or "",)) if t else None
    if row and row["created_at"] < db.now() - 300:
        db.ex("DELETE FROM pending_logins WHERE token = ?", (t,))
        return None
    return row


@app.get("/login/2fa", response_class=HTMLResponse, include_in_schema=False)
def login_2fa_page(request: Request):
    if not _pending(request):
        return RedirectResponse("/login", status_code=303)
    return _render(request, "twofa.html")


@app.post("/login/2fa", include_in_schema=False)
def login_2fa_submit(request: Request, code: str = Form(...)):
    p = _pending(request)
    if not p:
        return _render(request, "login.html", error="Anmeldung abgelaufen, bitte erneut anmelden", next="/")
    user = db.q1("SELECT * FROM users WHERE id = ?", (p["user_id"],))
    if not user or not auth.totp_verify(user["totp_secret"], code):
        db.ex("UPDATE pending_logins SET attempts = attempts + 1 WHERE token = ?", (p["token"],))
        if p["attempts"] + 1 >= 5:
            db.ex("DELETE FROM pending_logins WHERE token = ?", (p["token"],))
            return _render(request, "login.html", error="Zu viele falsche Codes, bitte erneut anmelden", next="/")
        return _render(request, "twofa.html", error="Code ungültig, bitte erneut versuchen")
    db.ex("DELETE FROM pending_logins WHERE token = ?", (p["token"],))
    return _login_response(request, user["id"], p["next"] or "/", skip_2fa=True)


@app.get("/setup", response_class=HTMLResponse, include_in_schema=False)
def setup_page(request: Request):
    if auth.user_count() > 0:
        user = auth.resolve_user(request)
        return RedirectResponse("/setup/server" if user and user["is_admin"] else "/login", status_code=303)
    return _render(request, "setup.html")


@app.post("/setup", include_in_schema=False)
def setup_submit(request: Request, email: str = Form(...), password: str = Form(...)):
    """The first account gets admin rights. User name is the e-mail address."""
    if auth.user_count() > 0:
        return RedirectResponse("/login", status_code=303)
    email = email.strip().lower()
    if not auth.valid_email(email):
        return _render(request, "setup.html", error="Bitte eine gültige E-Mail-Adresse eingeben", email=email)
    try:
        auth.check_password_policy(password)
        uid = auth.create_user(email, password, is_admin=True, email=email)
    except ValueError as e:
        return _render(request, "setup.html", error=str(e), email=email)
    return _login_response(request, uid, "/setup/server")


@app.get("/setup/server", response_class=HTMLResponse, include_in_schema=False)
def setup_server_page(request: Request):
    user = auth.resolve_user(request)
    if auth.user_count() == 0:
        return RedirectResponse("/setup", status_code=303)
    if not user:
        return RedirectResponse("/login?next=/setup/server", status_code=303)
    if not user["is_admin"]:
        return RedirectResponse("/", status_code=303)
    return _render(request, "wizard.html", page="wizard", remote_access=remote_access_enabled(),
                   public_url=db.get_setting("public_url") or "")


@app.get("/setup/web", response_class=HTMLResponse, include_in_schema=False)
def setup_web_page(request: Request):
    user = auth.resolve_user(request)
    if not user:
        return RedirectResponse("/login?next=/setup/web", status_code=303)
    return _render(request, "wizard.html", page="websetup")


# ---------------------------------------------------------------- Google / Apple

@app.get("/auth/{provider}/start", include_in_schema=False)
def oauth_start(request: Request, provider: str, next: str = "/", link: bool = False):
    if provider not in oauth.PROVIDERS:
        return RedirectResponse("/login", status_code=303)
    user = auth.resolve_user(request) if link else None
    try:
        url = oauth.start(provider, base_url(request), next, user["id"] if user else None)
    except oauth.OAuthError as e:
        return _auth_error(request, str(e))
    return RedirectResponse(url, status_code=303)


def _auth_error(request: Request, message: str) -> HTMLResponse:
    return _render(request, "setup.html" if auth.user_count() == 0 else "login.html", error=message, next="/")


async def _oauth_callback(request: Request, provider: str, params: dict) -> HTMLResponse | RedirectResponse:
    if provider not in oauth.PROVIDERS:
        return RedirectResponse("/login", status_code=303)
    if params.get("error"):
        return _auth_error(request, "Anmeldung abgebrochen" if params["error"] in ("access_denied", "user_cancelled_authorize") else f"Anmeldung fehlgeschlagen: {params['error']}")
    import anyio
    try:
        r = await anyio.to_thread.run_sync(oauth.finish, provider, params.get("state", ""), params.get("code", ""), base_url(request))
    except oauth.OAuthError as e:
        return _auth_error(request, str(e))
    label = oauth.PROVIDERS[provider]["label"]
    ident = db.q1("SELECT user_id FROM user_identities WHERE provider = ? AND subject = ?", (provider, r["subject"]))
    if r["link_user_id"]:  # "connect account" from the account settings
        if ident and ident["user_id"] != r["link_user_id"]:
            return _auth_error(request, f"Dieses {label}-Konto ist bereits mit einem anderen Benutzer verknüpft")
        auth.link_identity(provider, r["subject"], r["link_user_id"], r["email"])
        return RedirectResponse("/settings?linked=" + provider, status_code=303)
    if ident:
        user_id = ident["user_id"]
    else:
        if not r["email"] or not r["email_verified"]:
            return _auth_error(request, f"{label} hat keine bestätigte E-Mail-Adresse übermittelt")
        existing = db.q1("SELECT id FROM users WHERE lower(email) = ? OR lower(username) = ? ORDER BY id LIMIT 1", (r["email"], r["email"]))
        if existing:
            user_id = existing["id"]
        elif auth.user_count() == 0:
            user_id = auth.create_external_user(r["email"], is_admin=True)
            r["next"] = "/setup/server"
        else:
            return _auth_error(request, f"Für {r['email']} gibt es auf diesem Server kein Konto. Bitte den Administrator, dich einzuladen.")
        auth.link_identity(provider, r["subject"], user_id, r["email"])
    return _login_response(request, user_id, r["next"])


@app.get("/auth/{provider}/callback", include_in_schema=False)
async def oauth_callback_get(request: Request, provider: str):
    return await _oauth_callback(request, provider, dict(request.query_params))


@app.post("/auth/{provider}/callback", include_in_schema=False)
async def oauth_callback_post(request: Request, provider: str):
    """Apple answers with response_mode=form_post."""
    form = await request.form()
    return await _oauth_callback(request, provider, {k: str(v) for k, v in form.items()})


@app.get("/login", response_class=HTMLResponse, include_in_schema=False)
def login_page(request: Request, next: str = "/"):
    if auth.user_count() == 0:
        return RedirectResponse("/setup", status_code=303)
    return _render(request, "login.html", next=next)


@app.post("/login", include_in_schema=False)
def login_submit(request: Request, username: str = Form(...), password: str = Form(...), next: str = Form("/")):
    user = auth.authenticate(username, password)
    if not user:
        return _render(request, "login.html", error="Falsche Zugangsdaten", next=next, login=username)
    target = next if next.startswith("/") else "/"
    if user.get("must_change_password"):
        target = f"/password?next={target}"
    return _login_response(request, user["id"], target)


# ---------------------------------------------------------------- forgotten password (e-mail link, "I am human" check)

@app.get("/api/pow", include_in_schema=False)
def api_pow(request: Request):
    from . import pwreset
    ip = request.client.host if request.client else "?"
    if not pwreset.rate_ok("pow:" + ip, 30, 600):
        return PlainTextResponse("Zu viele Anfragen, bitte später erneut versuchen", status_code=429)
    return pwreset.challenge()


@app.get("/forgot", response_class=HTMLResponse, include_in_schema=False)
def forgot_page(request: Request):
    from . import mail
    return _render(request, "forgot.html", mail_ok=mail.configured())


@app.post("/forgot", include_in_schema=False)
def forgot_submit(request: Request, login: str = Form(""), website: str = Form(""), pow_salt: str = Form(""), pow_expires: int = Form(0),
                  pow_signature: str = Form(""), pow_nonce: str = Form("")):
    from . import events, mail, pwreset
    ip = request.client.host if request.client else "?"
    if website:  # honeypot field, invisible for people
        return _render(request, "forgot.html", sent=True, mail_ok=True)
    if not pwreset.verify(pow_salt, pow_expires, pow_signature, pow_nonce):
        return _render(request, "forgot.html", mail_ok=mail.configured(), login=login, error="Bitte bestätige zuerst „Ich bin kein Roboter“.")
    if not pwreset.rate_ok("forgot:" + ip, 5, 900):
        return _render(request, "forgot.html", mail_ok=mail.configured(), login=login, error="Zu viele Versuche. Bitte in ein paar Minuten erneut versuchen.")
    user = auth.find_user(login) if login.strip() else None
    # same answer whether or not the account exists; the mail goes out in the background (no timing hint either)
    if (user and user.get("email") and not user.get("is_managed") and user["password_hash"] != "!external"
            and mail.configured() and pwreset.rate_ok(f"forgot-user:{user['id']}", 3, 3600)):
        token = pwreset.create_token(user["id"])
        subject, body = pwreset.mail_text(user.get("full_name") or user["username"], f"{base_url(request)}/reset?token={token}",
                                          db.get_setting("server_name") or "Laterna")

        def send():
            try:
                mail.send(user["email"], subject, body)
                events.record("user", f"Link zum Zurücksetzen des Passworts an {user['username']} geschickt")
            except Exception as e:  # noqa: BLE001
                log.warning("Passwort-Mail an %s fehlgeschlagen: %s", user["username"], e)
        threading.Thread(target=send, daemon=True).start()
    return _render(request, "forgot.html", sent=True, mail_ok=True)


@app.get("/reset", response_class=HTMLResponse, include_in_schema=False)
def reset_page(request: Request, token: str = ""):
    from . import pwreset
    if not pwreset.token_user(token):
        return _render(request, "reset.html", invalid=True)
    return _render(request, "reset.html", token=token)


@app.post("/reset", include_in_schema=False)
def reset_submit(request: Request, token: str = Form(""), password: str = Form(...), password2: str = Form(...)):
    from . import events, pwreset
    uid = pwreset.token_user(token)
    if not uid:
        return _render(request, "reset.html", invalid=True)
    if password != password2:
        return _render(request, "reset.html", token=token, error="Die Passwörter stimmen nicht überein")
    missing = auth.password_problems(password)
    if missing:
        return _render(request, "reset.html", token=token, error="Es fehlt: " + ", ".join(missing))
    auth.set_password(uid, password, must_change=False)
    pwreset.consume(token)
    db.ex("DELETE FROM sessions WHERE user_id = ?", (uid,))  # signed out everywhere: whoever knew the old password is out
    events.record("user", "Passwort über den E-Mail-Link zurückgesetzt")
    return _render(request, "login.html", next="/", info="Dein Passwort wurde geändert. Bitte melde dich jetzt an.")


@app.get("/password", response_class=HTMLResponse, include_in_schema=False)
def password_page(request: Request, next: str = "/"):
    user = auth.resolve_user(request)
    if not user:
        return RedirectResponse("/login?next=/password", status_code=303)
    return _render(request, "password.html", next=next, forced=bool(user.get("must_change_password")))


@app.post("/password", include_in_schema=False)
def password_submit(request: Request, password: str = Form(...), password2: str = Form(...), next: str = Form("/")):
    user = auth.resolve_user(request)
    if not user:
        return RedirectResponse("/login?next=/password", status_code=303)
    forced = bool(user.get("must_change_password"))
    if password != password2:
        return _render(request, "password.html", next=next, forced=forced, error="Die Passwörter stimmen nicht überein")
    missing = auth.password_problems(password)
    if missing:
        return _render(request, "password.html", next=next, forced=forced, error="Es fehlt: " + ", ".join(missing))
    auth.set_password(user["id"], password, must_change=False)
    return RedirectResponse(next if next.startswith("/") else "/", status_code=303)


@app.get("/rename", response_class=HTMLResponse, include_in_schema=False)
def rename_page(request: Request, next: str = "/"):
    """The name of this user or profile is on the block list (added later): a new one has to be chosen before anything else."""
    user = auth.resolve_user(request)
    if not user:
        return RedirectResponse("/login?next=/rename", status_code=303)
    bad = names.offending(user)
    if not bad:
        return RedirectResponse(next if next.startswith("/") else "/", status_code=303)
    return _render(request, "rename.html", next=next, bad=bad)


@app.post("/rename", include_in_schema=False)
def rename_submit(request: Request, name: str = Form(...), next: str = Form("/")):
    user = auth.resolve_user(request)
    if not user:
        return RedirectResponse("/login?next=/rename", status_code=303)
    bad = names.offending(user)
    if not bad:
        return RedirectResponse(next if next.startswith("/") else "/", status_code=303)
    err = names.apply_rename(user, name)
    if err:
        return _render(request, "rename.html", next=next, bad=bad, error=err)
    events.record("user", f"„{bad}“ hat sich in „{name.strip()}“ umbenannt (Name war gesperrt)")
    return RedirectResponse(next if next.startswith("/") else "/", status_code=303)


@app.get("/logout", include_in_schema=False)
def logout(request: Request):
    token = request.cookies.get(auth.COOKIE_NAME)
    if token:
        auth.delete_session(token)
    resp = RedirectResponse("/login", status_code=303)
    resp.delete_cookie(auth.COOKIE_NAME)
    return resp


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def home(request: Request):
    return _guard(request) or _render(request, "page.html", page="home")


@app.get("/library/{lib_id}", response_class=HTMLResponse, include_in_schema=False)
def library_page(request: Request, lib_id: int):
    return _guard(request) or _render(request, "page.html", page="library", page_id=lib_id)


@app.get("/item/{item_id}", response_class=HTMLResponse, include_in_schema=False)
def item_page(request: Request, item_id: int):
    return _guard(request) or _render(request, "page.html", page="item", page_id=item_id)


@app.get("/play/{item_id}", response_class=HTMLResponse, include_in_schema=False)
def play_page(request: Request, item_id: int):
    return _guard(request) or _render(request, "player.html", page="player", page_id=item_id)


@app.get("/switch", response_class=HTMLResponse, include_in_schema=False)
def switch_page(request: Request):
    return _guard(request) or _render(request, "page.html", page="switch")


@app.get("/person/{person_id}", response_class=HTMLResponse, include_in_schema=False)
def person_page(request: Request, person_id: int):
    return _guard(request) or _render(request, "page.html", page="person", page_id=person_id)


@app.get("/link", response_class=HTMLResponse, include_in_schema=False)
def link_page(request: Request):
    return _guard(request) or _render(request, "page.html", page="link")


@app.get("/downloads", response_class=HTMLResponse, include_in_schema=False)
def downloads_page(request: Request):
    """Downloads of the phone/tablet app, inside the normal interface (data comes from the app itself)."""
    return _guard(request) or _render(request, "page.html", page="downloads")


@app.get("/watchlist", response_class=HTMLResponse, include_in_schema=False)
def watchlist_page(request: Request):
    return _guard(request) or _render(request, "page.html", page="watchlist")


@app.get("/genre", response_class=HTMLResponse, include_in_schema=False)
def genre_page(request: Request):
    return _guard(request) or _render(request, "page.html", page="genre")


@app.get("/sender", response_class=HTMLResponse, include_in_schema=False)
def sender_page(request: Request):
    return _guard(request) or _render(request, "page.html", page="sender")


@app.get("/studio", response_class=HTMLResponse, include_in_schema=False)
def studio_page(request: Request):
    return _guard(request) or _render(request, "page.html", page="studio")


@app.get("/manifest.webmanifest", include_in_schema=False)
def manifest(request: Request):
    from fastapi.responses import JSONResponse
    name = db.get_setting("server_name") or "Laterna"
    return JSONResponse({"name": name, "short_name": name, "start_url": "/", "display": "standalone",
                         "background_color": "#1f2326", "theme_color": "#1f2326", "lang": "de",
                         "icons": [{"src": "/static/icon-256.png", "sizes": "256x256", "type": "image/png"},
                                   {"src": "/static/icon.svg", "sizes": "any", "type": "image/svg+xml"}]},
                        media_type="application/manifest+json")


@app.get("/sw.js", include_in_schema=False)
def service_worker():
    # minimal service worker: makes Laterna installable as an app, no offline caching
    return PlainTextResponse("self.addEventListener('install', e => self.skipWaiting());\n"
                             "self.addEventListener('activate', e => self.clients.claim());\n"
                             "self.addEventListener('fetch', () => {});\n", media_type="text/javascript")


@app.get("/search", response_class=HTMLResponse, include_in_schema=False)
def search_page(request: Request):
    return _guard(request) or _render(request, "page.html", page="search")


@app.get("/settings", response_class=HTMLResponse, include_in_schema=False)
def settings_page(request: Request):
    return _guard(request) or _render(request, "page.html", page="settings")
