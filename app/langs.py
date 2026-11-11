"""Audio languages per title, shown as small flags on the posters.

Films and episodes: the audio tracks' language tags (ISO 639-2 from ffprobe), normalised to two letters.
Untagged files fall back to the release name ("German" -> de, "DL" = dual language -> de + en).
Seasons and shows: the languages that at least half of their episodes have.
Stored in items.audio_langs as "de,en,ja" (German first, then English, then by how common they are).
"""
import json
import re
import sqlite3
from collections import Counter

CODES = {
    "ger": "de", "deu": "de", "de": "de", "german": "de", "deutsch": "de",
    "eng": "en", "en": "en", "english": "en",
    "jpn": "ja", "ja": "ja", "fre": "fr", "fra": "fr", "fr": "fr", "spa": "es", "es": "es",
    "ita": "it", "it": "it", "pol": "pl", "pl": "pl", "hun": "hu", "hu": "hu", "por": "pt", "pt": "pt",
    "cze": "cs", "ces": "cs", "cs": "cs", "rus": "ru", "ru": "ru", "chi": "zh", "zho": "zh", "zh": "zh",
    "tur": "tr", "tr": "tr", "dut": "nl", "nld": "nl", "nl": "nl", "kor": "ko", "ko": "ko",
    "swe": "sv", "sv": "sv", "dan": "da", "da": "da", "nor": "no", "nob": "no", "no": "no", "fin": "fi", "fi": "fi",
    "gre": "el", "ell": "el", "el": "el", "ara": "ar", "ar": "ar", "heb": "he", "he": "he", "tha": "th", "th": "th",
    "hin": "hi", "hi": "hi", "tel": "te", "te": "te", "tam": "ta", "ta": "ta", "ukr": "uk", "uk": "uk",
}
FIRST = ("de", "en")  # always in front when present
SHOW_SHARE = 0.5      # a show/season "has" a language when at least half of its episodes do

_GERMAN_RE = re.compile(r"(?<![a-z])(german|deutsch)(?![a-z])", re.I)
_DL_RE = re.compile(r"(?<![a-z])dl(?![a-z])", re.I)


def file_langs(media_info: str | dict | None, path: str | None) -> list[str]:
    info = json.loads(media_info) if isinstance(media_info, str) and media_info else (media_info or {})
    found: list[str] = []
    for s in info.get("streams") or []:
        if s.get("type") != "audio":
            continue
        code = CODES.get((s.get("language") or "").strip().lower())
        if code and code not in found:
            found.append(code)
    if not found and path:  # untagged tracks: trust the release name
        name = path.rsplit("/", 1)[-1]
        if _GERMAN_RE.search(name):
            found.append("de")
            if _DL_RE.search(name):
                found.append("en")
    return found


def _order(langs, freq: Counter | None = None) -> list[str]:
    freq = freq or Counter()
    return sorted(set(langs), key=lambda c: (c not in FIRST, FIRST.index(c) if c in FIRST else 0, -freq[c], c))


def refresh_all(conn: sqlite3.Connection) -> int:
    """Recompute audio_langs for every film/episode/video and then for seasons and shows."""
    rows = conn.execute("SELECT id, type, parent_id, media_info, path FROM items "
                        "WHERE type IN ('movie','episode','video') AND missing = 0").fetchall()
    freq: Counter = Counter()
    per_item: dict[int, list[str]] = {}
    by_season: dict[int, list[list[str]]] = {}
    for item_id, typ, parent, mi, path in rows:
        langs = file_langs(mi, path)
        per_item[item_id] = langs
        freq.update(langs)
        if typ == "episode" and parent:
            by_season.setdefault(parent, []).append(langs)
    updates = [(",".join(_order(v, freq)) or None, k) for k, v in per_item.items()]
    show_eps: dict[int, list[list[str]]] = {}
    for season_id, eps in by_season.items():
        c = Counter(l for e in eps for l in set(e))
        langs = [l for l, n in c.items() if n >= len(eps) * SHOW_SHARE]
        updates.append((",".join(_order(langs, freq)) or None, season_id))
        show = conn.execute("SELECT parent_id FROM items WHERE id = ?", (season_id,)).fetchone()
        if show and show[0]:
            show_eps.setdefault(show[0], []).extend(eps)
    for show_id, eps in show_eps.items():
        c = Counter(l for e in eps for l in set(e))
        langs = [l for l, n in c.items() if n >= len(eps) * SHOW_SHARE]
        updates.append((",".join(_order(langs, freq)) or None, show_id))
    conn.executemany("UPDATE items SET audio_langs = ? WHERE id = ?", updates)
    conn.commit()
    return len(updates)
