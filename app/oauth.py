"""Sign in with Google / Apple (OpenID Connect, authorization code flow).

Configuration (settings in the UI, or environment variables for the very first setup):
  Google: google_client_id, google_client_secret                (LATERNA_GOOGLE_CLIENT_ID / _SECRET)
  Apple:  apple_client_id (Services ID), apple_team_id, apple_key_id, apple_private_key (.p8 content)
                                                                 (LATERNA_APPLE_CLIENT_ID / _TEAM_ID / _KEY_ID / _PRIVATE_KEY)
Redirect URI to register with the provider: <public address>/auth/<provider>/callback (Google and Apple require https).

The ID token is taken directly from the provider's token endpoint over TLS with client authentication, which the
OpenID Connect spec allows instead of a signature check (Core 3.1.3.7); issuer, audience, expiry and nonce are checked.
"""
import base64
import json
import logging
import os
import secrets
import time
from urllib.parse import urlencode

import httpx

from . import db

log = logging.getLogger("laterna.oauth")

PROVIDERS = {
    "google": {
        "label": "Google",
        "authorize": "https://accounts.google.com/o/oauth2/v2/auth",
        "token": "https://oauth2.googleapis.com/token",
        "issuers": ("https://accounts.google.com", "accounts.google.com"),
        "scope": "openid email profile",
        "keys": ("google_client_id", "google_client_secret"),
    },
    "apple": {
        "label": "Apple",
        "authorize": "https://appleid.apple.com/auth/authorize",
        "token": "https://appleid.apple.com/auth/token",
        "issuers": ("https://appleid.apple.com",),
        "scope": "name email",
        "keys": ("apple_client_id", "apple_team_id", "apple_key_id", "apple_private_key"),
    },
}
SECRET_KEYS = ("google_client_secret", "apple_private_key")
ALL_KEYS = tuple(k for p in PROVIDERS.values() for k in p["keys"])
STATE_TTL = 600


class OAuthError(Exception):
    pass


def value(key: str) -> str:
    return (db.get_setting(key) or os.environ.get("LATERNA_" + key.upper(), "")).strip()


def configured(provider: str) -> bool:
    p = PROVIDERS.get(provider)
    return bool(p) and all(value(k) for k in p["keys"])


def status() -> dict:
    return {name: configured(name) for name in PROVIDERS}


def redirect_uri(base_url: str, provider: str) -> str:
    return f"{base_url.rstrip('/')}/auth/{provider}/callback"


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _b64url_decode(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def start(provider: str, base_url: str, next_url: str, link_user_id: int | None = None) -> str:
    """Create a state/nonce pair and return the provider's authorization URL."""
    if not configured(provider):
        raise OAuthError(f"Anmeldung mit {PROVIDERS.get(provider, {}).get('label', provider)} ist nicht eingerichtet")
    p = PROVIDERS[provider]
    state, nonce = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    db.ex("DELETE FROM oauth_states WHERE created_at < ?", (db.now() - STATE_TTL,))
    db.ex("INSERT INTO oauth_states(state, provider, nonce, next, user_id, created_at) VALUES(?,?,?,?,?,?)",
          (state, provider, nonce, next_url if next_url.startswith("/") else "/", link_user_id, db.now()))
    params = {"response_type": "code", "client_id": value(p["keys"][0]), "redirect_uri": redirect_uri(base_url, provider),
              "scope": p["scope"], "state": state, "nonce": nonce}
    if provider == "google":
        params["prompt"] = "select_account"
    else:
        params["response_mode"] = "form_post"  # Apple requires form_post when name/email are requested
    return p["authorize"] + "?" + urlencode(params)


def _apple_client_secret() -> str:
    """ES256-signed JWT that Apple expects as client_secret."""
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

    pem = value("apple_private_key").replace("\\n", "\n")
    key = serialization.load_pem_private_key(pem.encode(), password=None)
    now = int(time.time())
    header = {"alg": "ES256", "kid": value("apple_key_id")}
    claims = {"iss": value("apple_team_id"), "iat": now, "exp": now + 300, "aud": "https://appleid.apple.com",
              "sub": value("apple_client_id")}
    signing_input = _b64url(json.dumps(header).encode()) + "." + _b64url(json.dumps(claims).encode())
    r, s = decode_dss_signature(key.sign(signing_input.encode(), ec.ECDSA(hashes.SHA256())))
    return signing_input + "." + _b64url(r.to_bytes(32, "big") + s.to_bytes(32, "big"))


def finish(provider: str, state: str, code: str, base_url: str) -> dict:
    """Exchange the code, validate the ID token. Returns {subject, email, email_verified, name, next, link_user_id}."""
    row = db.q1("SELECT * FROM oauth_states WHERE state = ? AND provider = ?", (state or "", provider))
    if not row or row["created_at"] < db.now() - STATE_TTL:
        raise OAuthError("Anmeldung abgelaufen oder ungültig, bitte erneut versuchen")
    db.ex("DELETE FROM oauth_states WHERE state = ?", (state,))
    if not code:
        raise OAuthError("Keine Antwort vom Anbieter erhalten")
    p = PROVIDERS[provider]
    client_id = value(p["keys"][0])
    secret = value("google_client_secret") if provider == "google" else _apple_client_secret()
    try:
        r = httpx.post(p["token"], timeout=20, headers={"Accept": "application/json"}, data={
            "grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri(base_url, provider),
            "client_id": client_id, "client_secret": secret})
    except httpx.HTTPError as e:
        raise OAuthError(f"{p['label']} nicht erreichbar: {e}")
    if r.status_code != 200:
        log.warning("%s token endpoint %s: %s", provider, r.status_code, r.text[:300])
        raise OAuthError(f"{p['label']} hat die Anmeldung abgelehnt ({r.status_code})")
    id_token = r.json().get("id_token") or ""
    try:
        claims = json.loads(_b64url_decode(id_token.split(".")[1]))
    except (IndexError, ValueError):
        raise OAuthError("Ungültige Antwort vom Anbieter")
    aud = claims.get("aud")
    if claims.get("iss") not in p["issuers"] or (client_id not in aud if isinstance(aud, list) else aud != client_id):
        raise OAuthError("Antwort gehört nicht zu dieser Anwendung")
    if int(claims.get("exp", 0)) < time.time() - 60:
        raise OAuthError("Anmeldung abgelaufen, bitte erneut versuchen")
    if claims.get("nonce") != row["nonce"]:
        raise OAuthError("Ungültige Anmeldung (nonce)")
    verified = claims.get("email_verified") in (True, "true")
    return {"subject": str(claims.get("sub")), "email": (claims.get("email") or "").lower() or None,
            "email_verified": verified, "name": claims.get("name"), "next": row["next"] or "/",
            "link_user_id": row["user_id"]}
