"""Keyframe positions of a video file, read from the Matroska index (Cues) - a few hundred KB instead of the whole file.

Copied (not re-encoded) HLS can only be cut at keyframes, and their spacing varies a lot (1 to 10 s in the same file).
With the keyframe times the server lists every segment with its real length - the same cuts ffmpeg's HLS muxer will make
(first keyframe at or after n x segment length, counted from the first packet). Players then show the right time and
reach the real end instead of waiting for segments that never come."""
import logging
import os
import threading

log = logging.getLogger("laterna.keyframes")
_cache: dict[tuple[str, int], list[float] | None] = {}
_lock = threading.Lock()


def _vint(b: bytes, i: int, keep_marker: bool = False) -> tuple[int, int, bool]:
    first = b[i]
    n, mask = 1, 0x80
    while n <= 8 and not first & mask:
        n += 1
        mask >>= 1
    if n > 8:
        raise ValueError("EBML: ungültige Länge")
    val = first if keep_marker else first & (mask - 1)
    for k in range(1, n):
        val = (val << 8) | b[i + k]
    return val, n, (not keep_marker) and val == (1 << (7 * n)) - 1


def _children(b: bytes, start: int, end: int):
    i = start
    while i < end:
        eid, n1, _ = _vint(b, i, True)
        size, n2, unknown = _vint(b, i + n1)
        ds = i + n1 + n2
        yield eid, ds, None if unknown else size
        if unknown:
            return
        i = ds + size


def _uint(b: bytes, s: int, n: int) -> int:
    v = 0
    for k in range(n):
        v = (v << 8) | b[s + k]
    return v


def _read_mkv(path: str) -> list[float] | None:
    with open(path, "rb") as f:
        head = f.read(256 * 1024)
        eid, n1, _ = _vint(head, 0, True)
        if eid != 0x1A45DFA3:  # EBML header
            return None
        size, n2, _ = _vint(head, n1)
        i = n1 + n2 + size
        eid, n1, _ = _vint(head, i, True)
        if eid != 0x18538067:  # Segment
            return None
        _, n2, _ = _vint(head, i + n1)
        seg = i + n1 + n2
        info = {"scale": 1000000, "video": None}
        seek: dict[int, int] = {}

        def parse(buf: bytes, base: int) -> None:
            for eid, ds, sz in _children(buf, base, len(buf)):
                if sz is None or ds + sz > len(buf) or eid == 0x1F43B675:  # cut off / first Cluster
                    break
                if eid == 0x114D9B74:  # SeekHead
                    for e2, d2, s2 in _children(buf, ds, ds + sz):
                        if e2 == 0x4DBB:
                            sid = pos = None
                            for e3, d3, s3 in _children(buf, d2, d2 + s2):
                                if e3 == 0x53AB:
                                    sid = _uint(buf, d3, s3)
                                elif e3 == 0x53AC:
                                    pos = _uint(buf, d3, s3)
                            if sid is not None and pos is not None:
                                seek.setdefault(sid, pos)
                elif eid == 0x1549A966:  # Info
                    for e2, d2, s2 in _children(buf, ds, ds + sz):
                        if e2 == 0x2AD7B1:
                            info["scale"] = _uint(buf, d2, s2)
                elif eid == 0x1654AE6B:  # Tracks
                    for e2, d2, s2 in _children(buf, ds, ds + sz):
                        if e2 == 0xAE:
                            num = typ = None
                            for e3, d3, s3 in _children(buf, d2, d2 + s2):
                                if e3 == 0xD7:
                                    num = _uint(buf, d3, s3)
                                elif e3 == 0x83:
                                    typ = _uint(buf, d3, s3)
                            if typ == 1 and info["video"] is None:
                                info["video"] = num

        parse(head, seg)
        if info["video"] is None and 0x1654AE6B in seek:  # Tracks behind the first block
            f.seek(seg + seek[0x1654AE6B])
            parse(f.read(1024 * 1024), 0)
        if 0x1C53BB6B not in seek or info["video"] is None:
            return None
        f.seek(seg + seek[0x1C53BB6B])
        h = f.read(16)
        eid, n1, _ = _vint(h, 0, True)
        if eid != 0x1C53BB6B:  # Cues
            return None
        size, n2, _ = _vint(h, n1)
        f.seek(seg + seek[0x1C53BB6B] + n1 + n2)
        cues = f.read(size)
    out = set()
    for eid, ds, sz in _children(cues, 0, len(cues)):
        if eid != 0xBB or sz is None:  # CuePoint
            continue
        t, tracks = None, []
        for e2, d2, s2 in _children(cues, ds, ds + sz):
            if e2 == 0xB3:
                t = _uint(cues, d2, s2)
            elif e2 == 0xB7:
                for e3, d3, s3 in _children(cues, d2, d2 + s2):
                    if e3 == 0xF7:
                        tracks.append(_uint(cues, d3, s3))
        if t is not None and info["video"] in tracks:
            out.add(t * info["scale"] / 1e9)
    return sorted(out) if len(out) >= 2 else None


def get(path: str) -> list[float] | None:
    """Keyframe times in seconds, or None (no Matroska file, no index). Cached per file version."""
    try:
        key = (path, int(os.path.getmtime(path)))
    except OSError:
        return None
    with _lock:
        if key in _cache:
            return _cache[key]
    kf = None
    if path.lower().endswith((".mkv", ".mk3d", ".webm")):
        try:
            kf = _read_mkv(path)
        except Exception as e:  # noqa: BLE001
            log.info("Keyframe-Index von %s nicht lesbar: %s", path, e)
    with _lock:
        if len(_cache) > 300:
            _cache.clear()
        _cache[key] = kf
    return kf


def plan(kfs: list[float], start_at: float, end: float, seg: float) -> tuple[float, list[float]] | None:
    """(keyframe the run starts at, segment lengths) for copied video from `start_at` - the cuts ffmpeg's HLS muxer makes:
    a new segment at the first keyframe at or after n x seg (n = 1, 2, ...), counted from the start keyframe."""
    before = [k for k in kfs if k <= start_at + 0.05]
    start_kf = before[-1] if before else kfs[0]
    if end <= start_kf + 1:
        return None
    bounds, number = [start_kf], 1
    for k in kfs:
        if k <= start_kf or k >= end - 0.05:
            continue
        if k - start_kf >= seg * number - 1e-6:
            bounds.append(k)
            number += 1
    bounds.append(end)
    return start_kf, [round(b - a, 3) for a, b in zip(bounds, bounds[1:])]
