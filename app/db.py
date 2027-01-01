"""SQLite access layer. Thread-safe via per-call connections (WAL mode)."""
import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from typing import Any, Iterator

from . import config

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    is_admin INTEGER NOT NULL DEFAULT 0,
    api_key TEXT UNIQUE,
    email TEXT,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    prefs TEXT,
    full_name TEXT,
    has_avatar INTEGER NOT NULL DEFAULT 0,
    totp_secret TEXT,
    totp_enabled INTEGER NOT NULL DEFAULT 0,
    pin_hash TEXT,
    is_managed INTEGER NOT NULL DEFAULT 0,
    is_guest INTEGER NOT NULL DEFAULT 0,
    home INTEGER NOT NULL DEFAULT 0,
    allowed_libraries TEXT,
    max_age INTEGER,
    block_unrated INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at INTEGER NOT NULL,
    expires_at INTEGER NOT NULL,
    user_agent TEXT,
    ip TEXT,
    last_seen INTEGER
);
CREATE TABLE IF NOT EXISTS libraries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    type TEXT NOT NULL CHECK(type IN ('movie','tv','music','photo','other','mixed')),
    path TEXT NOT NULL,
    language TEXT,
    options TEXT,
    created_at INTEGER NOT NULL,
    last_scan INTEGER,
    allow_upload INTEGER NOT NULL DEFAULT 0,
    icon TEXT
);
CREATE TABLE IF NOT EXISTS library_folders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    library_id INTEGER NOT NULL REFERENCES libraries(id) ON DELETE CASCADE,
    path TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    library_id INTEGER NOT NULL REFERENCES libraries(id) ON DELETE CASCADE,
    type TEXT NOT NULL CHECK(type IN ('movie','show','season','episode','artist','album','track','folder','photo','video')),
    parent_id INTEGER REFERENCES items(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    sort_title TEXT NOT NULL,
    year INTEGER,
    season_number INTEGER,
    episode_number INTEGER,
    overview TEXT,
    tmdb_id INTEGER,
    imdb_id TEXT,
    rating REAL,
    genres TEXT,
    content_rating TEXT,
    age_rating INTEGER,
    extra TEXT,
    folder TEXT,
    has_poster INTEGER NOT NULL DEFAULT 0,
    has_backdrop INTEGER NOT NULL DEFAULT 0,
    metadata_fetched INTEGER NOT NULL DEFAULT 0,
    path TEXT UNIQUE,
    size INTEGER,
    mtime INTEGER,
    duration REAL,
    container TEXT,
    video_codec TEXT,
    audio_codec TEXT,
    width INTEGER,
    height INTEGER,
    bitrate INTEGER,
    media_info TEXT,
    missing INTEGER NOT NULL DEFAULT 0,
    added_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_items_parent ON items(parent_id);
CREATE INDEX IF NOT EXISTS idx_items_library_type ON items(library_id, type);
CREATE INDEX IF NOT EXISTS idx_items_title ON items(sort_title);
CREATE TABLE IF NOT EXISTS progress (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    position REAL NOT NULL DEFAULT 0,
    duration REAL,
    watched INTEGER NOT NULL DEFAULT 0,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, item_id)
);
CREATE TABLE IF NOT EXISTS watchlist (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    added_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, item_id)
);
CREATE TABLE IF NOT EXISTS pending_logins (
    token TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    next TEXT,
    attempts INTEGER NOT NULL DEFAULT 0,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS webhooks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    url TEXT NOT NULL,
    events TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    last_status TEXT,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    item_id INTEGER REFERENCES items(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    message TEXT,
    status TEXT NOT NULL DEFAULT 'open',
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS media_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    ext_id TEXT NOT NULL,
    title TEXT,
    year INTEGER,
    poster TEXT,
    status TEXT NOT NULL DEFAULT 'pending',
    note TEXT,
    created_at INTEGER NOT NULL,
    decided_at INTEGER,
    decided_by INTEGER
);
CREATE TABLE IF NOT EXISTS playcheck (
    item_id INTEGER PRIMARY KEY REFERENCES items(id) ON DELETE CASCADE,
    problem TEXT,
    size INTEGER,
    mtime INTEGER,
    checked_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS plays (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
    item_id INTEGER REFERENCES items(id) ON DELETE CASCADE,
    method TEXT,
    started_at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_plays_started ON plays(started_at);
CREATE TABLE IF NOT EXISTS optimized (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    profile TEXT NOT NULL,
    path TEXT,
    status TEXT NOT NULL DEFAULT 'queued',
    progress REAL NOT NULL DEFAULT 0,
    error TEXT,
    size INTEGER,
    created_at INTEGER NOT NULL,
    finished_at INTEGER,
    UNIQUE(item_id, profile)
);
CREATE TABLE IF NOT EXISTS ratings (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    stars REAL,
    review TEXT,
    created_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (user_id, item_id)
);
CREATE TABLE IF NOT EXISTS segments (
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    start REAL,
    end REAL,
    source TEXT NOT NULL DEFAULT 'auto',
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (item_id, kind)
);
CREATE TABLE IF NOT EXISTS fingerprints (
    item_id INTEGER NOT NULL REFERENCES items(id) ON DELETE CASCADE,
    part TEXT NOT NULL,
    length REAL NOT NULL,
    data BLOB NOT NULL,
    PRIMARY KEY (item_id, part)
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT
);
CREATE TABLE IF NOT EXISTS user_identities (
    provider TEXT NOT NULL,
    subject TEXT NOT NULL,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    email TEXT,
    created_at INTEGER NOT NULL,
    PRIMARY KEY (provider, subject)
);
CREATE TABLE IF NOT EXISTS oauth_states (
    state TEXT PRIMARY KEY,
    provider TEXT NOT NULL,
    nonce TEXT NOT NULL,
    next TEXT,
    user_id INTEGER,
    created_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS offline_devices (
    device_id TEXT PRIMARY KEY,
    device_name TEXT,
    user_id INTEGER,
    app_version TEXT,
    last_seen INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS offline_inventory (
    device_id TEXT NOT NULL,
    item_id INTEGER NOT NULL,
    user_id INTEGER,
    state TEXT,
    quality TEXT,
    size INTEGER,
    pos REAL,
    watched INTEGER NOT NULL DEFAULT 0,
    added_at INTEGER NOT NULL,
    updated_at INTEGER NOT NULL,
    PRIMARY KEY (device_id, item_id)
);
CREATE TABLE IF NOT EXISTS offline_requests (
    item_id INTEGER NOT NULL,
    profile TEXT NOT NULL,
    user_id INTEGER NOT NULL,
    requested_at INTEGER NOT NULL,
    downloaded_at INTEGER,
    PRIMARY KEY (item_id, profile, user_id)
);
CREATE TABLE IF NOT EXISTS households (
    key TEXT PRIMARY KEY,            -- "main" (Laterna Home) or "u<id of the account that runs it>"
    name TEXT NOT NULL
);

-- audio tracks with a language tag that were listened to (app/langverify.py); the file is known by size + mtime, so a
-- result survives rescans and renames. state: ok | wrong (lang = what is spoken) | unsure | keep (admin: the tag stays)
CREATE TABLE IF NOT EXISTS lang_verify (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    size INTEGER NOT NULL,
    mtime INTEGER NOT NULL,
    idx INTEGER NOT NULL,
    path TEXT,
    tag TEXT,
    lang TEXT,
    state TEXT NOT NULL,
    p REAL,
    n INTEGER,
    heard TEXT,
    why TEXT,
    at INTEGER NOT NULL,
    UNIQUE(size, mtime, idx)
);
CREATE TABLE IF NOT EXISTS lang_queue (   -- "Tonsprache prüfen" of an admin, not done yet
    item_id INTEGER PRIMARY KEY,
    at INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS shares (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    slug TEXT NOT NULL UNIQUE,
    type TEXT NOT NULL CHECK(type IN ('smb','nfs')),
    host TEXT NOT NULL,
    share TEXT NOT NULL,
    username TEXT,
    password TEXT,
    domain TEXT,
    read_only INTEGER NOT NULL DEFAULT 1,
    options TEXT,
    enabled INTEGER NOT NULL DEFAULT 1,
    last_error TEXT,
    created_at INTEGER NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(config.DB_PATH), timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init() -> None:
    config.ensure_dirs()
    with _lock:
        conn = connect()
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            _rebuild_old_tables(conn)
            conn.executescript(SCHEMA)
            _migrate(conn)
            conn.commit()
        finally:
            conn.close()


MIGRATIONS = {  # table -> {column: definition}; added when missing (older databases)
    "lang_verify": {"orig": "TEXT"},  # state "fixed": what the file said before (app/langfix.py)
    "playcheck": {"ignored": "INTEGER NOT NULL DEFAULT 0"},
    "media_requests": {"via": "TEXT"},  # "seerr": after approval to Seerr, else Radarr/Sonarr/Lidarr
    "users": {"email": "TEXT", "must_change_password": "INTEGER NOT NULL DEFAULT 0", "prefs": "TEXT", "full_name": "TEXT",
              "has_avatar": "INTEGER NOT NULL DEFAULT 0", "hh_admin": "INTEGER NOT NULL DEFAULT 0", "totp_secret": "TEXT", "totp_enabled": "INTEGER NOT NULL DEFAULT 0",
              "pin_hash": "TEXT", "is_managed": "INTEGER NOT NULL DEFAULT 0", "is_guest": "INTEGER NOT NULL DEFAULT 0",
              "home": "INTEGER NOT NULL DEFAULT 0", "allowed_libraries": "TEXT", "max_age": "INTEGER",
              "block_unrated": "INTEGER NOT NULL DEFAULT 0", "home_owner": "INTEGER", "can_upload": "INTEGER NOT NULL DEFAULT 0", "upload_library_id": "INTEGER",
              "app_password_hash": "TEXT", "home_position": "INTEGER",
              "no_discover": "INTEGER NOT NULL DEFAULT 0"},  # 1 = no search/requests via Seerr/Radarr/Sonarr/Lidarr
    "sessions": {"user_agent": "TEXT", "ip": "TEXT", "last_seen": "INTEGER", "label": "TEXT", "client_ip": "TEXT", "client_internal_ip": "TEXT"},
    "libraries": {"language": "TEXT", "options": "TEXT", "allow_upload": "INTEGER NOT NULL DEFAULT 0", "icon": "TEXT", "position": "INTEGER"},
    # orig_id/dev_title/unassigned: die Nummer und der Titel, wie das Gerät sie gemeldet hat; unassigned = 1, wenn die
    # Nummer nach einem Neuaufbau der Datenbank keinem Titel sicher zuzuordnen war (dann item_id = -orig_id)
    "offline_inventory": {"owners": "TEXT", "orig_id": "INTEGER", "dev_title": "TEXT", "unassigned": "INTEGER NOT NULL DEFAULT 0"},
    "optimized": {"keep": "INTEGER NOT NULL DEFAULT 0",  # vom Admin „Offline bereitgestellt“: nicht automatisch aufräumen
                  "direct": "INTEGER NOT NULL DEFAULT 0"},  # Offline: das Original passt schon, path zeigt auf die Originaldatei (nie löschen/verschieben)
    "offline_devices": {"session_id": "TEXT",  # Anmeldung, mit der die App zuletzt gemeldet hat (Name aus „Alle Geräte“)
                        "label": "TEXT"},      # eigener Name unter „Downloads auf Geräten“
    "households": {"screensaver": "INTEGER", "screensaver_style": "TEXT", "splash_style": "TEXT", "splash_sound": "INTEGER",
                   "screensaver_max_age": "INTEGER"},  # "Bilder der Mediathek": up to this age rating (NULL = 16)  # minutes until the screensaver, NULL = default (5), 0 = off
    "items": {"content_rating": "TEXT", "extra": "TEXT", "age_rating": "INTEGER", "folder": "TEXT", "audio_langs": "TEXT", "tmdb_manual": "INTEGER NOT NULL DEFAULT 0"},
}


def _backup(conn: sqlite3.Connection, why: str) -> None:
    """Copy of the database next to it (laterna.db.bak-<time>) before a migration changes it."""
    import logging
    backup = config.DB_PATH.with_name(f"laterna.db.bak-{time.strftime('%Y%m%d-%H%M%S')}")
    dst = sqlite3.connect(str(backup))
    conn.backup(dst)
    dst.close()
    logging.getLogger("laterna.db").info("Datenbank wird migriert (%s), Sicherung: %s", why, backup)


def _migrate(conn: sqlite3.Connection) -> None:
    todo = []
    for table, cols in MIGRATIONS.items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        todo += [(table, col, ddl) for col, ddl in cols.items() if col not in have]
    if todo and conn.execute("SELECT 1 FROM users LIMIT 1").fetchone():  # an existing database (not a fresh one): copy first
        conn.commit()
        _backup(conn, ", ".join(f"{t}.{c}" for t, c, _ in todo))
    for table, col, ddl in todo:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {ddl}")
    # Kennung dieser Datenbank (zufällig, bleibt für immer): die Handy-App speichert sie zu jedem Download und erkennt so,
    # dass Titel- und Profilnummern nach einem Neuaufbau der Datenbank nicht mehr dieselben sind
    import uuid
    conn.execute("INSERT OR IGNORE INTO settings(key, value) VALUES('db_uid', ?)", (uuid.uuid4().hex,))
    # (no longer pulls every admin into Laterna Home: admins of another household stay there, user wish 2026-11-21;
    #  new admin accounts get home = 1 when they are created)
    from .ratings import refresh_all
    refresh_all(conn)
    from . import langs
    if conn.execute("SELECT 1 FROM items WHERE audio_langs IS NOT NULL LIMIT 1").fetchone() is None:
        langs.refresh_all(conn)  # first start with flags: fill in the audio languages of everything already scanned
    # shows from before 0.6.10 have no folder yet: derive it from an episode path (<library root>/<show folder>/...)
    roots = [r[0].rstrip("/") + "/" for r in conn.execute("SELECT path FROM library_folders")]
    for sid, in conn.execute("SELECT id FROM items WHERE type = 'show' AND folder IS NULL").fetchall():
        ep = conn.execute("""SELECT e.path FROM items e JOIN items s ON s.id = e.parent_id
                             WHERE s.parent_id = ? AND e.path IS NOT NULL LIMIT 1""", (sid,)).fetchone()
        if not ep:
            continue
        root = next((r for r in sorted(roots, key=len, reverse=True) if ep[0].startswith(r)), None)
        if root:
            conn.execute("UPDATE items SET folder = ? WHERE id = ?", (root + ep[0][len(root):].split("/")[0], sid))
    # every library has at least its main folder in library_folders (databases before 0.5 had only libraries.path)
    conn.execute("""INSERT OR IGNORE INTO library_folders(library_id, path)
                    SELECT id, path FROM libraries WHERE id NOT IN (SELECT library_id FROM library_folders)""")


def _table_sql(conn: sqlite3.Connection, name: str) -> str:
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone()
    return row[0] if row else ""


def _rebuild_old_tables(conn: sqlite3.Connection) -> None:
    """Older databases have CHECK constraints that forbid newer library/item types (pre-0.5: only movie/tv;
    before the mixed type: no 'mixed'). SQLite cannot alter a CHECK, so the affected tables are rebuilt
    (12-step procedure). A copy of the database is kept beforehand."""
    old_libs, old_items = _table_sql(conn, "libraries"), _table_sql(conn, "items")
    todo = []
    if old_libs and "'mixed'" not in old_libs:  # pre-mixed (and implicitly pre-0.5) libraries table
        todo.append("libraries")
    if old_items and "'track'" not in old_items:  # pre-0.5 items table
        todo.append("items")
    if not todo:
        return
    _backup(conn, ", ".join(todo))
    new_sql = {}
    for stmt in SCHEMA.split(";"):
        m = stmt.strip()
        for t in todo:
            if m.startswith(f"CREATE TABLE IF NOT EXISTS {t} ("):
                new_sql[t] = m.replace(f"CREATE TABLE IF NOT EXISTS {t} (", f"CREATE TABLE {t}_new (", 1)
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("BEGIN")
        for t in todo:
            conn.execute(new_sql[t])
            new_cols = [r[1] for r in conn.execute(f"PRAGMA table_info({t}_new)")]
            old_cols = {r[1] for r in conn.execute(f"PRAGMA table_info({t})")}
            cols = ", ".join(c for c in new_cols if c in old_cols)
            conn.execute(f"INSERT INTO {t}_new({cols}) SELECT {cols} FROM {t}")
            conn.execute(f"DROP TABLE {t}")
            conn.execute(f"ALTER TABLE {t}_new RENAME TO {t}")
        bad = conn.execute("PRAGMA foreign_key_check").fetchall()
        # leftovers from older versions (e.g. progress of an item deleted without cascade): drop those rows
        for table, rowid, _parent, _fk in [tuple(r) for r in bad if r[0] in ("progress", "sessions", "watchlist")]:
            conn.execute(f"DELETE FROM {table} WHERE rowid = ?", (rowid,))
        bad = [tuple(r) for r in conn.execute("PRAGMA foreign_key_check").fetchall()]
        if bad:
            raise RuntimeError(f"Fremdschlüssel nach Migration verletzt: {bad[:5]}")
        conn.execute("COMMIT")
    except Exception:
        conn.execute("ROLLBACK")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


@contextmanager
def cursor(commit: bool = True) -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        if commit:
            conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


_tl = threading.local()


def _read_conn() -> sqlite3.Connection:
    """One reading connection per worker thread, kept open (2026-11-21: the start page alone ran ~670 queries, and
    opening + closing a connection for each one cost about a second on a busy host). WAL mode: every SELECT sees
    what other connections committed; plain SELECTs open no transaction, so nothing is held."""
    conn = getattr(_tl, "conn", None)
    if conn is None:
        conn = _tl.conn = connect()
    return conn


def _read(conn: sqlite3.Connection, sql: str, params) -> list[dict[str, Any]]:
    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    if conn.in_transaction:  # a statement that wrote after all: never keep a write lock open on the shared connection
        conn.commit()
    return rows


def q(sql: str, params: tuple | list = ()) -> list[dict[str, Any]]:
    try:
        return _read(_read_conn(), sql, params)
    except sqlite3.ProgrammingError:  # closed/broken connection: start over once
        _tl.conn = None
        return _read(_read_conn(), sql, params)


def q1(sql: str, params: tuple | list = ()) -> dict[str, Any] | None:
    rows = q(sql, params)
    return rows[0] if rows else None


def ex(sql: str, params: tuple | list = ()) -> int:
    """Execute a statement, return lastrowid."""
    with cursor() as conn:
        cur = conn.execute(sql, params)
        return cur.lastrowid or 0


def now() -> int:
    return int(time.time())


def get_setting(key: str, default: str | None = None) -> str | None:
    row = q1("SELECT value FROM settings WHERE key = ?", (key,))
    return row["value"] if row else default


def set_setting(key: str, value: str | None) -> None:
    ex("INSERT INTO settings(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


def item_media_info(item: dict) -> dict:
    try:
        return json.loads(item.get("media_info") or "{}")
    except (TypeError, ValueError):
        return {}
