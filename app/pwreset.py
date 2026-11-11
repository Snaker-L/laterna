"""Password reset by e-mail, protected by a proof-of-work "I am human" check.

The check needs no third party (no reCAPTCHA): the server hands out a signed challenge, the browser searches a number
whose SHA-256 together with the challenge starts with enough zero bits (about a second of work), the server verifies it
once. Bots that fire thousands of requests pay for every single one; a person only ticks a box.
"""
import hashlib
import hmac
import secrets
import threading
import time

from . import db

DIFFICULTY = 19            # leading zero bits, ~0.5-2 s in a browser
CHALLENGE_TTL = 600        # seconds
TOKEN_TTL = 3600           # reset link valid for one hour
_used: dict[str, float] = {}
_hits: dict[str, list[float]] = {}
_lock = threading.Lock()


def _secret() -> bytes:
    s = db.get_setting("pow_secret")
    if not s:
        s = secrets.token_hex(32)
        db.set_setting("pow_secret", s)
    return bytes.fromhex(s)


def _ensure_table() -> None:
    db.ex("""CREATE TABLE IF NOT EXISTS password_resets (token_hash TEXT PRIMARY KEY, user_id INTEGER NOT NULL,
             created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0)""")


# ---------------------------------------------------------------- proof of work

def challenge() -> dict:
    salt, expires = secrets.token_hex(16), int(time.time()) + CHALLENGE_TTL
    sig = hmac.new(_secret(), f"{salt}.{expires}.{DIFFICULTY}".encode(), hashlib.sha256).hexdigest()
    return {"salt": salt, "expires": expires, "difficulty": DIFFICULTY, "signature": sig}


def _zero_bits(digest: bytes) -> int:
    n = 0
    for b in digest:
        if b == 0:
            n += 8
            continue
        return n + 8 - b.bit_length()
    return n


def verify(salt: str, expires: int, signature: str, nonce: str) -> bool:
    if not (salt and signature and nonce) or len(nonce) > 20 or expires < time.time():
        return False
    good = hmac.new(_secret(), f"{salt}.{expires}.{DIFFICULTY}".encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(good, signature):
        return False
    if _zero_bits(hashlib.sha256(f"{salt}{nonce}".encode()).digest()) < DIFFICULTY:
        return False
    with _lock:  # every solved challenge counts only once
        now = time.time()
        for k in [k for k, t in _used.items() if t < now]:
            _used.pop(k, None)
        if salt in _used:
            return False
        _used[salt] = expires
    return True


def rate_ok(key: str, limit: int, window: int) -> bool:
    with _lock:
        now = time.time()
        hits = [t for t in _hits.get(key, []) if now - t < window]
        if len(hits) >= limit:
            _hits[key] = hits
            return False
        hits.append(now)
        _hits[key] = hits
        return True


# ---------------------------------------------------------------- reset tokens

def create_token(user_id: int) -> str:
    _ensure_table()
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    db.ex("DELETE FROM password_resets WHERE user_id = ? OR expires_at < ?", (user_id, now))  # only the newest link works
    db.ex("INSERT INTO password_resets(token_hash, user_id, created_at, expires_at) VALUES(?,?,?,?)",
          (hashlib.sha256(token.encode()).hexdigest(), user_id, now, now + TOKEN_TTL))
    return token


def token_user(token: str) -> int | None:
    _ensure_table()
    row = db.q1("SELECT * FROM password_resets WHERE token_hash = ? AND used = 0 AND expires_at > ?",
                (hashlib.sha256((token or "").encode()).hexdigest(), int(time.time())))
    return row["user_id"] if row else None


def consume(token: str) -> None:
    db.ex("UPDATE password_resets SET used = 1 WHERE token_hash = ?", (hashlib.sha256(token.encode()).hexdigest(),))


def mail_text(name: str, link: str, server_name: str) -> tuple[str, str]:
    subject = f"Passwort zurücksetzen für {server_name}"
    body = (f"Hallo {name},\n\n"
            f"für dein Konto bei {server_name} wurde ein neues Passwort angefordert. Über diesen Link legst du es fest:\n\n"
            f"{link}\n\n"
            "Der Link gilt eine Stunde und nur einmal. Wenn du das nicht angefordert hast, ignoriere diese E-Mail einfach,\n"
            "dein bisheriges Passwort bleibt dann gültig.\n\n"
            f"{server_name}\n")
    return subject, body
