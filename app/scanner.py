"""Library scanner: walks media folders, parses names, probes files, upserts items."""
import json
import logging
import os
import re
import threading
import time
from collections import Counter
from pathlib import Path

from . import config, db, ffmpeg, lidarr, metadata, tvdbweb

log = logging.getLogger("laterna.scanner")

_scan_lock = threading.Lock()
scan_state = {"running": False, "library": None, "progress": "", "last_error": None, "cancel": False}
# Fortschritt für den Ladebalken im Einrichtungs-Assistenten: Mediathek lib_index+1 von lib_total, Phase "files"/"metadata",
# in der Metadaten-Phase done von total Titeln
_batch = {"index": 0, "total": 1}


class ScanCancelled(Exception):
    pass


def _check_cancel() -> None:
    if scan_state.get("cancel"):
        raise ScanCancelled()


def cancel_scan() -> bool:
    if scan_state["running"]:
        scan_state["cancel"] = True
        return True
    return False

# IDs in folder/file names as Plex, Jellyfin and Sonarr/Radarr write them: "Dragon Ball {tvdb-76666}",
# "Pippi Longstocking (1969) [tmdbid-3714]", "Film {imdb-tt0111161}" - the title is then unambiguous
ID_TAG_RE = re.compile(r"[\{\[]\s*(tmdb|tvdb|imdb)(?:id)?\s*[-=:]\s*(tt\d+|\d+)\s*[\}\]]", re.IGNORECASE)


def name_ids(name: str) -> dict[str, str]:
    """{'tmdb': '12609', 'tvdb': '76666', 'imdb': 'tt0088509'} from a folder or file name (empty if none)."""
    return {k.lower(): v for k, v in ID_TAG_RE.findall(name or "")}


YEAR_RE = re.compile(r"[\(\[\.\s_-](19\d{2}|20\d{2})[\)\]\.\s_-]?")
EPISODE_RE = re.compile(r"[Ss](\d{1,2})[\s._-]*[Ee](\d{1,3})(?:[\s._-]*[Ee](\d{1,3}))?")
EPISODE_ALT_RE = re.compile(r"(?<!\d)(\d{1,2})x(\d{1,3})(?!\d)")
SEASON_DIR_RE = re.compile(r"(?:season|staffel|series|s)[\s._-]*(\d{1,2})(?!\d)", re.IGNORECASE)
LEADING_NUM_RE = re.compile(r"^\s*(\d{1,2})(?!\d)[\s._-]")  # "4 - Tom Baker" -> season 4
SEASON_EP_DIGITS_RE = re.compile(r"(?<![\d.])(\d{1,2})(\d{2})(?![\dpPkK])")  # 101, 1012 -> (1, 01), (10, 12); not 1080p
PART_RE = re.compile(r"(?:part|teil|pt\.?)?\s*(\d{1,2})\s*(?:of|von|/)\s*(\d{1,2})", re.IGNORECASE)  # "1 of 6"
NOISE_RE = re.compile(
    r"\b(2160p|1080p|720p|480p|4k|uhd|hdr|hdr10|dv|dolby|vision|bluray|blu-ray|bdrip|brrip|webrip|web-dl|webdl|web|hdtv|"
    r"dvdrip|remux|x264|x265|h264|h265|hevc|avc|aac|ac3|dts|ddp|dd5\.?1|truehd|atmos|10bit|8bit|german|english|ger|eng|"
    r"multi|dl|dubbed|proper|repack|extended|unrated|directors\s*cut|imax|complete|internal|amzn|nf|dsnp|atvp|hmax)\b.*$",
    re.IGNORECASE,
)


def clean_title(name: str) -> str:
    name = re.sub(r"[\._]", " ", name)
    name = re.sub(r"\[[^\]]*\]", " ", name)
    name = NOISE_RE.sub("", name)
    name = re.sub(r"\s*-\s*$", "", name)
    name = re.sub(r"\s+", " ", name).strip(" -")
    return name or "Unbekannt"


def parse_movie_name(stem: str) -> tuple[str, int | None]:
    year = None
    stem = ID_TAG_RE.sub(" ", stem)  # before the year: "{tmdb-19865}" is no year 1986
    m = YEAR_RE.search(stem)
    if m:
        year = int(m.group(1))
        stem = stem[: m.start()]
    return clean_title(stem), year


SHOW_NOISE_RE = re.compile(
    r"\b(s\d{1,2}\s*-\s*s?\d{1,2}|seasons?\s*\d+(\s*-\s*\d+)?|staffeln?\s*\d+(\s*-\s*\d+)?|complete|including\s+specials|incl\.?\s*specials)\b.*$",
    re.IGNORECASE)


def parse_show_name(dirname: str) -> tuple[str, int | None]:
    title, year = parse_movie_name(dirname)
    cleaned = SHOW_NOISE_RE.sub("", title).strip(" -")
    return (cleaned or title), year


def parse_episode(name: str) -> tuple[int | None, int | None, str]:
    stem = Path(name).stem
    m = EPISODE_RE.search(stem) or EPISODE_ALT_RE.search(stem)
    if not m:
        return None, None, clean_title(stem)
    season, episode = int(m.group(1)), int(m.group(2))
    rest = re.sub(r"^[\s._-]+", "", stem[m.end():])
    title = tvdbweb.clean_title(clean_title(rest)) if rest.strip() else ""  # without TheTVDB's "(#12)"
    if not title or title == "Unbekannt" or not tvdbweb.usable(title):  # "TBA": Sonarr's name for "no title yet"
        title = f"Episode {episode}"
    return season, episode, title


def parse_episode_end(name: str) -> int | None:
    """Last episode number of a multi-episode file ("S09E23-E24", "S10E17E18"), else None."""
    m = EPISODE_RE.search(Path(name).stem)
    if m and m.group(3) and int(m.group(3)) > int(m.group(2)):
        return int(m.group(3))
    return None


def sort_key(title: str) -> str:
    """Articles count, like the title on screen: "Der Zauberer von Oz" under D (until 0.93.2 they were skipped).
    Umlauts and accents sort like their base letter, as in a dictionary ("Jäger des verlorenen Schatzes" before "James Bond",
    not after "Jurassic Park"), quotes and dots in front do not count ("…und dann kam Polly" under U)."""
    import unicodedata  # noqa: PLC0415
    t = title.lower().strip().replace("ß", "ss")
    t = "".join(c for c in unicodedata.normalize("NFKD", t) if not unicodedata.combining(c))
    return re.sub(r"^[\W_]+", "", t) or t


def resort_titles() -> int:
    """At start: every sort title follows the title on screen. Until 0.94.2 shows kept the one of their folder name
    ("The A-Team" under T while "Das A-Team" is shown) and films the one of the TMDB title even after a manual rename."""
    fixed = [(sort_key(r["title"]), r["id"]) for r in db.q("SELECT id, title, sort_title FROM items WHERE title IS NOT NULL")
             if r["sort_title"] != sort_key(r["title"])]
    for chunk in range(0, len(fixed), 500):
        with db.cursor() as c:
            c.executemany("UPDATE items SET sort_title = ? WHERE id = ?", fixed[chunk:chunk + 500])
    if fixed:
        log.info("Sortiertitel mit Artikel: %d Einträge angepasst", len(fixed))
    return len(fixed)


TRAILER_RE = re.compile(r"(?:^|[-._\s])trailer(?:\d*)$", re.IGNORECASE)


SAMPLE_RE = re.compile(r"(?:^|[-._\s(\[])sample(?:$|[-._\s)\]\d])", re.IGNORECASE)
SAMPLE_MAX_BYTES = 500 * 1024**2  # release samples are a few seconds / MB (20-200 MB even for 4K); episodes are bigger


def _is_sample(p: Path) -> bool:
    """Preview clip of a download ("xyz-sample.mkv", folder "Sample"). The word alone is not enough: Lilo & Stitch S01E34
    is really called "Sample" (Sonarr: "S01E34 - Sample.mkv", 763 MB) - so only small files count as samples."""
    if p.parent.name.lower() != "sample" and not SAMPLE_RE.search(p.stem):
        return False
    try:
        return p.stat().st_size < SAMPLE_MAX_BYTES
    except OSError:
        return True


def _is_video(p: Path) -> bool:
    return p.suffix.lower() in config.VIDEO_EXTENSIONS and not p.name.startswith(".") and not _is_sample(p)


def _is_trailer(p: Path) -> bool:
    return bool(TRAILER_RE.search(p.stem))


# Extras folders of Plex/Trailarr/Radarr/Sonarr inside a film or show folder - never episodes or films
EXTRA_DIRS = ("extras", "featurettes", "trailers", "trailer", "behind the scenes", "deleted scenes", "interviews")


def _is_extra_path(path: str, roots: tuple[str, ...]) -> bool:
    """Trailer/extra below a library root: '<show>/Trailers/<show> (1990)-trailer.mp4' (Trailarr). Older scans took
    those as episodes. The item's own folder (roots + first component) is never an extras folder."""
    p = Path(path)
    if _is_trailer(p) and parse_episode(p.name)[1] is None:
        return True
    for r in roots:
        if path.startswith(r):
            return any(part.lower() in EXTRA_DIRS for part in Path(path[len(r):]).parent.parts[1:])
    return False


def find_trailer(movie_path: str) -> Path | None:
    """Local trailer of a movie: '<name>-trailer.mkv' or 'trailer.mp4' next to it, or a file in 'Trailers/'."""
    p = Path(movie_path)
    return find_trailer_in(p.parent, skip=p)


def find_trailer_in(folder: Path, skip: Path | None = None) -> Path | None:
    """Local trailer in a film or show folder (Trailarr: '<folder>/Trailers/<name> (year)-trailer.mp4')."""
    try:
        for f in sorted(folder.iterdir()):
            if f.is_file() and f.suffix.lower() in config.VIDEO_EXTENSIONS and _is_trailer(f) and f != skip:
                return f
        for d in ("Trailers", "trailers", "Trailer", "trailer"):
            td = folder / d
            if td.is_dir():
                for f in sorted(td.iterdir()):
                    if f.is_file() and f.suffix.lower() in config.VIDEO_EXTENSIONS:
                        return f
    except OSError:
        pass
    return None


def _local_sidecars(folder: Path, stem: str | None = None) -> dict:
    """Find local poster/backdrop/nfo next to the media."""
    found = {}
    try:  # one listing instead of ~30 single lookups: on a busy NAS each of them can take seconds
        names = set(os.listdir(folder))
        exists = lambda p: p.name in names  # noqa: E731
    except OSError:
        exists = lambda p: p.exists()  # noqa: E731
    candidates = ["poster", "folder", "cover"] + ([stem, f"{stem}-poster"] if stem else [])
    for base in candidates:
        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            p = folder / f"{base}{ext}"
            if exists(p):
                found.setdefault("poster", p)
    for base in ["fanart", "backdrop", "background"] + ([f"{stem}-fanart"] if stem else []):
        for ext in (".jpg", ".jpeg", ".png", ".webp"):
            p = folder / f"{base}{ext}"
            if exists(p):
                found.setdefault("backdrop", p)
    for base in ([stem] if stem else []) + ["movie", "tvshow"]:
        p = folder / f"{base}.nfo"
        if exists(p):
            found.setdefault("nfo", p)
    return found


def _parse_nfo(path: Path) -> dict:
    out = {}
    try:
        text = path.read_text(errors="ignore")
    except OSError:
        return out
    for tag in ("title", "plot", "year", "rating", "tmdbid", "imdbid"):
        m = re.search(rf"<{tag}>(.*?)</{tag}>", text, re.S | re.I)
        if m:
            out[tag] = re.sub(r"<!\[CDATA\[|\]\]>", "", m.group(1)).strip()
    m = re.search(r'<uniqueid[^>]*type="tmdb"[^>]*>(\d+)</uniqueid>', text, re.I)
    if m:
        out["tmdbid"] = m.group(1)
    m = re.search(r'<uniqueid[^>]*type="imdb"[^>]*>(tt\d+)</uniqueid>', text, re.I)
    if m:
        out["imdbid"] = m.group(1)
    m = re.search(r"<genre>(.*?)</genre>", text, re.S | re.I)
    if m:
        out["genres"] = [g.strip() for g in re.findall(r"<genre>(.*?)</genre>", text, re.S | re.I)]
    return out


class Unreadable(Exception):
    """A file shows up in the folder listing but cannot be opened (e.g. SMB "delete pending": deleted on the NAS while
    another client still holds it open). One such file must not abort the scan of the whole library."""


def _needs_probe(existing: dict | None, st: os.stat_result) -> bool:
    return not existing or existing["mtime"] != int(st.st_mtime) or existing["size"] != st.st_size or not existing["media_info"]


def _upsert_file_item(library_id: int, item_type: str, parent_id: int | None, title: str, year: int | None,
                      path: Path, season: int | None = None, episode: int | None = None, probe: dict | None = None,
                      do_probe: bool = True) -> int:
    try:
        st = path.stat()
    except OSError as e:
        log.warning("Datei übersprungen (gelistet, aber nicht lesbar - auf der NAS gelöscht und noch geöffnet?): %s (%s)", path, e.strerror or e)
        raise Unreadable(str(path)) from e
    existing = db.q1("SELECT * FROM items WHERE path = ?", (str(path),))
    now = db.now()
    if probe is None and do_probe and _needs_probe(existing, st):
        probe = ffmpeg.probe(str(path))
    fields = {
        "library_id": library_id, "type": item_type, "parent_id": parent_id,
        "season_number": season, "episode_number": episode, "size": st.st_size, "mtime": int(st.st_mtime),
        "missing": 0, "updated_at": now,
    }
    if probe:
        from . import langverify  # noqa: PLC0415
        langverify.apply_to(probe, st.st_size, int(st.st_mtime))  # wrong language tags found earlier in this very file
        fields.update({
            "duration": probe["duration"], "container": probe["container"], "video_codec": probe["video_codec"],
            "audio_codec": probe["audio_codec"], "width": probe["width"], "height": probe["height"],
            "bitrate": probe["bitrate"], "media_info": json.dumps({"streams": probe["streams"], "chapters": probe["chapters"], "tags": probe.get("tags", {})}),
        })
    if not do_probe and not (existing and existing["media_info"]):
        fields["media_info"] = "{}"  # photos: nothing to probe, mark as seen
    if existing:
        if existing["size"] and (existing["size"] != st.st_size or (existing["mtime"] or 0) != int(st.st_mtime)):
            # a new file under the same name (e.g. Sonarr upgrade): intro/credits marks and audio fingerprints belong to the
            # old file - drop them, the detection after the scan analyses the episode again
            db.ex("DELETE FROM fingerprints WHERE item_id = ?", (existing["id"],))
            db.ex("DELETE FROM segments WHERE item_id = ? AND source = 'auto'", (existing["id"],))
        if not existing["metadata_fetched"]:
            fields.update({"title": title, "sort_title": sort_key(title), "year": year})
        sets = ", ".join(f"{k} = ?" for k in fields)
        db.ex(f"UPDATE items SET {sets} WHERE id = ?", (*fields.values(), existing["id"]))
        return existing["id"]
    fields.update({"title": title, "sort_title": sort_key(title), "year": year, "path": str(path), "added_at": now})
    cols = ", ".join(fields)
    return db.ex(f"INSERT INTO items({cols}) VALUES({', '.join('?' * len(fields))})", tuple(fields.values()))


def reread(item_id: int) -> None:
    """Read one known file again after it changed in place (e.g. its language tag was corrected by another program)."""
    i = db.q1("SELECT * FROM items WHERE id = ?", (item_id,))
    if i and i["path"]:
        _upsert_file_item(i["library_id"], i["type"], i["parent_id"], i["title"], i["year"], Path(i["path"]), i["season_number"], i["episode_number"])


def _upsert_container_item(library_id: int, item_type: str, parent_id: int | None, title: str, year: int | None,
                           season: int | None = None, path: str | None = None, folder: str | None = None,
                           old_title: str | None = None, force_year: bool = False) -> int:
    if item_type == "folder":  # photo/other-video folders are keyed by their directory
        existing = db.q1("SELECT * FROM items WHERE path = ?", (path,))
    elif item_type in ("artist", "album"):
        existing = db.q1("SELECT * FROM items WHERE library_id = ? AND type = ? AND IFNULL(parent_id,0) = IFNULL(?,0) AND lower(title) = lower(?)",
                         (library_id, item_type, parent_id, title))
        if not existing and old_title and old_title.lower() != title.lower():
            # the title now comes from the Lidarr folder: rename the album found by its former (tag) title
            # instead of creating a second one, so cover and play state stay
            existing = db.q1("SELECT * FROM items WHERE library_id = ? AND type = ? AND IFNULL(parent_id,0) = IFNULL(?,0) AND lower(title) = lower(?)",
                             (library_id, item_type, parent_id, old_title))
            if existing:
                db.ex("UPDATE items SET title = ?, sort_title = ? WHERE id = ?", (title, sort_key(title), existing["id"]))
    elif item_type == "show":
        # a show is identified by its folder: after TMDB renamed it ("GOT" -> "Game of Thrones") the title no longer
        # matches the folder name, and matching by title would create a new show and lose the identification
        existing = (db.q1("SELECT * FROM items WHERE library_id = ? AND type = 'show' AND folder = ?", (library_id, folder)) if folder else None) or \
            db.q1("""SELECT * FROM items WHERE library_id = ? AND type = 'show' AND lower(title) = lower(?)
                     AND (? IS NULL OR year IS NULL OR year = ?) ORDER BY (folder IS NOT NULL AND folder = ?) DESC, id LIMIT 1""",
                  (library_id, title, year, year, folder))
        if existing and folder and existing.get("folder") and existing["folder"] != folder and os.path.isdir(existing["folder"]):
            existing = None  # two different folders with the same show name: keep them apart
    else:
        existing = db.q1("SELECT * FROM items WHERE parent_id = ? AND type = 'season' AND season_number = ?", (parent_id, season))
    now = db.now()
    if existing:
        year_sql = "COALESCE(?, year)" if force_year else "COALESCE(year, ?)"
        db.ex(f"UPDATE items SET missing = 0, updated_at = ?, parent_id = ?, year = {year_sql}, folder = COALESCE(?, folder) WHERE id = ?",
              (now, parent_id, year, folder, existing["id"]))
        return existing["id"]
    return db.ex(
        "INSERT INTO items(library_id, type, parent_id, title, sort_title, year, season_number, path, folder, added_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (library_id, item_type, parent_id, title, sort_key(title), year, season, path, folder, now, now),
    )


def _apply_local_metadata(item_id: int, sidecars: dict) -> None:
    if "nfo" in sidecars:
        nfo = _parse_nfo(sidecars["nfo"])
        sets, vals = [], []
        if nfo.get("plot"):
            sets.append("overview = ?"); vals.append(nfo["plot"])
        if nfo.get("tmdbid", "").isdigit():
            sets.append("tmdb_id = ?"); vals.append(int(nfo["tmdbid"]))
        if nfo.get("imdbid"):
            sets.append("imdb_id = ?"); vals.append(nfo["imdbid"])
        if nfo.get("genres"):
            sets.append("genres = ?"); vals.append(", ".join(nfo["genres"]))
        try:
            if nfo.get("rating"):
                sets.append("rating = ?"); vals.append(float(nfo["rating"].replace(",", ".")))
        except ValueError:
            pass
        if sets:
            db.ex(f"UPDATE items SET {', '.join(sets)} WHERE id = ?", (*vals, item_id))
    for kind in ("poster", "backdrop"):
        if kind in sidecars:
            metadata.store_image(item_id, kind, sidecars[kind].read_bytes())


def _scan_movies(lib: dict, roots: list[Path]) -> int:
    by_file = library_options(lib)["scanner"] == "movie_file"
    return sum(_scan_movies_root(lib, r, by_file) for r in roots)


def _scan_movies_root(lib: dict, root: Path, by_file: bool = False, start: Path | None = None) -> int:
    count = 0
    for dirpath, dirnames, filenames in os.walk(start or root):
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d.lower() not in EXTRA_DIRS]
        folder = Path(dirpath)
        videos = sorted(p for p in (folder / f for f in filenames) if _is_video(p) and not _is_trailer(p))
        if start is None:
            drain_pending()
        if not videos:
            continue
        # Bevorzugt: eine Datei pro Ordner = ein Film. Mehrere Dateien = jede ist ein Film.
        for v in videos:
            if folder != root and len(videos) == 1 and not by_file:
                title, year = parse_movie_name(folder.name)
                if title == "Unbekannt":
                    title, year = parse_movie_name(v.stem)
            else:
                title, year = parse_movie_name(v.stem)
            scan_state["progress"] = title
            _check_cancel()
            try:
                item_id = _upsert_file_item(lib["id"], "movie", None, title, year, v)
            except Unreadable:
                continue
            _apply_local_metadata(item_id, _local_sidecars(folder, v.stem))
            count += 1
    return count


def _season_from_dirs(show_dir: Path, folder: Path) -> int | None:
    """Season number from the folder names between show and file: 'Season 2', 'Staffel 2', '2 - Tom Baker'."""
    try:
        parts = folder.relative_to(show_dir).parts
    except ValueError:
        parts = ()
    for name in parts:
        m = SEASON_DIR_RE.search(name) or LEADING_NUM_RE.match(name)
        if m:
            return int(m.group(1))
    return None


def _scan_tv(lib: dict, roots: list[Path]) -> int:
    return sum(_scan_tv_root(lib, r) for r in roots)


def _scan_tv_root(lib: dict, root: Path) -> int:
    count = 0
    duplicates: list[str] = []
    for show_dir in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
        count += _scan_show(lib, show_dir, duplicates)
        drain_pending()
    if duplicates:  # forget items that are now known duplicates (created by older scans)
        db.ex(f"DELETE FROM items WHERE path IN ({','.join('?' * len(duplicates))})", duplicates)
    return count


def _scan_show(lib: dict, show_dir: Path, duplicates: list[str]) -> int:
    """Einen einzelnen Serien-Ordner einlesen (Staffeln + Folgen). Doppelte Folgen werden in
    'duplicates' gesammelt und vom Aufrufer entfernt."""
    count = 0
    title, year = parse_show_name(show_dir.name)
    scan_state["progress"] = title
    _check_cancel()
    show_id = _upsert_container_item(lib["id"], "show", None, title, year, folder=str(show_dir))
    _apply_local_metadata(show_id, _local_sidecars(show_dir))
    season_ids: dict[int, int] = {}
    # Pass 1: collect files per season; files without an episode number get sequential numbers
    # after the highest parsed one (sorted by path, so numbering is stable across scans).
    per_season: dict[int, list[tuple[Path, int | None, str]]] = {}
    for dirpath, dirnames, filenames in os.walk(show_dir):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d.lower() not in EXTRA_DIRS)
        folder = Path(dirpath)
        for f in sorted(filenames):
            p = folder / f
            if not _is_video(p):
                continue
            season, episode, ep_title = parse_episode(f)
            if episode is None and _is_trailer(p):  # '<show> (2019)-trailer.mp4' next to the seasons (Trailarr)
                continue
            if season is None:
                season = _season_from_dirs(show_dir, folder)
            if season is None:
                season = 1
            if episode is None:
                # "GoT - 101 - Winter is Coming": three/four digits = season + episode, when the season matches the folder
                m = SEASON_EP_DIGITS_RE.search(Path(f).stem)
                if m and int(m.group(1)) == season:
                    episode = int(m.group(2))
                    rest = clean_title(re.sub(r"^[\s._-]+", "", Path(f).stem[m.end():]))
                    ep_title = rest if rest and rest != "Unbekannt" else f"Episode {episode}"
            if episode is None and folder != show_dir:
                # "091 - Talons of Weng Chiang/Talons 1 of 6.avi": folder names the story, file the part
                folder_is_season = folder.parent == show_dir and bool(SEASON_DIR_RE.search(folder.name) or LEADING_NUM_RE.match(folder.name))
                story = "" if folder_is_season else clean_title(re.sub(r"^\s*\d+\s*[-._]\s*", "", folder.name))
                pm = PART_RE.search(p.stem)
                if story and story != "Unbekannt":
                    ep_title = f"{story} ({pm.group(1)}/{pm.group(2)})" if pm else story
            per_season.setdefault(season, []).append((p, episode, ep_title))
    for season, files in sorted(per_season.items()):
        season_ids[season] = _upsert_container_item(lib["id"], "season", show_id,
                                                     f"Staffel {season}" if season else "Specials", None, season)
        next_num = max((e for _, e, _ in files if e is not None), default=0) + 1
        seen: set[int] = set()
        # the same episode twice (copies in two folders): keep the largest file, skip the rest instead of
        # numbering the copies as episodes 11, 12, ... that don't exist
        def _size(p):
            try:
                return p.stat().st_size
            except OSError:
                return 0
        parsed = sorted((x for x in files if x[1] is not None), key=lambda x: (x[1], -_size(x[0])))
        files = parsed + [x for x in files if x[1] is None]
        for p, episode, ep_title in files:
            if episode is not None and episode in seen:
                log.info("Doppelte Folge übersprungen: %s", p)
                duplicates.append(str(p))
                continue
            if episode is None:
                while next_num in seen:
                    next_num += 1
                episode = next_num
                next_num += 1
            seen.add(episode)
            sidecars = _local_sidecars(p.parent)
            if "poster" in sidecars and p.parent != show_dir and not db.q1("SELECT has_poster FROM items WHERE id = ? AND has_poster > 0", (season_ids[season],)):
                metadata.store_image(season_ids[season], "poster", sidecars["poster"].read_bytes())
            try:
                # Sonarr names double-episode files "A + B": shown as "A / B" like every other double episode
                eid = _upsert_file_item(lib["id"], "episode", season_ids[season], re.sub(r"\s+\+\s+", " / ", ep_title), year, p, season, episode)
            except Unreadable:
                continue
            end = parse_episode_end(p.name)  # one file holding two episodes (S09E23-E24): remember the last number
            db.ex("UPDATE items SET extra = json_set(COALESCE(extra, '{}'), '$.episode_end', ?) WHERE id = ?", (end, eid)) if end else \
                db.ex("UPDATE items SET extra = json_remove(extra, '$.episode_end') WHERE id = ? AND json_extract(extra, '$.episode_end') IS NOT NULL", (eid,))
            count += 1
    return count


# ---------------------------------------------------------------- gemischt (Serien + Filme in einer Mediathek)

MIXED_MOVIE_DIRS = {"filme", "film", "movies", "movie", "kinofilme", "spielfilme"}
MIXED_TV_DIRS = {"serien", "serie", "series", "tv", "shows", "staffeln"}


def _has_buckets(folder: Path) -> bool:
    """True if the folder itself contains a 'Filme' or 'Serien' subfolder (a nested collection, e.g. the per-user
    folder of uploads: <root>/<User>/Filme, <root>/<User>/Serien)."""
    try:
        return any(c.is_dir() and c.name.strip().lower() in MIXED_MOVIE_DIRS | MIXED_TV_DIRS for c in folder.iterdir())
    except OSError:
        return False


def _scan_mixed(lib: dict, roots: list[Path]) -> int:
    """Eine Mediathek, die Serien und Filme gemischt enthält. Unterordner 'Filme' werden als Filme
    eingelesen, 'Serien' als Serien; ein Ordner, der selbst solche Unterordner hat, ist eine verschachtelte
    Sammlung (Benutzer-Ordner von Uploads); jeder andere Ordner direkt unter dem Wurzelpfad gilt als
    einzelne Serie (lose Serien-Ordner ohne 'Serien'-Zwischenordner funktionieren so weiterhin)."""
    count = 0
    for root in roots:
        duplicates: list[str] = []
        for sub in sorted(p for p in root.iterdir() if p.is_dir() and not p.name.startswith(".")):
            low = sub.name.strip().lower()
            if low in MIXED_MOVIE_DIRS:
                count += _scan_movies_root(lib, sub)
            elif low in MIXED_TV_DIRS:
                count += _scan_tv_root(lib, sub)
            elif _has_buckets(sub):  # z. B. Uploads/<Benutzer>/Filme + Serien
                count += _scan_mixed(lib, [sub])
            else:  # loser Serien-Ordner direkt unter dem Wurzelpfad
                count += _scan_show(lib, sub, duplicates)
        if duplicates:  # doppelte Folgen, die ältere Scans angelegt haben, entfernen
            db.ex(f"DELETE FROM items WHERE path IN ({','.join('?' * len(duplicates))})", duplicates)
    return count


# ---------------------------------------------------------------- music

def _is_audio(p: Path) -> bool:
    return p.suffix.lower() in config.AUDIO_EXTENSIONS and not p.name.startswith(".")


def _num(v) -> int | None:
    m = re.match(r"\s*(\d+)", str(v or ""))
    return int(m.group(1)) if m else None


def _year(v) -> int | None:
    m = re.search(r"(19|20)\d{2}", str(v or ""))
    return int(m.group(0)) if m else None


LIDARR_ALBUM_RE = re.compile(r"^(.+?) \((\d{4})\)$")  # Lidarr album folder "Album (YYYY)"
TRACK_PREFIX_RE =re.compile(r"^\s*(?:(\d{1,2})[-.])?(\d{1,3})(?:\s*[-._]\s*|\s+)(.+)$")  # "1-03 - Titel", "03. Titel"


def _scan_music(lib: dict, roots: list[Path]) -> int:
    """Artist -> album -> track; artist = artist folder, else album-artist tag; album/title from tags:
    <root>/<Artist>/<Album>/<NN Title>.flac"""
    use_tags = library_options(lib)["scanner"] != "music_folders"
    count = 0
    artist_art_done: set[int] = set()
    for root in roots:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
            folder = Path(dirpath)
            tracks = sorted(folder / f for f in filenames if _is_audio(folder / f))
            if not tracks:
                continue
            rel = folder.relative_to(root).parts
            folder_artist = rel[0] if len(rel) >= 2 else None
            folder_album = rel[-1] if rel else None
            sidecars = _local_sidecars(folder)
            # read the whole folder first: an album keeps ONE album artist, so a duet ("Queen & David Bowie") or a
            # guest track without an album-artist tag does not split the album off to a second artist
            entries = []
            for t in tracks:
                st = t.stat()
                existing = db.q1("SELECT * FROM items WHERE path = ?", (str(t),))
                probe = ffmpeg.probe(str(t)) if _needs_probe(existing, st) else None
                tags = (probe or {}).get("tags") if probe else db.item_media_info(existing or {}).get("tags", {})
                entries.append((t, probe, (tags or {}) if use_tags else {}))
            # the artist folder wins (Lidarr files every album under its canonical artist, even when a release is
            # credited differently, e.g. "Spike and the Gimme Gimmes" in "Me First and the Gimme Gimmes/");
            # tags only decide for loose albums without an artist folder
            album_artist = folder_artist or next((aa for _, _, tg in entries
                                                  if (aa := (tg.get("album_artist") or tg.get("albumartist") or "").strip())), "")
            if not album_artist and use_tags:
                album_artist = folder_artist or ""
            if not album_artist:
                counts = Counter((tg.get("artist") or "").strip() for _, _, tg in entries if (tg.get("artist") or "").strip())
                album_artist = counts.most_common(1)[0][0] if counts else ""
            for t, probe, tags in entries:
                artist = (album_artist or tags.get("artist") or folder_artist or "Unbekannter Künstler").strip()
                album = (tags.get("album") or folder_album or "Unbekanntes Album").strip()
                year = _year(tags.get("date"))
                old_album = None
                lm = LIDARR_ALBUM_RE.match(folder_album) if folder_artist and len(rel) == 2 else None
                if lm:  # Lidarr folder "Album (YYYY)": its name and year beat the tags (no "[Remastered]", no re-release year)
                    old_album, album = album, lm.group(1).strip()
                    year = int(lm.group(2))
                m = TRACK_PREFIX_RE.match(t.stem)
                title = (tags.get("title") or (m.group(3) if m else None) or t.stem).strip()
                track_no = _num(tags.get("track")) or (int(m.group(2)) if m else None)
                disc = _num(tags.get("disc")) or (int(m.group(1)) if m and m.group(1) else None)
                scan_state["progress"] = f"{artist} – {album}"
                _check_cancel()
                artist_id = _upsert_container_item(lib["id"], "artist", None, artist, None)
                if artist_id not in artist_art_done:
                    # artist picture/backdrop: local folder.jpg/fanart.jpg in the artist folder first, then Lidarr
                    artist_art_done.add(artist_id)
                    art = _local_sidecars(root / folder_artist) if folder_artist else {}
                    missing = []
                    for kind in ("poster", "backdrop"):
                        if db.q1(f"SELECT 1 FROM items WHERE id = ? AND has_{kind} > 0", (artist_id,)):
                            continue
                        if kind in art:
                            metadata.store_image(artist_id, kind, art[kind].read_bytes())
                        else:
                            missing.append(kind)
                    if missing and lidarr.configured():
                        mbid = tags.get("musicbrainz_albumartistid") or tags.get("musicbrainz_artistid")
                        for kind, data in lidarr.artist_images(artist, mbid, tuple(missing)).items():
                            metadata.store_image(artist_id, kind, data)
                album_id = _upsert_container_item(lib["id"], "album", artist_id, album, year, old_title=old_album, force_year=bool(lm))
                if "poster" in sidecars and not db.q1("SELECT 1 FROM items WHERE id = ? AND has_poster > 0", (album_id,)):
                    metadata.store_image(album_id, "poster", sidecars["poster"].read_bytes())
                try:
                    item_id = _upsert_file_item(lib["id"], "track", album_id, title, year, t, disc, track_no, probe=probe)
                except Unreadable:
                    continue
                if tags.get("genre"):
                    db.ex("UPDATE items SET genres = ? WHERE id = ?", (tags["genre"], item_id))
                count += 1
    return count


# ---------------------------------------------------------------- photos / other videos (folder based)

def _scan_folders(lib: dict, roots: list[Path], item_type: str) -> int:
    """Folder tree as it is on disk: every directory with content becomes a 'folder' item,
    files are 'photo' (no probe) or 'video' (probed for playback)."""
    is_media = (lambda p: p.suffix.lower() in config.PHOTO_EXTENSIONS and not p.name.startswith(".")) if item_type == "photo" else _is_video
    count = 0
    for root in roots:
        folder_ids: dict[Path, int | None] = {root: None}
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(d for d in dirnames if not d.startswith(".") and d not in ("@eaDir", "#recycle", "$RECYCLE.BIN"))
            folder = Path(dirpath)
            files = sorted(folder / f for f in filenames if is_media(folder / f))
            if folder != root:
                parent = folder_ids.get(folder.parent)
                title = folder.name if item_type == "photo" else clean_title(folder.name)
                folder_ids[folder] = _upsert_container_item(lib["id"], "folder", parent, title, None, path=str(folder))
            parent_id = folder_ids[folder]
            scan_state["progress"] = str(folder.relative_to(root)) if folder != root else lib["name"]
            _check_cancel()
            for f in files:
                try:
                    if item_type == "photo":
                        try:
                            year = time.localtime(f.stat().st_mtime).tm_year
                        except OSError:
                            year = None  # _upsert_file_item reports and skips it
                        _upsert_file_item(lib["id"], "photo", parent_id, f.stem, year, f, do_probe=False)
                    else:
                        title, year = parse_movie_name(f.stem)
                        item_id = _upsert_file_item(lib["id"], "video", parent_id, title, year, f)
                        _apply_local_metadata(item_id, _local_sidecars(folder, f.stem))
                except Unreadable:
                    continue
                count += 1
    return count


def library_roots(lib_id: int) -> list[str]:
    return [r["path"] for r in db.q("SELECT path FROM library_folders WHERE library_id = ? ORDER BY id", (lib_id,))]


def library_options(lib: dict) -> dict:
    try:
        opts = json.loads(lib.get("options") or "{}")
    except ValueError:
        opts = {}
    defaults = {"scanner": DEFAULT_SCANNER.get(lib.get("type"), "folders"), "agent": "tmdb" if lib.get("type") in ("movie", "tv", "mixed") else "local",
                "visibility": "all", "trailers": True, "rating_country": "", "auto_scan": True, "auto_optimize": True,
                "audiobook": None}  # None: follows the library icon ("book" = audiobooks)
    return {**defaults, **{k: v for k, v in opts.items() if k in defaults}}


# selectable in the library dialog (Erweitert): scanner variants per type
SCANNER_CHOICES = {
    "movie": {"movie_folder": "Laterna Filme (Titel aus dem Ordnernamen)", "movie_file": "Laterna Filme (Titel aus dem Dateinamen)"},
    "tv": {"tv": "Laterna Serien"},
    "music": {"music_tags": "Laterna Musik (Tags der Dateien)", "music_folders": "Laterna Musik (nur Ordnernamen)"},
    "photo": {"folders": "Laterna Fotos (Ordnerstruktur)"},
    "other": {"folders": "Laterna Videos (Ordnerstruktur)"},
    "mixed": {"mixed": "Laterna Gemischt (Ordner 'Serien' + 'Filme')"},
}
DEFAULT_SCANNER = {t: next(iter(c)) for t, c in SCANNER_CHOICES.items()}


SCANNERS = {
    "movie": _scan_movies,
    "tv": _scan_tv,
    "music": _scan_music,
    "photo": lambda lib, roots: _scan_folders(lib, roots, "photo"),
    "other": lambda lib, roots: _scan_folders(lib, roots, "video"),
    "mixed": _scan_mixed,
}


def _remove_empty_containers(lib_id: int) -> None:
    db.ex("DELETE FROM items WHERE library_id = ? AND type = 'season' AND id NOT IN (SELECT DISTINCT parent_id FROM items WHERE parent_id IS NOT NULL AND missing = 0 AND type = 'episode')", (lib_id,))
    db.ex("DELETE FROM items WHERE library_id = ? AND type = 'show' AND id NOT IN (SELECT DISTINCT parent_id FROM items WHERE parent_id IS NOT NULL AND type = 'season')", (lib_id,))
    db.ex("DELETE FROM items WHERE library_id = ? AND type = 'album' AND id NOT IN (SELECT DISTINCT parent_id FROM items WHERE parent_id IS NOT NULL AND missing = 0 AND type = 'track')", (lib_id,))
    db.ex("DELETE FROM items WHERE library_id = ? AND type = 'artist' AND id NOT IN (SELECT DISTINCT parent_id FROM items WHERE parent_id IS NOT NULL AND type = 'album')", (lib_id,))
    for _ in range(20):  # nested folders: repeat until no empty folder is left
        before = db.q1("SELECT COUNT(*) AS c FROM items WHERE library_id = ? AND type = 'folder'", (lib_id,))["c"]
        db.ex("""DELETE FROM items WHERE library_id = ? AND type = 'folder' AND id NOT IN
                 (SELECT DISTINCT parent_id FROM items WHERE parent_id IS NOT NULL AND (missing = 0 OR type = 'folder'))""", (lib_id,))
        if db.q1("SELECT COUNT(*) AS c FROM items WHERE library_id = ? AND type = 'folder'", (lib_id,))["c"] == before:
            break


def _listed(path: str, listings: dict[str, set[str] | None]) -> bool:
    """File present = its name shows up in the directory listing. os.path.exists is not enough on SMB:
    after a rename by another client an SMB server (e.g. QNAP) still answers the old name, so renamed files would stay as duplicates."""
    folder, name = os.path.split(path)
    if folder not in listings:
        try:
            listings[folder] = set(os.listdir(folder))
        except OSError:
            listings[folder] = None
    return listings[folder] is not None and name in listings[folder]


def scan_library(lib_id: int, refresh_metadata: bool = True) -> dict:
    lib = db.q1("SELECT * FROM libraries WHERE id = ?", (lib_id,))
    if not lib:
        return {"error": "Bibliothek nicht gefunden"}
    from . import shares  # local import: shares imports db, keeps module graph flat
    folders = library_roots(lib_id) or [lib["path"]]
    roots = [Path(f) for f in folders if shares.path_available(f)]
    offline = [f for f in folders if Path(f) not in roots]
    if not roots:
        # Never scan a library whose share is not mounted: everything would be flagged missing.
        log.warning("Scan übersprungen, Pfad nicht erreichbar (Freigabe nicht eingebunden?): %s", ", ".join(folders))
        return {"error": f"Pfad nicht erreichbar: {', '.join(folders)}"}
    if offline:
        log.warning("Bibliothek %s: Ordner nicht erreichbar, werden ausgelassen: %s", lib["name"], ", ".join(offline))
    scan_state.update({"running": True, "library": lib["name"], "progress": "", "last_error": None, "cancel": False,
                       "lib_index": _batch["index"], "lib_total": _batch["total"], "phase": "files", "done": 0, "total": 0})
    try:
        started = db.now()
        count = SCANNERS[lib["type"]](lib, roots)
        # mark missing files - only below folders that were actually scanned
        prefixes = tuple(str(r).rstrip("/") + "/" for r in roots)
        listings: dict[str, set[str] | None] = {}
        for row in db.q("SELECT id, path FROM items WHERE library_id = ? AND path IS NOT NULL", (lib["id"],)):
            if _is_extra_path(row["path"], prefixes):  # trailers/extras picked up by older scans were never media
                db.ex("DELETE FROM items WHERE id = ?", (row["id"],))
                continue
            if row["path"].startswith(prefixes) or not row["path"].startswith(tuple(f.rstrip("/") + "/" for f in offline)):
                if not _listed(row["path"], listings):
                    db.ex("UPDATE items SET missing = 1 WHERE id = ?", (row["id"],))
        _after_scan(lib, started, count, refresh_metadata)
        return {"library": lib["name"], "items": count}
    except ScanCancelled:
        log.info("Scan von %s abgebrochen", lib["name"])
        scan_state["last_error"] = "abgebrochen"
        return {"error": "abgebrochen"}
    except Exception as e:  # noqa: BLE001
        log.exception("Scan fehlgeschlagen")
        scan_state["last_error"] = str(e)
        return {"error": str(e)}
    finally:
        scan_state.update({"running": False, "library": None, "progress": ""})


def _after_scan(lib: dict, started: int, count: int, refresh_metadata: bool = True, full: bool = True,
                only_ids: list[int] | None = None) -> None:
    """Everything after reading files: trash, empty seasons/shows, language flags, age ratings, metadata, intros."""
    from . import serverconf
    if serverconf.get("empty_trash"):  # "Papierkorb leeren": forget files that are gone
        db.ex("DELETE FROM items WHERE library_id = ? AND missing = 1 AND path IS NOT NULL", (lib["id"],))
    _remove_empty_containers(lib["id"])
    if lib["type"] == "music" and lib.get("icon") == "book":  # audiobooks: covers/texts from Listenarr
        from . import audiobooks
        threading.Thread(target=audiobooks.backfill, daemon=True, name="laterna-listenarr").start()
    if lib["type"] in ("movie", "tv", "mixed", "other"):
        from . import langs
        conn = db.connect()
        try:
            langs.refresh_all(conn)  # flags on the posters: audio languages of films, episodes, seasons, shows
        finally:
            conn.close()
    # new episodes inherit the age rating of their show
    db.ex("""UPDATE items SET age_rating = (SELECT s.age_rating FROM items s WHERE s.id = items.parent_id)
             WHERE library_id = ? AND type = 'season' AND (content_rating IS NULL OR content_rating = '')""", (lib["id"],))
    db.ex("""UPDATE items SET age_rating = (SELECT s.age_rating FROM items s WHERE s.id = items.parent_id)
             WHERE library_id = ? AND type = 'episode'""", (lib["id"],))
    if full:
        db.ex("UPDATE libraries SET last_scan = ? WHERE id = ?", (started, lib["id"]))
    new_items = db.q1("SELECT COUNT(*) AS c FROM items WHERE library_id = ? AND added_at >= ? AND path IS NOT NULL", (lib["id"], started))["c"]
    from . import webhooks
    webhooks.dispatch("library.scan", {"library": {"id": lib["id"], "name": lib["name"], "type": lib["type"]}, "files": count, "new": new_items})
    if new_items:
        webhooks.dispatch("library.new", {"library": {"id": lib["id"], "name": lib["name"], "type": lib["type"]}, "new": new_items})
    if refresh_metadata and lib["type"] in ("movie", "tv", "mixed") and library_options(lib)["agent"] == "tmdb":
        scan_state.update({"progress": "Metadaten", "phase": "metadata", "done": 0, "total": 0})
        metadata.refresh_library(lib["id"], only_ids=only_ids, progress=lambda done, total: scan_state.update({"done": done, "total": total}))
    if lib["type"] in ("movie", "mixed") and (new_items or refresh_metadata):
        # film series of the new films and the A-Z order, in the background (2026-11-29: waited up to 6 hours)
        threading.Thread(target=metadata.after_scan, daemon=True, name="laterna-series").start()
    if lib["type"] == "tv" and new_items:  # a new show of a franchise (Stargate, Dragonball) right away in year order
        threading.Thread(target=metadata.show_keys, daemon=True, name="laterna-showkeys").start()
    if lib["type"] in ("tv", "mixed"):
        from . import segments  # intro/credits of new episodes, in the background
        segments.detect_async(lib["id"])
    if lib["type"] in ("movie", "tv", "mixed", "other"):
        from . import langverify  # language of audio/subtitle tracks, in the background: no tag, or is the tag right?
        langverify.kick()


def scan_all(refresh_metadata: bool = True, scheduled: bool = False) -> list[dict]:
    """scheduled=True (periodic/startup scan) skips libraries with automatic updates switched off."""
    if not _scan_lock.acquire(blocking=False):
        return [{"error": "Scan läuft bereits"}]
    try:
        libs = [lib for lib in db.q("SELECT * FROM libraries ORDER BY id") if not (scheduled and not library_options(lib)["auto_scan"])]
        out = []
        for i, lib in enumerate(libs):
            _batch.update({"index": i, "total": len(libs)})
            r = scan_library(lib["id"], refresh_metadata)
            out.append(r)
            drain_pending()
            if r.get("error") == "abgebrochen":
                break
        return out
    finally:
        _batch.update({"index": 0, "total": 1})
        _scan_lock.release()


_queued: set[int] = set()  # single libraries waiting for a running scan


def _low_priority() -> None:
    """Lower the scheduling priority of the calling scan thread (Linux: per thread), so page requests and playback come
    first while a scan reads a share (2026-11-23: the start page took minutes during a scan). ffprobe runs niced already."""
    try:
        os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), 10)
    except (AttributeError, OSError):
        pass


def _scan_one(lib_id: int) -> None:
    """Scans one library; waits for a running scan instead of being dropped (e.g. "Serien" added in the setup wizard
    while "Filme" is still being read). A full scan holds _scan_lock; anything else running is waited for."""
    _low_priority()
    try:
        with _scan_lock:
            while scan_state["running"]:
                time.sleep(1)
            _queued.discard(lib_id)
            scan_library(lib_id)
    finally:
        _queued.discard(lib_id)


def scan_async(lib_id: int | None = None, scheduled: bool = False) -> bool:
    if lib_id:
        if lib_id not in _queued:
            _queued.add(lib_id)
            threading.Thread(target=_scan_one, args=(lib_id,), daemon=True, name="laterna-scan").start()
        return True
    if scan_state["running"]:
        return False
    threading.Thread(target=lambda: (_low_priority(), scan_all(scheduled=scheduled)), daemon=True, name="laterna-scan").start()
    return True


def folder_signature(lib_id: int) -> str:
    """Cheap change indicator: mtimes of the library folders and their direct subfolders."""
    parts = []
    for root in library_roots(lib_id):
        try:
            parts.append(f"{root}:{os.stat(root).st_mtime_ns}")
            with os.scandir(root) as it:
                for e in it:
                    if e.is_dir(follow_symlinks=False) and not e.name.startswith("."):
                        parts.append(f"{e.name}:{e.stat().st_mtime_ns}")
        except OSError:
            parts.append(f"{root}:offline")
    return "|".join(sorted(parts))


def scan_many_async(lib_ids: list[int]) -> None:
    """Scan several libraries one after another (e.g. after assigning subfolders), waiting for a running scan."""
    def run():
        for lib_id in lib_ids:
            for _ in range(3600):
                if not scan_state["running"] and _scan_lock.acquire(blocking=False):
                    break
                time.sleep(1)
            else:
                continue
            try:
                scan_library(lib_id)
            finally:
                _scan_lock.release()
    threading.Thread(target=run, daemon=True, name="laterna-scan-queue").start()


# ---------------------------------------------------------------- targeted scans
# Sonarr/Radarr call /api/hooks/arr after every import, upgrade, rename and delete; the change detection reports changed
# show/movie folders. Both only rescan that one folder (seconds) instead of the whole library.
_pending: dict[tuple[int, str], float] = {}
_pending_lock = threading.Lock()
_pending_event = threading.Event()
_worker: threading.Thread | None = None
DEBOUNCE = 5  # seconds without new reports before scanning (a season pack imports many files in a row)


def hook_token() -> str:
    tok = db.get_setting("arr_hook_token")
    if not tok:
        import secrets
        tok = secrets.token_urlsafe(24)
        db.set_setting("arr_hook_token", tok)
    return tok


def resolve_path(path: str) -> tuple[dict, Path, Path] | None:
    """(library, root, unit) for a path - also paths of other containers: Sonarr's /data/Serien/Friends is
    /mnt/shares/nas/Serien/Friends here (matched by the library folder's name). unit = show/movie folder below root."""
    p = (path or "").rstrip("/")
    if not p:
        return None
    candidates = []
    for lib in db.q("SELECT * FROM libraries"):
        for root in library_roots(lib["id"]) or [lib["path"]]:
            r = root.rstrip("/")
            if p == r or p.startswith(r + "/"):
                candidates.append((0, lib, Path(r), Path(p)))
                continue
            marker = "/" + os.path.basename(r) + "/"
            i = p.find(marker)
            if i >= 0:
                candidates.append((1, lib, Path(r), Path(r) / p[i + len(marker):]))
    for _, lib, root, target in sorted(candidates, key=lambda c: c[0]):
        if not root.is_dir():
            continue
        rel = target.relative_to(root).parts
        return lib, root, (root / rel[0]) if rel else root
    return None


def queue_paths(paths: list[str]) -> list[str]:
    out = []
    for path in paths:
        hit = resolve_path(path)
        if not hit:
            log.info("Kein Mediathek-Ordner für %s", path)
            continue
        lib, _root, unit = hit
        with _pending_lock:
            _pending[(lib["id"], str(unit))] = time.time()
        out.append(str(unit))
    if out:
        _start_worker()
        _pending_event.set()
    return out


def queue_units(lib_id: int, units: list[str]) -> None:
    with _pending_lock:
        for u in units:
            _pending[(lib_id, u)] = time.time()
    _start_worker()
    _pending_event.set()


def _start_worker() -> None:
    global _worker
    with _pending_lock:
        if _worker is None or not _worker.is_alive():
            _worker = threading.Thread(target=_work, daemon=True, name="laterna-scan-folder")
            _worker.start()


def _work() -> None:
    while True:
        _pending_event.wait()
        while True:  # debounce
            with _pending_lock:
                last = max(_pending.values(), default=0)
            if time.time() - last >= DEBOUNCE:
                break
            time.sleep(1)
        if not _scan_lock.acquire(timeout=2):
            # a full scan is running: leave the jobs queued, it picks them up between shows/movies (drain_pending)
            continue
        try:
            with _pending_lock:
                jobs = sorted(_pending)
                _pending.clear()
                _pending_event.clear()
            for lib_id, unit in jobs:
                try:
                    scan_folder(lib_id, unit)
                except Exception:  # noqa: BLE001
                    log.exception("Ordner-Scan %s fehlgeschlagen", unit)
        finally:
            _scan_lock.release()


def scan_folder(lib_id: int, unit: str) -> dict:
    """Rescan one show/movie folder (or the whole library for mixed/music/photo libraries or the root itself)."""
    lib = db.q1("SELECT * FROM libraries WHERE id = ?", (lib_id,))
    if not lib:
        return {"error": "Bibliothek nicht gefunden"}
    roots = [Path(r) for r in (library_roots(lib_id) or [lib["path"]])]
    u = Path(unit)
    root = next((r for r in roots if u == r or str(u).startswith(str(r).rstrip("/") + "/")), None)
    if root is None or u == root or lib["type"] not in ("tv", "movie") or not root.is_dir():
        return scan_library(lib_id)
    outer = dict(scan_state) if scan_state["running"] else None  # called from inside a running full scan
    scan_state.update({"running": True, "library": lib["name"], "progress": u.name, "last_error": None, "cancel": False})
    try:
        started = db.now()
        count = 0
        if u.is_dir():
            if lib["type"] == "tv":
                duplicates: list[str] = []
                count = _scan_show(lib, u, duplicates)
                if duplicates:
                    db.ex(f"DELETE FROM items WHERE path IN ({','.join('?' * len(duplicates))})", duplicates)
            else:
                count = _scan_movies_root(lib, root, library_options(lib)["scanner"] == "movie_file", start=u)
        prefix = str(u).rstrip("/") + "/"
        listings: dict[str, set[str] | None] = {}
        for row in db.q("SELECT id, path FROM items WHERE library_id = ? AND path IS NOT NULL AND (path = ? OR substr(path, 1, ?) = ?)",
                        (lib_id, str(u), len(prefix), prefix)):
            if not _listed(row["path"], listings):
                db.ex("UPDATE items SET missing = 1 WHERE id = ?", (row["id"],))
        ids = [r["id"] for r in db.q("""SELECT id FROM items WHERE library_id = ? AND (
                                            (type = 'show' AND folder = ?) OR (type = 'movie' AND substr(path, 1, ?) = ?))""",
                                      (lib_id, str(u), len(prefix), prefix))]
        _after_scan(lib, started, count, full=False, only_ids=ids)
        log.info("Ordner neu eingelesen: %s (%d Dateien)", u, count)
        return {"library": lib["name"], "folder": str(u), "items": count}
    except ScanCancelled:
        return {"error": "abgebrochen"}
    finally:
        if outer:
            scan_state.update(outer)
        else:
            scan_state.update({"running": False, "library": None, "progress": ""})


def drain_pending() -> None:
    """Called by a running full scan between shows/movies (it holds the scan lock): handle reported folders right away
    instead of after the whole scan. Only jobs whose debounce time has passed."""
    if not _pending:
        return
    now = time.time()
    with _pending_lock:
        due = sorted(k for k, t in _pending.items() if now - t >= DEBOUNCE)
        for k in due:
            _pending.pop(k, None)
    for lib_id, unit in due:
        try:
            scan_folder(lib_id, unit)
        except ScanCancelled:
            raise
        except Exception:  # noqa: BLE001
            log.exception("Ordner-Scan %s fehlgeschlagen", unit)


def unit_signatures(lib_id: int) -> dict[str, str] | None:
    """Change detection per show/movie folder: its mtime plus the mtimes of its subfolders (season folders), so a
    file added or removed in 'Friends/Season 3' is noticed. None = library folder not reachable."""
    out: dict[str, str] = {}
    for root in library_roots(lib_id):
        try:
            with os.scandir(root) as it:
                entries = [e for e in it if not e.name.startswith(".") and not e.name.startswith("@")]
        except OSError:
            return None
        for e in entries:
            try:
                sig = str(e.stat().st_mtime_ns)
                if e.is_dir(follow_symlinks=False):
                    with os.scandir(e.path) as it2:
                        sig += "|" + ",".join(sorted(f"{c.name}:{c.stat().st_mtime_ns}" for c in it2 if c.is_dir(follow_symlinks=False)))
            except OSError:
                sig = "?"
            out[e.path] = sig
    return out


FOLDER_HINTS = (  # folder name -> suggested library type
    ("movie", ("filme", "film", "movies", "movie", "kino", "spielfilme")),
    ("tv", ("serien", "serie", "tv", "shows", "tv shows", "series", "tvshows", "fernsehen")),
    ("music", ("musik", "music", "audio", "mp3", "alben")),
    ("photo", ("fotos", "foto", "bilder", "photos", "pictures", "images")),
    ("other", ("videos", "heimvideos", "home videos", "clips", "aufnahmen")),
)


def suggest_type(folder_name: str) -> str | None:
    n = re.sub(r"[\s_\-.]+\d*$", "", folder_name.strip().lower())
    for typ, names in FOLDER_HINTS:
        if n in names:
            return typ
    return None


def ensure_initial_libraries() -> None:
    # seed only once ever: once the user has set up their libraries (or deleted a seeded one), never re-create it
    if db.get_setting("initial_libraries_seeded"):
        return
    db.set_setting("initial_libraries_seeded", "1")
    for spec in filter(None, config.LIBRARIES.split(";")):
        parts = spec.split(":", 2)
        if len(parts) != 3:
            log.warning("Ungültige LATERNA_LIBRARIES Angabe: %s", spec)
            continue
        name, typ, path = (p.strip() for p in parts)
        if typ not in SCANNERS:
            continue
        if not db.q1("SELECT id FROM libraries WHERE path = ?", (path,)) and not db.q1("SELECT id FROM library_folders WHERE path = ?", (path,)):
            lib_id = db.ex("INSERT INTO libraries(name, type, path, created_at) VALUES(?,?,?,?)", (name, typ, path, db.now()))
            db.ex("INSERT OR IGNORE INTO library_folders(library_id, path) VALUES(?,?)", (lib_id, path))
            log.info("Bibliothek angelegt: %s (%s) -> %s", name, typ, path)
