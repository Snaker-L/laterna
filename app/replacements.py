"""Ersatzfassungen verlorener Folgen: bei Classic Doctor Who hat die BBC viele Originale gelöscht; es gibt sie nur
noch als offizielle Animation (mit Originalton) oder als Rekonstruktion (Standbilder + Originalton). Solche Folgen
bekommen in allen Apps einen Hinweis ("replacement": "animation" | "reconstruction").

Die Listen liegen als Daten in app/data/replacements/<TVDB-ID>.json (eine Datei pro Serie). Schlüssel ist SxxEyy aus dem
Dateinamen, also Sonarrs/TheTVDBs Nummerierung - NICHT Laternas season/episode_number: die kann bei Serien, deren
Folgen per Titel auf TMDB abgebildet werden, abweichen.

Kostet den Scan nichts: ausgewertet wird erst beim Ausliefern der Folgen (Regex auf den Pfad + Nachschlagen)."""
import json
import logging
import os
import re
from pathlib import Path

from . import db

log = logging.getLogger("laterna.replacements")
DATA_DIR = Path(__file__).parent / "data" / "replacements"
KINDS = ("animation", "reconstruction")
_EP_RE = re.compile(r"(?<![A-Za-z0-9])[Ss](\d{1,2})[\s._-]*[Ee](\d{1,3})(?:[\s._-]*-?[\s._-]*[Ee](\d{1,3}))?")
_series: dict[int, dict[tuple[int, int], str]] | None = None  # TVDB-ID -> {(season, episode): kind}
_tmdb_alias: dict[int, int] = {}  # TMDB-ID -> TVDB-ID (fallback for shows without a known TVDB-ID)


def _load() -> dict[int, dict[tuple[int, int], str]]:
    global _series
    if _series is None:
        series: dict[int, dict[tuple[int, int], str]] = {}
        for f in sorted(DATA_DIR.glob("*.json")) if DATA_DIR.is_dir() else []:
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
                tvdb = int(d.get("tvdb_id") or f.stem)
                eps: dict[tuple[int, int], str] = {}
                for kind in KINDS:
                    for code in d.get(kind) or []:
                        m = _EP_RE.fullmatch(code.strip())
                        if m:
                            eps[(int(m.group(1)), int(m.group(2)))] = kind
                series[tvdb] = eps
                if d.get("tmdb_id"):
                    _tmdb_alias[int(d["tmdb_id"])] = tvdb
            except (OSError, ValueError, TypeError) as e:
                log.warning("Ersatzfassungen %s nicht lesbar: %s", f.name, e)
        _series = series
    return _series


def episode_code(path: str | None) -> tuple[int, int, int] | None:
    """(season, first episode, last episode) from SxxEyy in the file name (Sonarr/TheTVDB numbering), None if none."""
    m = _EP_RE.search(os.path.basename(path or ""))
    if not m:
        return None
    s, e = int(m.group(1)), int(m.group(2))
    end = int(m.group(3)) if m.group(3) and int(m.group(3)) > e else e
    return s, e, end


def _show_tvdb(show: dict) -> int | None:
    """TVDB-ID of a show, without any network request: stored from TMDB (extra.tvdb_id), {tvdb-…} in the folder name,
    Sonarr's list if Laterna already has it in memory, last the TMDB-ID named in a data file."""
    from . import arr, scanner  # noqa: PLC0415
    from .completeness import _norm  # noqa: PLC0415
    if str(show.get("tvdb_id") or "").isdigit():
        return int(show["tvdb_id"])
    folder = os.path.basename((show.get("folder") or "").rstrip("/\\"))
    tag = scanner.name_ids(folder).get("tvdb")
    if tag and tag.isdigit():
        return int(tag)
    rec = (arr._cache.get("series") or {}).get(_norm(folder)) if folder else None
    if rec and rec.get("tvdbId"):
        return int(rec["tvdbId"])
    return _tmdb_alias.get(int(show["tmdb_id"])) if show.get("tmdb_id") else None


def annotate(episodes: list[dict]) -> None:
    """Sets "replacement" on every episode that is an animation/reconstruction of a lost original."""
    series = _load()
    if not series or not episodes:
        return
    ids = [e["id"] for e in episodes]
    rows = db.q(f"""SELECT e.id, e.path, sh.id AS show_id, sh.folder, sh.tmdb_id,
                    CASE WHEN json_valid(sh.extra) THEN json_extract(sh.extra, '$.tvdb_id') END AS tvdb_id
                    FROM items e JOIN items se ON se.id = e.parent_id JOIN items sh ON sh.id = se.parent_id
                    WHERE e.id IN ({','.join('?' * len(ids))})""", tuple(ids))
    shows: dict[int, int | None] = {}
    kinds: dict[int, str] = {}
    for r in rows:
        if r["show_id"] not in shows:
            shows[r["show_id"]] = _show_tvdb(r)
        eps = series.get(shows[r["show_id"]] or 0)
        code = episode_code(r["path"]) if eps else None
        if code:
            s, a, b = code
            kind = next((eps[(s, n)] for n in range(a, b + 1) if (s, n) in eps), None)
            if kind:
                kinds[r["id"]] = kind
    for e in episodes:
        if e["id"] in kinds:
            e["replacement"] = kinds[e["id"]]
