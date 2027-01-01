"""Playback: direct play with HTTP range support and on-the-fly fMP4 transcoding sessions."""
import logging
import os
import subprocess
import queue
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Iterator

from fastapi import HTTPException
from fastapi.responses import FileResponse, StreamingResponse

from . import config, db, ffmpeg

log = logging.getLogger("laterna.stream")
CHUNK = 256 * 1024


@dataclass
class Session:
    id: str
    user_id: int
    username: str
    item_id: int
    title: str
    method: str  # directplay | transcode
    quality: str
    hw: str
    login_session: str | None = None
    started: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)
    position: float = 0.0
    proc: subprocess.Popen | None = None
    cmd: list[str] = field(default_factory=list)
    bytes_sent: int = 0

    def to_dict(self) -> dict:
        return {
            "id": self.id, "user": self.username, "user_id": self.user_id, "login_session": self.login_session, "item_id": self.item_id, "title": self.title,
            "method": self.method, "quality": self.quality, "hw": self.hw,
            "started": int(self.started), "last_seen": int(self.last_seen), "position": round(self.position, 1),
            "bytes_sent": self.bytes_sent, "active": self.proc is not None and self.proc.poll() is None,
        }


SESSIONS: dict[str, Session] = {}
_lock = threading.Lock()


def active_sessions() -> list[dict]:
    with _lock:
        return [s.to_dict() for s in SESSIONS.values()]


def stop_session(session_id: str) -> None:
    with _lock:
        s = SESSIONS.pop(session_id, None)
    if s:
        _kill(s)


def _kill(s: Session) -> None:
    if s.proc and s.proc.poll() is None:
        try:
            s.proc.terminate()
            s.proc.wait(timeout=3)
        except Exception:  # noqa: BLE001
            try:
                s.proc.kill()
            except Exception:  # noqa: BLE001
                pass


def cleanup(max_idle: int = 120) -> None:
    from . import hls
    hls.purge()
    now = time.time()
    with _lock:
        stale = [k for k, s in SESSIONS.items() if now - s.last_seen > max_idle and (s.proc is None or s.proc.poll() is not None)]
        # a live ffmpeg whose client vanished blocks forever on its full pipe and is never "finished": after 30 min without
        # any data flow it is a leak (4 such transcodes of one episode were found after a share stall) - stop it
        for k, s in SESSIONS.items():
            if k not in stale and s.proc is not None and s.proc.poll() is None and now - s.last_seen > 1800:
                log.info("Stream-Sitzung %s (%s, %s) seit %d min ohne Datenfluss - ffmpeg wird beendet", k[:8], s.username, s.title, (now - s.last_seen) // 60)
                stale.append(k)
        for k in stale:
            _kill(SESSIONS.pop(k))


def touch(session_id: str | None, position: float | None = None) -> None:
    if not session_id:
        return
    with _lock:
        s = SESSIONS.get(session_id)
        if s:
            s.last_seen = time.time()
            if position is not None:
                s.position = position


def _register(user: dict, item: dict, method: str, quality: str, hw: str, session_id: str | None) -> Session:
    with _lock:
        if session_id and session_id in SESSIONS:
            old = SESSIONS[session_id]
            _kill(old)
            old.method, old.quality, old.hw, old.last_seen = method, quality, hw, time.time()
            old.login_session = user.get("_session") or old.login_session
            if old.item_id == item["id"] and old.user_id == user["id"]:
                return old  # seek / quality change within the same play: not a new play
            # The TV app keeps ONE session id from app start for every play (all profiles, all episodes): another title
            # or profile in a known session is a new play - count it and show the current viewer/title live
            old.user_id, old.username, old.item_id, old.title = user["id"], user["username"], item["id"], item["title"]
            old.started, old.position, old.bytes_sent = time.time(), 0.0, 0
            s = old
        else:
            s = None
    if s is not None:
        db.ex("INSERT INTO plays(user_id, item_id, method, started_at) VALUES(?,?,?,?)", (user["id"], item["id"], method, db.now()))
        from . import webhooks
        webhooks.dispatch("media.play", {"user": user["username"], "method": method, "quality": quality, **webhooks.item_payload(item["id"])})
        return s
    with _lock:
        # one active session per user+item, drop older ones
        for k, s in list(SESSIONS.items()):
            if s.user_id == user["id"] and s.item_id == item["id"]:
                _kill(SESSIONS.pop(k))
        s = Session(id=session_id or uuid.uuid4().hex, user_id=user["id"], username=user["username"], login_session=user.get("_session"),
                    item_id=item["id"], title=item["title"], method=method, quality=quality, hw=hw)
        SESSIONS[s.id] = s
    db.ex("INSERT INTO plays(user_id, item_id, method, started_at) VALUES(?,?,?,?)", (user["id"], item["id"], method, db.now()))
    from . import webhooks
    webhooks.dispatch("media.play", {"user": user["username"], "method": method, "quality": quality, **webhooks.item_payload(item["id"])})
    return s


# ---------------------------------------------------------------- direct play

MIME = {"mp4": "video/mp4", "m4v": "video/mp4", "mov": "video/quicktime", "webm": "video/webm", "mkv": "video/x-matroska"}


def _file_iter(path: str, start: int, end: int) -> Iterator[bytes]:
    with open(path, "rb") as f:
        f.seek(start)
        remaining = end - start + 1
        while remaining > 0:
            data = f.read(min(CHUNK, remaining))
            if not data:
                break
            remaining -= len(data)
            yield data


def _readahead(it, limit_bytes: int = 32 * 1024 * 1024):
    """Reads ahead from a slow source (a NAS share under load) in a thread, up to limit_bytes, so a player that fetches in
    bursts finds the next megabytes ready instead of waiting on the share - the main cause of mid-play buffering."""
    q: queue.Queue = queue.Queue()
    buffered = [0]
    stop = [False]
    end = object()
    cond = threading.Condition()

    def pump():
        try:
            for chunk in it:
                with cond:
                    while buffered[0] >= limit_bytes and not stop[0]:
                        cond.wait(0.5)
                    if stop[0]:
                        return
                    buffered[0] += len(chunk)
                q.put(chunk)
        except Exception as e:  # noqa: BLE001
            q.put(e)
        finally:
            q.put(end)
            close = getattr(it, "close", None)
            if close:
                try:
                    close()
                except Exception:  # noqa: BLE001
                    pass

    threading.Thread(target=pump, daemon=True, name="laterna-readahead").start()
    try:
        while True:
            item = q.get()
            if item is end:
                return
            if isinstance(item, Exception):
                raise item
            with cond:
                buffered[0] -= len(item)
                cond.notify()
            yield item
    finally:
        stop[0] = True
        with cond:
            cond.notify_all()


def direct_play(item: dict, range_header: str | None, user: dict, session_id: str | None) -> StreamingResponse:
    path = item["path"]
    if not path or not os.path.exists(path):
        raise HTTPException(404, "Datei nicht gefunden")
    size = os.path.getsize(path)
    ext = path.rsplit(".", 1)[-1].lower()
    mime = MIME.get(ext, "application/octet-stream")
    s = _register(user, item, "directplay", "original", "none", session_id)
    start, end = 0, size - 1
    status = 200
    if range_header and range_header.startswith("bytes="):
        rng = range_header[6:].split(",")[0].strip()
        a, _, b = rng.partition("-")
        try:
            if a:
                start = int(a)
                end = int(b) if b else size - 1
            else:
                start = max(0, size - int(b))
        except ValueError:
            raise HTTPException(416, "Ungültiger Range")
        if start >= size:
            raise HTTPException(416, "Range außerhalb der Datei")
        end = min(end, size - 1)
        status = 206
    headers = {
        "Accept-Ranges": "bytes", "Content-Length": str(end - start + 1), "X-Laterna-Session": s.id,
        "Cache-Control": "no-store",
    }
    if status == 206:
        headers["Content-Range"] = f"bytes {start}-{end}/{size}"

    def gen():
        for chunk in _readahead(_file_iter(path, start, end)):
            s.bytes_sent += len(chunk)
            s.last_seen = time.time()
            yield chunk

    return StreamingResponse(gen(), status_code=status, media_type=mime, headers=headers)


# ---------------------------------------------------------------- transcode

def _spawn(cmd: list[str]) -> subprocess.Popen:
    log.info("ffmpeg: %s", " ".join(cmd))
    return subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)


def _first_bytes(proc: subprocess.Popen, timeout: float = 20.0) -> bytes | None:
    """Wait for the first output chunk; None if the process died without output."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc.poll() is not None:
            return None
        # readable check via os.read with a small timeout using select
        import select
        r, _, _ = select.select([proc.stdout], [], [], 0.25)
        if r:
            data = os.read(proc.stdout.fileno(), CHUNK)
            return data or None
    return b""  # still alive but slow; keep going


def transcode(item: dict, user: dict, start: float, quality: str, audio_index: int | None,
              subtitle_index: int | None, burn: bool, session_id: str | None, allow_copy: bool = True,
              normalize_downmix: bool = False) -> StreamingResponse:
    path = item["path"]
    if not path or not os.path.exists(path):
        raise HTTPException(404, "Datei nicht gefunden")
    if not ffmpeg.HW.ffmpeg_found:
        raise HTTPException(503, "ffmpeg nicht verfügbar, Transcoding unmöglich")
    with _lock:
        running = sum(1 for s in SESSIONS.values() if s.proc is not None and s.proc.poll() is None
                      and not (session_id and s.id == session_id))
    from . import serverconf
    if running >= serverconf.get("max_transcodes"):
        raise HTTPException(429, "Maximale Anzahl gleichzeitiger Transcodes erreicht")
    media = db.item_media_info(item)
    media.setdefault("video_codec", item.get("video_codec"))
    hw = ffmpeg.HW.selected
    s = _register(user, item, "transcode", quality, hw, session_id)
    s.position = start

    attempts = [hw] + (["software"] if hw != "software" else [])
    proc, first = None, None
    for attempt in attempts:
        cmd = ffmpeg.build_transcode_command(path, media, start, quality, audio_index, subtitle_index, burn, attempt, item.get("bitrate"),
                                             allow_copy=allow_copy, normalize_downmix=normalize_downmix)
        if serverconf.get("disable_video_transcode") and "-c:v" in cmd and cmd[cmd.index("-c:v") + 1] != "copy":
            raise HTTPException(409, "Video-Transcodierung ist auf diesem Server deaktiviert und die Datei kann nicht direkt abgespielt werden")
        proc = _spawn(cmd)
        first = _first_bytes(proc)
        if first is not None:
            s.hw, s.cmd, s.proc = attempt, cmd, proc
            break
        err = proc.stderr.read().decode(errors="replace")[-600:] if proc.stderr else ""
        log.warning("Transcode mit %s fehlgeschlagen, versuche Fallback. ffmpeg: %s", attempt, err.strip())
    if first is None or proc is None:
        raise HTTPException(500, "Untertitel konnten nicht eingebrannt werden (siehe Server-Log)" if burn else "Umwandlung fehlgeschlagen (siehe Server-Log)")

    def gen():
        try:
            if first:
                s.bytes_sent += len(first)
                yield first
            while True:
                data = proc.stdout.read(CHUNK)
                if not data:
                    break
                s.bytes_sent += len(data)
                s.last_seen = time.time()
                yield data
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
            if proc.returncode not in (0, None, -15, 255):  # 255 = ffmpeg's exit after our SIGTERM
                tail = proc.stderr.read().decode(errors="replace")[-400:] if proc.stderr else ""
                if tail.strip():
                    log.warning("ffmpeg beendet (%s): %s", proc.returncode, tail.strip())

    headers = {"X-Laterna-Session": s.id, "X-Laterna-Method": f"transcode/{s.hw}", "Cache-Control": "no-store"}
    return StreamingResponse(gen(), media_type="video/mp4", headers=headers)


def remux(item: dict, user: dict, start: float, audio_index: int | None, subtitle_index: int | None,
          session_id: str | None) -> StreamingResponse:
    """Jump inside a file the player can play directly: same codecs, new container starting near `start` (no re-encoding)."""
    path = item["path"]
    if not path or not os.path.exists(path):
        raise HTTPException(404, "Datei nicht gefunden")
    if not ffmpeg.HW.ffmpeg_found:
        raise HTTPException(503, "ffmpeg nicht verfügbar")
    media = db.item_media_info(item)
    s = _register(user, item, "remux", "original", "copy", session_id)
    s.position = start
    cmd = ffmpeg.remux_command(path, media, start, audio_index, subtitle_index)
    proc = _spawn(cmd)
    first = _first_bytes(proc)
    if first is None:
        err = proc.stderr.read().decode(errors="replace")[-600:] if proc.stderr else ""
        log.warning("Remux fehlgeschlagen. ffmpeg: %s", err.strip())
        raise HTTPException(500, "Sprung ohne Umwandlung fehlgeschlagen (siehe Server-Log)")
    s.cmd, s.proc = cmd, proc

    def gen():
        try:
            if first:
                s.bytes_sent += len(first)
                yield first
            for data in _readahead(iter(lambda: proc.stdout.read(CHUNK), b"")):
                s.bytes_sent += len(data)
                s.last_seen = time.time()
                yield data
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()

    headers = {"X-Laterna-Session": s.id, "X-Laterna-Method": "remux", "Cache-Control": "no-store"}
    return StreamingResponse(gen(), media_type="video/x-matroska", headers=headers)


def remux_file(path: str) -> StreamingResponse:
    """A short extra file (trailer) as a Matroska stream without re-encoding, from the start to the end."""
    if not ffmpeg.HW.ffmpeg_found:
        raise HTTPException(503, "ffmpeg nicht verfügbar")
    proc = _spawn(ffmpeg.remux_file_command(path))
    first = _first_bytes(proc)
    if first is None:
        err = proc.stderr.read().decode(errors="replace")[-600:] if proc.stderr else ""
        log.warning("Trailer-Remux fehlgeschlagen. ffmpeg: %s", err.strip())
        raise HTTPException(500, "Trailer konnte nicht umgepackt werden (siehe Server-Log)")

    def gen():
        try:
            if first:
                yield first
            yield from _readahead(iter(lambda: proc.stdout.read(CHUNK), b""))
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()

    return StreamingResponse(gen(), media_type="video/x-matroska", headers={"Cache-Control": "no-store"})


_sub_lock = threading.Lock()
_sub_jobs: dict[str, threading.Event] = {}


def _sub_cache(item: dict, index: int):
    try:
        mt = int(os.path.getmtime(item["path"]))
    except OSError:
        mt = 0
    return config.METADATA_DIR / str(item["id"]) / f"sub_{index}_{mt}.vtt"


def extract_text_subs(item: dict) -> None:
    """All text subtitle tracks of a file in ONE pass (the whole file has to be read once - subtitle packets are spread over it),
    kept as WebVTT next to the item's metadata. Players (TV app, browser) draw them themselves, so the video never has to be
    converted just for subtitles. Read speed is capped so a running stream from the same NAS keeps its bandwidth."""
    media = db.item_media_info(item)
    tracks = [st for st in media.get("streams", []) if st["type"] == "subtitle" and st.get("codec") in ffmpeg.TEXT_SUB_CODECS]
    todo = [st["index"] for st in tracks if not _sub_cache(item, st["index"]).exists()]
    if not todo or not item.get("path"):
        return
    key = str(item["id"])
    with _sub_lock:
        ev = _sub_jobs.get(key)
        owner = ev is None
        if owner:
            ev = _sub_jobs[key] = threading.Event()
    if not owner:
        ev.wait(1800)
        return
    try:
        d = config.METADATA_DIR / str(item["id"])
        d.mkdir(parents=True, exist_ok=True)
        size = 0
        try:
            size = os.path.getsize(item["path"])
        except OSError:
            pass
        dur = float(item.get("duration") or 0)
        # about 40 MB/s at most: readrate is "x realtime", so derive it from the file's average data rate
        rate = max(4.0, min(60.0, (40 * 1024 * 1024) / (size / dur))) if size and dur else 20.0
        cmd = [config.FFMPEG_PATH, "-hide_banner", "-loglevel", "error", "-nostdin", "-readrate", f"{rate:.1f}", "-i", item["path"]]
        parts = {}
        for idx in todo:
            final = _sub_cache(item, idx)
            tmp = final.with_suffix(".part")
            parts[idx] = (tmp, final)
            cmd += ["-map", f"0:{idx}", "-f", "webvtt", "-flush_packets", "1", str(tmp)]  # flushed per cue: readable while it runs
        t0 = time.time()
        r = subprocess.run(cmd, capture_output=True, timeout=3600)
        ok = 0
        for idx, (tmp, final) in parts.items():
            if tmp.exists():
                for old in d.glob(f"sub_{idx}_*.vtt"):
                    old.unlink(missing_ok=True)
                final.write_bytes(_clean_vtt(tmp.read_bytes()))
                tmp.unlink(missing_ok=True)
                ok += 1
        log.info("Untertitel %s: %d von %d Spuren in %.0f s ausgelesen (Lesetempo %.0fx)%s", item["title"], ok, len(todo), time.time() - t0, rate,
                 "" if r.returncode == 0 else " - ffmpeg: " + r.stderr.decode(errors="replace")[-200:].strip())
    except Exception:  # noqa: BLE001
        log.exception("Untertitel-Extraktion fehlgeschlagen")
    finally:
        with _sub_lock:
            _sub_jobs.pop(key, None)
        ev.set()


def _extract_bg(item: dict, after: dict | None = None) -> None:
    """Extraction in the background (nothing happens when it is already running or done); with `after`, first wait for
    that item's extraction so the NAS is read by one job at a time."""
    def run():
        if after is not None:
            with _sub_lock:
                ev = _sub_jobs.get(str(after["id"]))
            if ev:
                ev.wait(3600)
        extract_text_subs(item)
    with _sub_lock:
        if str(item["id"]) in _sub_jobs:
            return
    threading.Thread(target=run, daemon=True, name="laterna-subs").start()


def subtitles_progress(item: dict, index: int) -> tuple[bytes, bool]:
    """Cues read so far and whether the track is complete. The TV asks again while it is not: subtitles at the start
    of an episode are there after a few seconds instead of after the whole file has been read."""
    media = db.item_media_info(item)
    stream = next((st for st in media.get("streams", []) if st["index"] == index), None)
    if not stream or stream["type"] != "subtitle":
        raise HTTPException(404, "Untertitel nicht gefunden")
    if stream.get("codec") not in ffmpeg.TEXT_SUB_CODECS:
        raise HTTPException(415, "Bitmap-Untertitel können nur eingebrannt werden")
    cache = _sub_cache(item, index)
    if cache.exists():
        return cache.read_bytes(), True
    _extract_bg(item)
    with _sub_lock:
        ev = _sub_jobs.get(str(item["id"]))
    if ev:
        ev.wait(4)  # small files are done right away
    if cache.exists():
        return cache.read_bytes(), True
    tmp = cache.with_suffix(".part")
    data = tmp.read_bytes() if tmp.exists() else b"WEBVTT\n"
    cut = data.rfind(b"\n\n")
    data = data[:cut + 2] if cut > 0 else b"WEBVTT\n\n"  # only whole cues
    return _clean_vtt(data) + b"NOTE laterna-partial\n", False


_VTT_TIME = re.compile(rb"(?:(\d+):)?(\d{2}):(\d{2})\.(\d{3})")


def _shift_vtt(data: bytes, start: float) -> bytes:
    """Cached cues for a stream that begins at `start` (transcode from a position): times moved, earlier cues dropped."""
    def sec(m):
        return int(m.group(1) or 0) * 3600 + int(m.group(2)) * 60 + int(m.group(3)) + int(m.group(4)) / 1000

    def fmt(t):
        t = max(0.0, t)
        return f"{int(t // 3600):02d}:{int(t % 3600 // 60):02d}:{int(t % 60):02d}.{int(round(t * 1000)) % 1000:03d}".encode()

    out = [b"WEBVTT", b""]
    for block in re.split(rb"\r?\n\r?\n", data):
        lines = block.splitlines()
        for i, line in enumerate(lines):
            if b"-->" in line:
                a, b = line.split(b"-->", 1)
                ma, mb = _VTT_TIME.search(a), _VTT_TIME.search(b)
                if ma and mb and sec(mb) > start:
                    out += [fmt(sec(ma) - start) + b" --> " + fmt(sec(mb) - start)] + lines[i + 1:] + [b""]
                break
    return b"\n".join(out)


def subtitles_vtt(item: dict, subtitle_index: int, start: float = 0.0) -> bytes:
    media = db.item_media_info(item)
    stream = next((st for st in media.get("streams", []) if st["index"] == subtitle_index), None)
    if not stream or stream["type"] != "subtitle":
        raise HTTPException(404, "Untertitel nicht gefunden")
    if stream.get("codec") not in ffmpeg.TEXT_SUB_CODECS:
        raise HTTPException(415, "Bitmap-Untertitel können nur eingebrannt werden")
    cache = _sub_cache(item, subtitle_index)
    if not cache.exists():
        extract_text_subs(item)  # waits for a running extraction of the same file instead of starting a second one
    if cache.exists():
        data = cache.read_bytes()
        return _shift_vtt(data, start) if start > 0 else data
    cmd = ffmpeg.extract_subtitle_command(item["path"], subtitle_index, start)
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=600)
    except subprocess.TimeoutExpired:
        raise HTTPException(504, "Untertitel-Extraktion zu langsam")
    if out.returncode != 0:
        raise HTTPException(500, "Untertitel-Extraktion fehlgeschlagen")
    return _clean_vtt(out.stdout)


def _clean_vtt(data: bytes) -> bytes:
    """Some German subtitle files carry literal '<br>' tags for line breaks - players show them as text."""
    return re.sub(rb"<br\s*/?>", b"\n", data, flags=re.IGNORECASE)


def external_subtitle_vtt(path: str) -> bytes:
    cmd = [config.FFMPEG_PATH, "-hide_banner", "-loglevel", "error", "-nostdin", "-i", path, "-f", "webvtt", "pipe:1"]
    out = subprocess.run(cmd, capture_output=True, timeout=60)
    if out.returncode != 0:
        raise HTTPException(500, "Untertitel-Konvertierung fehlgeschlagen")
    return _clean_vtt(out.stdout)


class CountedFile(FileResponse):
    """A file sent without a Session (DLNA): counted while it runs, so background work can tell that somebody is watching."""
    running = 0
    last = 0.0

    async def __call__(self, scope, receive, send) -> None:
        CountedFile.running += 1
        try:
            await super().__call__(scope, receive, send)
        finally:
            CountedFile.running -= 1
            CountedFile.last = time.time()
