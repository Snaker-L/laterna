"""Users, password hashing (stdlib scrypt), cookie sessions and API keys."""
import base64
import hashlib
import hmac
import secrets
from typing import Any

from fastapi import Depends, HTTPException, Request, status

from . import config, db, serverconf

COOKIE_NAME = "laterna_session"


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str) -> bool:
    try:
        algo, salt_b64, digest_b64 = stored.split("$")
        if algo != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(digest_b64)
        digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)
        return hmac.compare_digest(digest, expected)
    except Exception:
        return False


PASSWORD_RULES = (  # (key, label, check) - same list is shown in the UI
    ("length", "10 Zeichen", lambda p: len(p) >= 10),
    ("lower", "Kleinbuchstabe", lambda p: any(c.islower() for c in p)),
    ("upper", "Großbuchstabe", lambda p: any(c.isupper() for c in p)),
    ("digit", "Ziffer", lambda p: any(c.isdigit() for c in p)),
    ("special", "Sonderzeichen", lambda p: any(not c.isalnum() and not c.isspace() for c in p)),
)


def password_problems(password: str) -> list[str]:
    """Labels of the unmet password rules (empty list = password ok)."""
    return [label for _, label, check in PASSWORD_RULES if not check(password)]


def check_password_policy(password: str) -> None:
    missing = password_problems(password)
    if missing:
        raise ValueError("Passwort erfüllt nicht alle Anforderungen, es fehlt: " + ", ".join(missing))


def valid_email(email: str) -> bool:
    import re
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email or ""))


def user_count() -> int:
    return db.q1("SELECT COUNT(*) AS c FROM users")["c"]


def generate_password(length: int = 12) -> str:
    """Readable random password (no ambiguous characters) that satisfies the password rules."""
    alphabet = "abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(length - 1)) + secrets.choice("!$%&*+-=?@#")
        if not password_problems(pw):
            return pw


def create_user(username: str, password: str, is_admin: bool = False, email: str | None = None, must_change: bool = False) -> int:
    username = username.strip()
    if not username or len(password) < 4:
        raise ValueError("Benutzername leer oder Passwort zu kurz (min. 4 Zeichen)")
    return db.ex(
        "INSERT INTO users(username, password_hash, is_admin, api_key, email, must_change_password, created_at, home) VALUES(?,?,?,?,?,?,?,?)",
        (username, hash_password(password), int(is_admin), secrets.token_hex(20), (email or "").strip() or None, int(must_change), db.now(), int(is_admin)),
    )


def set_password(user_id: int, password: str, must_change: bool = False) -> None:
    if len(password) < 4:
        raise ValueError("Passwort zu kurz (min. 4 Zeichen)")
    db.ex("UPDATE users SET password_hash = ?, must_change_password = ? WHERE id = ?", (hash_password(password), int(must_change), user_id))


def find_user(login: str) -> dict | None:
    """User by user name, or by e-mail address (case-insensitive)."""
    login = login.strip()
    return db.q1("SELECT * FROM users WHERE username = ?", (login,)) or \
        (db.q1("SELECT * FROM users WHERE lower(email) = lower(?) ORDER BY id LIMIT 1", (login,)) if "@" in login else None)


def authenticate(username: str, password: str) -> dict | None:
    user = find_user(username)
    if user and user["password_hash"] and verify_password(password, user["password_hash"]):
        return user
    return None


def set_app_password(user_id: int, password: str | None) -> None:
    """App password of a household profile: only for external apps signing in through the Jellyfin API (Seerr).
    The profile itself still has no Laterna login. None/empty removes it."""
    if password:
        check_password_policy(password)
    db.ex("UPDATE users SET app_password_hash = ? WHERE id = ?", (hash_password(password) if password else None, user_id))


def authenticate_app(username: str, password: str) -> dict | None:
    """Login for external apps (Jellyfin API): normal accounts with their password, household profiles with their
    app password (looked up by profile name as well, since a profile's internal user name is not shown anywhere)."""
    user = find_user(username)
    if not user:
        user = db.q1("SELECT * FROM users WHERE is_managed = 1 AND is_guest = 0 AND lower(full_name) = lower(?) ORDER BY id LIMIT 1", (username.strip(),))
    if not user:
        return None
    if user.get("is_managed"):
        h = user.get("app_password_hash")
        return user if h and verify_password(password, h) else None
    return authenticate(user["username"], password)


def create_external_user(email: str, is_admin: bool) -> int:
    """Account for a Google/Apple login: user name = e-mail, unusable random password."""
    return db.ex(
        "INSERT INTO users(username, password_hash, is_admin, api_key, email, must_change_password, created_at, home) VALUES(?,?,?,?,?,?,?,?)",
        (email.strip().lower(), "!external", int(is_admin), secrets.token_hex(20), email.strip().lower(), 0, db.now(), int(is_admin)),
    )


def link_identity(provider: str, subject: str, user_id: int, email: str | None) -> None:
    db.ex("INSERT OR REPLACE INTO user_identities(provider, subject, user_id, email, created_at) VALUES(?,?,?,?,?)",
          (provider, subject, user_id, (email or "").lower() or None, db.now()))


def identities(user_id: int) -> list[dict]:
    return db.q("SELECT provider, email, created_at FROM user_identities WHERE user_id = ? ORDER BY provider", (user_id,))


def create_session(user_id: int, request: Request | None = None) -> str:
    token = secrets.token_urlsafe(32)
    now = db.now()
    ua = (request.headers.get("user-agent") or "")[:300] if request else None
    ip = request.client.host if request and request.client else None
    db.ex(
        "INSERT INTO sessions(token, user_id, created_at, expires_at, user_agent, ip, last_seen) VALUES(?,?,?,?,?,?,?)",
        (token, user_id, now, now + serverconf.session_seconds(), ua, ip, now),
    )
    if ua and ua.startswith("Seerr/"):
        prune_seerr(user_id)
    return token


def prune_seerr(user_id: int | None = None) -> None:
    """Seerr signs in anew on every "Mit Jellyfin anmelden" - keep only its newest session per user, not a pile of them."""
    db.ex("""DELETE FROM sessions WHERE user_agent LIKE 'Seerr/%' AND (? IS NULL OR user_id = ?) AND token NOT IN (
               SELECT token FROM (SELECT token, ROW_NUMBER() OVER (PARTITION BY user_id ORDER BY created_at DESC) rn
                                  FROM sessions WHERE user_agent LIKE 'Seerr/%') WHERE rn = 1)""", (user_id, user_id))


def session_id(token: str) -> str:
    """Public id of a session (never expose the token itself)."""
    return hashlib.sha256(token.encode()).hexdigest()[:16]


# ---------------------------------------------------------------- two-factor authentication (TOTP, RFC 6238)

def totp_new_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _totp_at(secret: str, counter: int) -> str:
    key = base64.b32decode(secret + "=" * (-len(secret) % 8), casefold=True)
    h = hmac.new(key, counter.to_bytes(8, "big"), hashlib.sha1).digest()
    o = h[-1] & 0x0F
    return f"{(int.from_bytes(h[o:o + 4], 'big') & 0x7FFFFFFF) % 1000000:06d}"


def totp_verify(secret: str, code: str, window: int = 1) -> bool:
    import time
    code = "".join(c for c in (code or "") if c.isdigit())
    if len(code) != 6 or not secret:
        return False
    now = int(time.time() // 30)
    return any(hmac.compare_digest(_totp_at(secret, now + d), code) for d in range(-window, window + 1))


def totp_uri(secret: str, account: str, issuer: str) -> str:
    from urllib.parse import quote
    return f"otpauth://totp/{quote(issuer)}:{quote(account)}?secret={secret}&issuer={quote(issuer)}&digits=6&period=30"


def delete_session(token: str) -> None:
    db.ex("DELETE FROM sessions WHERE token = ?", (token,))


# Households: "main" is the server's household (Laterna Home, run by the admins). Every other account with its own
# login runs its own household "u<id>" and may add profiles to it (users.home_owner = that account).
def household(user: dict) -> str:
    if user.get("home"):  # admins of another household stay there (user wish 2026-11-21), Laterna Home = home = 1
        return "main"
    if user.get("home_owner"):
        return f"u{user['home_owner']}"
    return f"u{user['id']}"


def household_owner(user: dict) -> bool:
    """Runs a household of its own (outside Laterna Home): may create and manage profiles there."""
    return not (user.get("home") or user.get("is_managed") or user.get("is_guest") or user.get("home_owner"))


def household_name(key: str, owner_name: str | None = None) -> str:
    """Name of a household: the one given in the settings, else "Laterna Home" / "Haushalt von <owner>"."""
    row = db.q1("SELECT name FROM households WHERE key = ?", (key,))
    if row and row["name"]:
        return row["name"]
    if key == "main":
        return "Laterna Home"
    if owner_name is None:
        o = db.q1("SELECT username, full_name FROM users WHERE id = ?", (int(key[1:]),))
        owner_name = (o["full_name"] or o["username"]) if o else "?"
    return f"Haushalt von {owner_name}"


def household_members(user: dict) -> list[dict]:
    hh = household(user)
    if hh == "main":
        return db.q("SELECT * FROM users WHERE home = 1 ORDER BY COALESCE(home_position, 1000000), is_admin DESC, is_guest, username")
    owner = int(hh[1:])
    return db.q("SELECT * FROM users WHERE id = ? OR home_owner = ? ORDER BY COALESCE(home_position, 1000000), (id = ?) DESC, username", (owner, owner, owner))


def public_user(user: dict) -> dict:
    return {"id": user["id"], "username": user["username"], "is_admin": bool(user["is_admin"]), "email": user.get("email"),
            "must_change_password": bool(user.get("must_change_password")),
            "has_password": user.get("password_hash") != "!external", "full_name": user.get("full_name"),
            "has_avatar": bool(user.get("has_avatar")), "totp_enabled": bool(user.get("totp_enabled")), "can_upload": bool(user.get("can_upload")), "can_discover": not user.get("no_discover"), "upload_library_id": user.get("upload_library_id"),
            "avatar_url": f"/api/users/{user['id']}/avatar?v={user.get('has_avatar') or 0}" if user.get("has_avatar") else None,
            "display_name": user.get("full_name") or user["username"].split("@")[0],
            "in_home": bool(user.get("home")) and not user.get("is_guest"), "household_owner": household_owner(user),
            "is_owner": is_owner(user), "household_admin": is_household_admin(user),
            "must_rename": _must_rename(user)}


def _must_rename(user: dict) -> str | None:
    from . import names
    return names.offending(user)


def resolve_user(request: Request) -> dict | None:
    api_key = request.headers.get("x-api-key") or request.query_params.get("api_key")
    if api_key:
        user = db.q1("SELECT * FROM users WHERE api_key = ?", (api_key,))
        if user:
            return user
    # TV apps send their device session as header (no cookies across origins), players as ?token=
    token = request.headers.get("x-laterna-token") or request.cookies.get(COOKIE_NAME) or request.query_params.get("token")
    if token:
        user = db.q1(
            "SELECT u.*, s.last_seen AS _session_seen, s.user_agent AS _session_ua, s.expires_at AS _session_exp FROM sessions s JOIN users u ON u.id = s.user_id WHERE s.token = ? AND s.expires_at > ?",
            (token, db.now()),
        )
        if user:
            seen = user.pop("_session_seen") or 0
            exp = user.pop("_session_exp", 0) or 0
            # in use = stays signed in: the lifetime counts from the last use, not from the login (renewed at most daily)
            life = serverconf.session_seconds()
            if exp < db.now() + life - 86400:
                db.ex("UPDATE sessions SET expires_at = ? WHERE token = ?", (db.now() + life, token))
                if request.cookies.get(COOKIE_NAME) == token:
                    request.state.renew_cookie = token  # the browser's cookie gets the new lifetime too (main.py)
            cur_ua = user.pop("_session_ua", None) or ""
            ua = (request.headers.get("user-agent") or "")[:300]
            ip = request.client.host if request.client else None
            # refresh the stored user agent the moment it changes (e.g. the app was updated to a new version), so the
            # device list shows the new version right away - but never overwrite a paired TV's "Laterna TV-App (model)".
            ua_changed = bool(ua) and ua != cur_ua and not cur_ua.startswith("Laterna TV-App (")
            if ua_changed:
                db.ex("UPDATE sessions SET last_seen = ?, ip = ?, user_agent = ? WHERE token = ?", (db.now(), ip, ua, token))
            elif seen < db.now() - 60:  # "zugelassene Geräte": last activity, at most once a minute
                db.ex("UPDATE sessions SET last_seen = ?, ip = ? WHERE token = ?", (db.now(), ip, token))
            user["_session"] = session_id(token)
            return user
    return _no_auth_user(request)


def _no_auth_user(request: Request) -> dict | None:
    """Clients from the networks in "Liste der IP-Adressen und Netzwerke, die keine Authentifizierung benötigen" act as the owner."""
    from . import serverconf
    ip = request.client.host if request.client else ""
    if ip and serverconf.get("no_auth_networks") and serverconf.in_networks(ip, "no_auth_networks"):
        return db.q1("SELECT * FROM users WHERE is_admin = 1 ORDER BY id LIMIT 1")
    return None


def current_user(request: Request) -> dict[str, Any]:
    user = resolve_user(request)
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Nicht angemeldet")
    return user


def admin_user(user: dict = Depends(current_user)) -> dict[str, Any]:
    if not user["is_admin"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin-Rechte erforderlich")
    return user


# ---- roles (user wish 2026-11-21): the server's host is the "Hauptadmin" (can hand that role to another account);
# whoever runs a household of their own (Jörg, Andi …) is automatically admin of THAT household only: members and
# profiles, access and age ratings, devices and TVs, dashboard/statistics and screensaver - nothing of the server.
def owner_ids() -> list[int]:
    """All Hauptadmins (user wish 2026-11-21: the role is granted additionally, not handed away). Setting
    "owner_ids" (comma list; the old single "owner_id" is still read); only accounts that are still admins count."""
    raw = db.get_setting("owner_ids") or db.get_setting("owner_id") or ""
    ids = [int(x) for x in str(raw).split(",") if x.strip().isdigit()]
    ids = [i for i in ids if db.q1("SELECT 1 FROM users WHERE id = ? AND is_admin = 1", (i,))]
    if ids:
        return ids
    r = db.q1("SELECT id FROM users WHERE is_admin = 1 AND is_managed = 0 ORDER BY id LIMIT 1")
    return [r["id"]] if r else []


def set_owner_ids(ids: list[int]) -> None:
    db.set_setting("owner_ids", ",".join(str(i) for i in dict.fromkeys(ids)))


def owner_id() -> int | None:
    ids = owner_ids()
    return ids[0] if ids else None


def is_owner(user: dict) -> bool:
    return bool(user and user.get("is_admin")) and user.get("id") in owner_ids()


def is_household_admin(user: dict) -> bool:
    """Admin of the whole server, or of the own household: whoever runs it, plus every member made household admin
    (users.hh_admin, user wish 2026-11-21: a household can have several admins)."""
    if user.get("is_admin") or household_owner(user):
        return True
    return bool(user.get("hh_admin")) and not user.get("is_guest") and household(user) != "main"


def household_owner_id(user: dict) -> int | None:
    """The account a household outside Laterna Home belongs to (None for Laterna Home)."""
    hh = household(user)
    return None if hh == "main" else int(hh[1:])


def household_admin(user: dict = Depends(current_user)) -> dict[str, Any]:
    if not is_household_admin(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admin-Rechte für den Haushalt erforderlich")
    return user


def owner_user(user: dict = Depends(current_user)) -> dict[str, Any]:
    if not is_owner(user):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Nur der Hauptadmin darf das")
    return user


def scope_ids(user: dict) -> set[int] | None:
    """Accounts this admin is responsible for: None = everyone (server admin), else the own household's members."""
    if user.get("is_admin"):
        return None
    return {m["id"] for m in household_members(user)}


def in_scope(user: dict, target_id: int) -> bool:
    ids = scope_ids(user)
    return ids is None or target_id in ids
