"""HLS for TVs whose player cannot jump inside a progressive file (Samsung AVPlay with MKV answers every seek with
PLAYER_ERROR_INVALID_STATE). ffmpeg writes MPEG-TS segments into the transcode directory, the playlist lists every
segment up front (VOD) so the player starts at the beginning, and a jump simply starts a new run at the new position -
the way Plex and the streaming apps do it. Video is copied when possible, so this costs almost no CPU."""
import logging
import math
import re
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

from fastapi import HTTPException

from . import config, db, ffmpeg, keyframes, streaming

log = logging.getLogger("laterna.hls")
SEG = 4                      # seconds per segment of copied video (splits at the next keyframe, so often a bit longer)
SEG_ENC = 2                  # seconds per segment when encoding: keyframes are forced every 2 s, so every segment is exactly 2 s
# Earlier encoded runs used -hls_time 4 -hls_init_time 2: with an endless list (-hls_list_size 0) ffmpeg keeps the "initial"
# length for ALL segments, so it wrote 2-s segments while the playlist promised 4-s ones - the TV reached the end of the list
# after half the remaining time, took it for the end of the episode and restarted (buffering every few minutes).
AHEAD_STOP_S, AHEAD_GO_S = 180, 120  # seconds ahead of playback: pause ffmpeg / let it run again (short forward jumps need no restart)
KEEP_BEHIND_S = 240          # seconds kept behind the playback position (backward jumps inside the playlist are instant)
IDLE = 30 * 60
_runs: dict[str, "Run"] = {}
_lock = threading.Lock()


class Run:
    def __init__(self, session: str, item_id: int, gen: int, directory: Path, proc: subprocess.Popen, start: float, count: int):
        self.session, self.item_id, self.gen, self.dir, self.proc, self.start, self.count = session, item_id, gen, directory, proc, start, count
        self.last = time.time()
        self.halted = False
        self.last_n = 0  # last segment the player asked for
        self.key = None  # what this run was started with: identical requests reuse it
        self.durations: list[float] | None = None  # real segment lengths (copied video, cut at keyframes)
        self.seg = SEG  # nominal segment length of this run


def reset() -> None:
    """At server start: nothing of an earlier run is of use any more."""
    shutil.rmtree(config.TRANSCODE_DIR / "hls", ignore_errors=True)


def purge() -> None:
    _purge()


def _safe(session: str) -> str:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session or ""):
        raise HTTPException(400, "Ungültige Sitzung")
    return session


def _kill(run: Run) -> None:
    p = run.proc
    if p and p.poll() is None:
        try:
            p.send_signal(signal.SIGCONT)
        except OSError:
            pass
        p.terminate()
        try:
            p.wait(timeout=2)
        except subprocess.TimeoutExpired:
            p.kill()
    shutil.rmtree(run.dir, ignore_errors=True)


def stop(session: str) -> None:
    with _lock:
        run = _runs.pop(session, None)
    if run:
        _kill(run)


def _purge() -> None:
    now = time.time()
    with _lock:
        dead = [k for k, r in _runs.items() if now - r.last > IDLE]
        runs = [_runs.pop(k) for k in dead]
    for r in runs:
        _kill(r)


_start_locks: dict[str, threading.Lock] = {}


def start(item: dict, user: dict, start_at: float, quality: str, audio_index: int | None, subtitle_index: int | None,
          burn: bool, session: str, allow_copy: bool = True, tv: bool = False, tv_stereo: bool = False) -> Run:
    """The TV asks for the playlist two or three times in a row: one start at a time per session, the later requests
    then get the run the first one created (before, parallel starts killed each other's ffmpeg -> HTTP 500)."""
    with _lock:
        sl = _start_locks.setdefault(_safe(session), threading.Lock())
    with sl:
        return _start(item, user, start_at, quality, audio_index, subtitle_index, burn, session, allow_copy, tv, tv_stereo)


def _start(item: dict, user: dict, start_at: float, quality: str, audio_index: int | None, subtitle_index: int | None,
           burn: bool, session: str, allow_copy: bool = True, tv: bool = False, tv_stereo: bool = False) -> Run:
    """(Re)start the run for this session at `start_at`. The TV player fetches the playlist several times in a row
    (probing, then parsing): the same request within a short time gets the run that is already producing."""
    _purge()
    key = (item["id"], round(start_at, 1), quality, audio_index, subtitle_index, bool(burn), bool(allow_copy), bool(tv), bool(tv_stereo))
    with _lock:
        cur = _runs.get(_safe(session))
    if cur and cur.key == key and time.time() - cur.last < 120 and (cur.proc.poll() is None or any(cur.dir.glob("seg?????.ts"))):
        cur.last = time.time()
        return cur
    stop(session)
    if not ffmpeg.HW.ffmpeg_found:
        raise HTTPException(503, "ffmpeg nicht verfügbar")
    media = db.item_media_info(item)
    media.setdefault("video_codec", item.get("video_codec"))
    remaining = (item.get("duration") or 0) - start_at
    # like streaming.transcode: try the GPU first, then software - a run that dies right away (unsupported file,
    # filter error, decoder missing) is retried instead of being reported as missing segments later
    hw = ffmpeg.HW.selected
    attempts = [hw] + (["software"] if hw != "software" else [])
    tail = ""
    for attempt in attempts:
        cmd = ffmpeg.build_transcode_command(item["path"], media, start_at, quality, audio_index, subtitle_index, burn, attempt,
                                             item.get("bitrate"), allow_copy=allow_copy,
                                             copy_codecs=("h264", "hevc") if tv else ("h264",), tv_audio=tv, tv_stereo=tv_stereo)
        cmd = cmd[:cmd.index("-f")]  # drop the fragmented-MP4 output
        copy = cmd[cmd.index("-c:v") + 1] == "copy"
        cut = None  # copied video: start exactly at a keyframe and list the segments with their real lengths
        if copy and item.get("duration"):
            kfs = keyframes.get(item["path"])
            cut = keyframes.plan(kfs, start_at, float(item["duration"]), SEG) if kfs else None
            if cut:
                ss = f"{cut[0] + 0.25:.3f}"  # ffmpeg moves -ss back by 0.13 s for files with B-frames: aim a bit behind the keyframe
                if "-ss" in cmd[:cmd.index("-i")]:
                    cmd[cmd.index("-ss") + 1] = ss
                elif cut[0] > 0:
                    cmd[cmd.index("-i"):cmd.index("-i")] = ["-ss", ss]
        seg = SEG if copy else SEG_ENC
        count = math.ceil(max(remaining, 1.0) / seg) if item.get("duration") else math.ceil(4 * 3600 / seg)
        if not copy:
            cmd += ["-force_key_frames", f"expr:gte(t,n_forced*{SEG_ENC})"]  # a keyframe at every segment border: exact cuts
        gen = int(time.time() * 1000) % 1_000_000_000
        d = config.TRANSCODE_DIR / "hls" / session / str(gen)
        d.mkdir(parents=True, exist_ok=True)
        cmd += ["-f", "hls", "-hls_time", str(seg), "-hls_list_size", "0", "-hls_segment_type", "mpegts"]
        cmd += ["-hls_flags", "temp_file+independent_segments", "-hls_segment_filename", str(d / "seg%05d.ts"), str(d / "index.m3u8")]
        log.info("hls ffmpeg: %s", " ".join(cmd))
        err = open(d / "ffmpeg.log", "wb")
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err)
        s = streaming._register(user, item, "transcode", quality, "copy" if copy else attempt, session)  # shows up in the dashboard
        s.position, s.proc, s.cmd = start_at, proc, cmd
        run = Run(session, item["id"], gen, d, proc, cut[0] if cut else start_at, len(cut[1]) if cut else count)
        run.durations = cut[1] if cut else None
        run.seg = seg
        run.key = key
        with _lock:
            _runs[session] = run
        threading.Thread(target=_watch, args=(run,), daemon=True, name="laterna-hls-watch").start()
        died = False
        for _ in range(80):  # up to 8 s: software decoding of 4K needs a moment for the first segment
            if proc.poll() is not None:
                died = True
                break
            if any(d.glob("seg?????.ts")):
                return run
            time.sleep(0.1)
        if not died:
            return run  # still working on the first segment: the segment endpoint waits for it
        err.close()
        tail = (d / "ffmpeg.log").read_bytes()[-300:].decode(errors="replace").strip() if (d / "ffmpeg.log").exists() else ""
        log.warning("hls ffmpeg (%s) beendet (%s): %s", attempt, proc.returncode, tail)
        stop(session)
    raise HTTPException(500, "Umwandlung fehlgeschlagen: " + (tail.splitlines()[-1] if tail else "ffmpeg beendet"))


def _watch(run: Run) -> None:
    """Keeps ffmpeg a few segments ahead of the player and drops segments behind it, so a film never lands on the disk as a whole."""
    t0 = time.time()
    while run.proc.poll() is None or run.halted:
        with _lock:
            alive = _runs.get(run.session) is run
        if not alive:
            return
        _throttle(run, run.last_n)
        for old in run.dir.glob("seg?????.ts"):
            if int(old.stem[3:]) < run.last_n - KEEP_BEHIND_S // run.seg:
                old.unlink(missing_ok=True)
        time.sleep(0.02 if time.time() - t0 < 3 else 0.5)  # copying is far faster than real time at the start


def playlist(run: Run, base_url: str, token: str | None) -> str:
    q = f"?token={token}" if token else ""
    durs = run.durations or [run.seg] * run.count
    lines = ["#EXTM3U", "#EXT-X-VERSION:3", f"#EXT-X-TARGETDURATION:{max(15, math.ceil(max(durs)))}", "#EXT-X-MEDIA-SEQUENCE:0",
             "#EXT-X-PLAYLIST-TYPE:VOD", "#EXT-X-INDEPENDENT-SEGMENTS",
             f"#EXT-X-LATERNA-START:{run.start:.3f}"]  # where the stream really begins (keyframe): read by the TV app, ignored by players
    for n, dur in enumerate(durs):
        lines += [f"#EXTINF:{dur:.3f},", f"{base_url}/api/items/{run.item_id}/hls/{run.session}/{run.gen}/seg{n:05d}.ts{q}"]
    lines.append("#EXT-X-ENDLIST")
    return "\n".join(lines) + "\n"


def _produced(run: Run) -> int:
    nums = [int(p.stem[3:]) for p in run.dir.glob("seg?????.ts")]
    return max(nums) + 1 if nums else 0


def _throttle(run: Run, n: int) -> None:
    """Keep ffmpeg a few segments ahead of the player instead of writing the whole film to disk."""
    p = run.proc
    if p.poll() is not None:
        return
    ahead = _produced(run) - n
    try:
        if ahead > AHEAD_STOP_S // run.seg and not run.halted:
            p.send_signal(signal.SIGSTOP)
            run.halted = True
        elif ahead < AHEAD_GO_S // run.seg and run.halted:
            p.send_signal(signal.SIGCONT)
            run.halted = False
    except OSError:
        pass


def segment(session: str, gen: str, n: int, timeout: float = 40.0) -> Path:
    """Path of segment n; waits while ffmpeg is still producing it."""
    with _lock:
        run = _runs.get(_safe(session))
    if not run or str(run.gen) != gen or n < 0:
        raise HTTPException(404, "Abschnitt nicht gefunden")
    run.last = time.time()
    run.last_n = max(run.last_n, n)
    _throttle(run, n)
    f = run.dir / f"seg{n:05d}.ts"
    deadline = time.time() + timeout
    while not f.exists():
        if run.proc.poll() is not None:
            raise HTTPException(404, "Ende des Films")  # ffmpeg finished: the playlist listed more segments than exist
        if time.time() > deadline:
            raise HTTPException(504, "Abschnitt noch nicht fertig")
        time.sleep(0.2)
    return f
