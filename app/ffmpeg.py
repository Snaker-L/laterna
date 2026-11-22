"""ffmpeg/ffprobe wrapper: media probing, hardware acceleration detection and command building."""
import json
import logging
import os
import shutil
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path

from . import config

log = logging.getLogger("laterna.ffmpeg")

BROWSER_CONTAINERS = {"mov,mp4,m4a,3gp,3g2,mj2", "matroska,webm"}
BROWSER_VIDEO = {"h264", "vp8", "vp9", "av1"}
BROWSER_AUDIO = {"aac", "mp3", "opus", "vorbis", "flac"}
TEXT_SUB_CODECS = {"subrip", "srt", "ass", "ssa", "webvtt", "mov_text", "text"}


@dataclass
class HWInfo:
    ffmpeg_version: str = "unbekannt"
    ffmpeg_found: bool = False
    encoders: set[str] = field(default_factory=set)
    hwaccels: set[str] = field(default_factory=set)
    vaapi: bool = False
    vaapi_device: str = ""
    nvenc: bool = False
    qsv: bool = False
    v4l2m2m: bool = False
    selected: str = "software"
    details: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "ffmpeg_version": self.ffmpeg_version,
            "ffmpeg_found": self.ffmpeg_found,
            "vaapi": self.vaapi,
            "vaapi_device": self.vaapi_device,
            "nvenc": self.nvenc,
            "qsv": self.qsv,
            "v4l2m2m": self.v4l2m2m,
            "selected": self.selected,
            "configured": configured_hwaccel(),
            "details": self.details,
            "encoders": sorted(e for e in self.encoders if "h264" in e or "hevc" in e),
        }


HW = HWInfo()
_detect_lock = threading.Lock()


def _run(cmd: list[str], timeout: int = 30) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, errors="replace")
        return p.returncode, p.stdout, p.stderr
    except FileNotFoundError:
        return 127, "", f"{cmd[0]} nicht gefunden"
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"


def _test_encode(args: list[str]) -> tuple[bool, str]:
    """Try to encode three frames of a test pattern with the given encoder args."""
    cmd = [config.FFMPEG_PATH, "-hide_banner", "-loglevel", "error", "-nostdin", *args,
           "-frames:v", "3", "-f", "null", "-"]
    rc, _, err = _run(cmd, timeout=40)
    return rc == 0, err.strip().splitlines()[-1] if err.strip() else ""


def detect_hardware(force: bool = False) -> HWInfo:
    """Detect available hardware encoders. Safe to call repeatedly; result cached in HW."""
    with _detect_lock:
        if HW.ffmpeg_found and not force:
            return HW
        hw = HWInfo()
        rc, out, err = _run([config.FFMPEG_PATH, "-version"])
        if rc != 0:
            hw.details.append(f"ffmpeg nicht verfügbar: {err.strip()[:200]}")
            _apply(hw)
            return hw
        hw.ffmpeg_found = True
        hw.ffmpeg_version = out.splitlines()[0].replace("ffmpeg version ", "").split(" ")[0] if out else "?"

        rc, out, _ = _run([config.FFMPEG_PATH, "-hide_banner", "-encoders"])
        for line in out.splitlines():
            parts = line.split()
            if len(parts) >= 2 and parts[0].startswith("V"):
                hw.encoders.add(parts[1])
        rc, out, _ = _run([config.FFMPEG_PATH, "-hide_banner", "-hwaccels"])
        hw.hwaccels = {l.strip() for l in out.splitlines()[1:] if l.strip()}

        # VAAPI (Intel / AMD)
        if "h264_vaapi" in hw.encoders:
            devices = [config.VAAPI_DEVICE] + sorted(str(p) for p in Path("/dev/dri").glob("renderD*")) if Path("/dev/dri").exists() else []
            for dev in dict.fromkeys(devices):
                if not os.path.exists(dev):
                    continue
                ok, msg = _test_encode([
                    "-init_hw_device", f"vaapi=va:{dev}", "-filter_hw_device", "va",
                    "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25",
                    "-vf", "format=nv12,hwupload", "-c:v", "h264_vaapi",
                ])
                if ok:
                    hw.vaapi, hw.vaapi_device = True, dev
                    hw.details.append(f"VAAPI verfügbar auf {dev}")
                    break
                hw.details.append(f"VAAPI-Test auf {dev} fehlgeschlagen: {msg}")
            if not devices:
                hw.details.append("VAAPI: kein /dev/dri Gerät im Container (devices: /dev/dri einhängen)")
        else:
            hw.details.append("VAAPI: ffmpeg ohne h264_vaapi")

        # NVENC (NVIDIA, braucht nvidia-container-toolkit)
        if "h264_nvenc" in hw.encoders:
            ok, msg = _test_encode(["-f", "lavfi", "-i", "testsrc=size=640x360:rate=25", "-c:v", "h264_nvenc"])
            hw.nvenc = ok
            hw.details.append("NVENC verfügbar" if ok else f"NVENC-Test fehlgeschlagen: {msg}")
        else:
            hw.details.append("NVENC: ffmpeg ohne h264_nvenc")

        # QSV (Intel, alternativ zu VAAPI)
        if "h264_qsv" in hw.encoders and os.path.exists(config.VAAPI_DEVICE):
            ok, msg = _test_encode([
                "-init_hw_device", f"vaapi=va:{config.VAAPI_DEVICE}", "-init_hw_device", "qsv=qs@va",
                "-filter_hw_device", "qs", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25",
                "-vf", "format=nv12,hwupload=extra_hw_frames=16", "-c:v", "h264_qsv",
            ])
            hw.qsv = ok
            hw.details.append("QSV verfügbar" if ok else f"QSV-Test fehlgeschlagen: {msg}")

        # V4L2 M2M (Raspberry Pi u.ä.)
        if "h264_v4l2m2m" in hw.encoders and any(Path("/dev").glob("video*")):
            ok, msg = _test_encode(["-f", "lavfi", "-i", "testsrc=size=640x360:rate=25", "-c:v", "h264_v4l2m2m"])
            hw.v4l2m2m = ok
            hw.details.append("V4L2 M2M verfügbar" if ok else f"V4L2-Test fehlgeschlagen: {msg}")

        _apply(hw)
        log.info("Hardware-Erkennung: %s (%s)", hw.selected, "; ".join(hw.details))
        return hw


def configured_hwaccel() -> str:
    """Encoder choice from the settings page (Transcoder), start value LATERNA_HWACCEL."""
    try:
        from . import serverconf  # noqa: PLC0415
        return serverconf.get("hwaccel")
    except Exception:  # noqa: BLE001  (database not ready yet)
        return config.HWACCEL


def _apply(hw: HWInfo) -> None:
    pref = configured_hwaccel()
    if pref == "auto":
        for name, ok in (("nvenc", hw.nvenc), ("vaapi", hw.vaapi), ("qsv", hw.qsv), ("v4l2m2m", hw.v4l2m2m)):
            if ok:
                hw.selected = name
                break
        else:
            hw.selected = "software"
    elif pref in ("vaapi", "nvenc", "qsv", "v4l2m2m"):
        hw.selected = pref if getattr(hw, pref) else "software"
        if hw.selected == "software":
            hw.details.append(f"{pref} konfiguriert, aber nicht funktionsfähig -> Software")
    else:
        hw.selected = "software"
    for k, v in hw.__dict__.items():
        setattr(HW, k, v)


# ---------------------------------------------------------------- probing

def probe(path: str) -> dict | None:
    from . import serverconf
    nice = ["nice", "-n", "15"] if serverconf.get("scanner_low_priority") else []
    rc, out, err = _run([*nice, config.FFPROBE_PATH, "-v", "error", "-print_format", "json",
                         "-show_format", "-show_streams", "-show_chapters", path], timeout=120)
    if rc != 0:
        log.warning("ffprobe fehlgeschlagen für %s: %s", path, err.strip()[:200])
        return None
    try:
        data = json.loads(out)
    except ValueError:
        return None
    fmt = data.get("format", {})
    streams = []
    for s in data.get("streams", []):
        tags = s.get("tags", {}) or {}
        entry = {
            "index": s.get("index"),
            "type": s.get("codec_type"),
            "codec": s.get("codec_name"),
            "profile": s.get("profile"),
            "language": tags.get("language") or tags.get("LANGUAGE") or "",
            "title": tags.get("title") or tags.get("TITLE") or "",
            "default": bool(s.get("disposition", {}).get("default")),
            "forced": bool(s.get("disposition", {}).get("forced")),
        }
        if s.get("codec_type") == "video":
            # Dolby Vision: ffprobe reports the DOVI configuration record as side data (dv_profile 5/7/8...)
            dv = next((sd for sd in s.get("side_data_list") or [] if "dv_profile" in sd), None)
            if dv:
                entry["dovi"] = dv.get("dv_profile")
            entry.update({
                "width": s.get("width"), "height": s.get("height"),
                "pix_fmt": s.get("pix_fmt"), "bit_depth": s.get("bits_per_raw_sample"),
                "frame_rate": s.get("avg_frame_rate"),
                "hdr": "smpte2084" in (s.get("color_transfer") or "") or "arib-std-b67" in (s.get("color_transfer") or ""),
            })
        elif s.get("codec_type") == "audio":
            entry.update({"channels": s.get("channels"), "channel_layout": s.get("channel_layout"),
                          "sample_rate": s.get("sample_rate")})
        streams.append(entry)
    video = next((s for s in streams if s["type"] == "video" and s.get("codec") not in ("mjpeg", "png")), None)
    audio = next((s for s in streams if s["type"] == "audio" and s["default"]), None) or \
        next((s for s in streams if s["type"] == "audio"), None)
    tags = {str(k).lower(): v for k, v in (fmt.get("tags") or {}).items()}
    if audio is not None:  # ogg/opus keep their tags on the stream
        stream_tags = next((s.get("tags") or {} for s in data.get("streams", []) if s.get("index") == audio["index"]), {})
        for k, v in stream_tags.items():
            tags.setdefault(str(k).lower(), v)
    return {
        "tags": {k: tags[k] for k in ("title", "artist", "album_artist", "albumartist", "album", "track", "disc", "date", "genre") if tags.get(k)},
        "duration": float(fmt.get("duration") or 0) or None,
        "size": int(fmt.get("size") or 0) or None,
        "bitrate": int(fmt.get("bit_rate") or 0) or None,
        "container": fmt.get("format_name"),
        "video_codec": video["codec"] if video else None,
        "audio_codec": audio["codec"] if audio else None,
        "width": video.get("width") if video else None,
        "height": video.get("height") if video else None,
        "streams": streams,
        "chapters": [{"start": float(c.get("start_time", 0)), "title": (c.get("tags") or {}).get("title", "")}
                     for c in data.get("chapters", [])],
    }


def can_direct_play(item: dict, media: dict, audio_index: int | None) -> bool:
    if not item.get("container") or not item.get("video_codec"):
        return False
    container_ok = item["container"] in BROWSER_CONTAINERS
    if item["container"] == "matroska,webm" and item["video_codec"] not in ("vp8", "vp9", "av1"):
        container_ok = False  # mkv with h264 is unreliable in browsers
    video = next((s for s in media.get("streams", []) if s["type"] == "video"), {})
    if video.get("bit_depth") not in (None, "8") or video.get("hdr"):
        return False
    audio = None
    for s in media.get("streams", []):
        if s["type"] == "audio" and (audio_index is None or s["index"] == audio_index):
            audio = s
            break
    audio_ok = audio is None or (audio["codec"] in BROWSER_AUDIO and (audio.get("channels") or 2) <= 2)
    return container_ok and item["video_codec"] in BROWSER_VIDEO and audio_ok


# ---------------------------------------------------------------- command building

def build_transcode_command(
    path: str, media: dict, start: float, quality: str, audio_index: int | None,
    subtitle_index: int | None, burn_subtitles: bool, use_hw: str, source_bitrate: int | None,
    allow_copy: bool = True, normalize_downmix: bool = False, copy_codecs: tuple = ("h264",), tv_audio: bool = False,
    tv_stereo: bool = False,
) -> list[str]:
    """Build an ffmpeg command producing fragmented MP4 on stdout."""
    max_h, vbr, abr = config.QUALITY_PROFILES.get(quality, config.QUALITY_PROFILES["720p"])
    video = next((s for s in media.get("streams", []) if s["type"] == "video"), {})
    src_h = video.get("height") or 0
    vcodec = media.get("video_codec") or video.get("codec")
    needs_scale = bool(max_h and src_h and src_h > max_h)
    is_8bit_sdr = video.get("bit_depth") in (None, "8") and not video.get("hdr")
    # browsers get copied h264 only; a TV that decodes HEVC itself (copy_codecs) may also get HEVC/HDR copied into the TS
    copy_video = allow_copy and (vcodec in copy_codecs and (is_8bit_sdr or vcodec == "hevc") and not needs_scale and not burn_subtitles
                  and (vbr is None or not source_bitrate or source_bitrate <= vbr * 1000 * 1.3))

    cmd = [config.FFMPEG_PATH, "-hide_banner", "-loglevel", "warning", "-nostdin"]
    if config.TRANSCODE_THREADS:
        cmd += ["-threads", str(config.TRANSCODE_THREADS)]

    filters: list[str] = []
    hw = use_hw if not copy_video else "software"
    if hw == "vaapi":
        cmd += ["-init_hw_device", f"vaapi=va:{HW.vaapi_device}", "-filter_hw_device", "va"]
        # 10-bit HEVC (HDR/DV): the Intel HD 530 has no Main10 decoder and a failing hwaccel kills the whole run,
        # so decode those in software and only encode on the GPU (format=nv12,hwupload below)
        ten_bit = "10" in str(video.get("pix_fmt") or "") or str(video.get("bit_depth")) == "10"
        if not burn_subtitles and vcodec in ("h264", "hevc", "vp9", "av1", "mpeg2video", "vc1") and not (ten_bit and not getattr(HW, "hevc10", False)):
            cmd += ["-hwaccel", "vaapi", "-hwaccel_output_format", "vaapi", "-hwaccel_device", HW.vaapi_device]
    elif hw == "nvenc":
        if not burn_subtitles and vcodec in ("h264", "hevc", "vp9", "av1", "mpeg2video"):
            cmd += ["-hwaccel", "cuda", "-hwaccel_output_format", "cuda"]
    elif hw == "qsv":
        cmd += ["-init_hw_device", f"vaapi=va:{HW.vaapi_device}", "-init_hw_device", "qsv=qs@va", "-filter_hw_device", "qs"]

    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    if burn_subtitles and subtitle_index is not None:
        sub_codec = next((st.get("codec") for st in media.get("streams", []) if st["index"] == subtitle_index), None)
        if sub_codec not in TEXT_SUB_CODECS:  # bitmap subtitles (PGS) are sparse: look further to find their size (text subs: default probing = faster start)
            cmd += ["-probesize", "50M", "-analyzeduration", "50M"]
    cmd += ["-i", path]

    # Burn-in subtitles need a second pass over the file with the subtitle filter
    if burn_subtitles and subtitle_index is not None:
        sub_stream = next((s for s in media.get("streams", []) if s["index"] == subtitle_index), None)
        if sub_stream and sub_stream.get("codec") in TEXT_SUB_CODECS:
            # subtitles filter takes stream index relative to subtitle streams
            sub_rel = [s for s in media["streams"] if s["type"] == "subtitle"].index(sub_stream)
            # two escaping levels (ffmpeg "filtergraph escaping"): first the filter's own option parser (\\ \: \'),
            # then the single-quoted graph argument, where a quote has to be broken out as '\'' - without both levels a
            # file name with an apostrophe ("Zack's") ends up as "Zacks ...:si=1" and the filter cannot open it
            esc = path.replace("\\", "\\\\").replace(":", "\\:").replace("'", "\\'")
            esc = esc.replace("'", "'\\''")
            filters.append(f"setpts=PTS+{start:.3f}/TB,subtitles='{esc}':si={sub_rel},setpts=PTS-STARTPTS")
        elif sub_stream:
            # bitmap subs (pgs, dvd_subtitle): overlay (the graph is completed below, after the video filters are known)
            cmd += ["-filter_complex", f"[0:v:0][0:{subtitle_index}]overlay[v]"]

    cmd += ["-map", "0:v:0"]
    if audio_index is not None:
        cmd += ["-map", f"0:{audio_index}"]
    else:
        cmd += ["-map", "0:a:0?"]
    cmd += ["-map_metadata", "-1", "-map_chapters", "-1", "-sn"]

    if copy_video:
        cmd += ["-c:v", "copy"]
        if vcodec == "hevc":
            # drop Dolby Vision RPU/EL NAL units (types 62/63): the TS loses the DV configuration record, and TVs that
            # still see the RPUs apply them wrongly (purple/green tint, e.g. Samsung with DV profile 8.1 = "Lupin").
            # The HDR10 base layer stays untouched; plain HEVC has no units of these types, so nothing changes there.
            cmd += ["-bsf:v", "filter_units=remove_types=62|63"]
    else:
        scale_h = max_h if needs_scale else None
        if hw == "vaapi":
            if "-hwaccel" in cmd:
                if scale_h:
                    filters.append(f"scale_vaapi=w=-2:h={scale_h}:format=nv12")
                else:
                    filters.append("scale_vaapi=format=nv12")
            else:
                filters.append("format=nv12,hwupload" + (f",scale_vaapi=w=-2:h={scale_h}" if scale_h else ""))
            cmd += ["-c:v", "h264_vaapi", "-profile:v", "high", "-bf", "2"]
        elif hw == "nvenc":
            if "-hwaccel" in cmd:
                if scale_h:
                    filters.append(f"scale_cuda=-2:{scale_h}")
            else:
                if scale_h:
                    filters.append(f"scale=-2:{scale_h}")
                filters.append("format=yuv420p")
            cmd += ["-c:v", "h264_nvenc", "-preset", "p4", "-profile:v", "high", "-rc", "vbr"]
        elif hw == "qsv":
            filters.append("format=nv12,hwupload=extra_hw_frames=64" + (f",scale_qsv=w=-2:h={scale_h}" if scale_h else ""))
            cmd += ["-c:v", "h264_qsv", "-preset", "fast", "-profile:v", "high"]
        elif hw == "v4l2m2m":
            if scale_h:
                filters.append(f"scale=-2:{scale_h}")
            filters.append("format=yuv420p")
            cmd += ["-c:v", "h264_v4l2m2m"]
        else:
            if scale_h:
                filters.append(f"scale=-2:{scale_h}")
            filters.append("format=yuv420p")
            from . import serverconf
            cmd += ["-c:v", "libx264", "-preset", serverconf.X264_PRESET.get(serverconf.get("transcoder_quality"), "veryfast"),
                    "-profile:v", "high", "-level", "4.1", "-crf", "21"]
        if vbr:
            cmd += ["-maxrate", f"{vbr}k", "-bufsize", f"{vbr * 2}k"]
            if hw in ("vaapi", "nvenc", "qsv", "v4l2m2m"):
                cmd += ["-b:v", f"{int(vbr * 0.8)}k"]
        cmd += ["-g", "48", "-keyint_min", "48"]
        if filters and "-filter_complex" not in cmd:
            cmd += ["-vf", ",".join(filters)]
        elif "-filter_complex" in cmd:
            # bitmap subtitles are overlaid first, then scaling/format; the output label [v] must come last
            idx = cmd.index("-filter_complex")
            cmd[idx + 1] = "[0:v:0][0:%d]overlay%s[v]" % (subtitle_index, ("," + ",".join(filters)) if filters else "")
            vi = cmd.index("0:v:0")  # rewrite mapping to use the labelled output
            cmd[vi] = "[v]"

    audio = next((s for s in media.get("streams", []) if s["type"] == "audio" and (audio_index is None or s["index"] == audio_index)), None)
    if tv_audio and tv_stereo and audio and audio.get("codec") != "aac":
        # the TV player found no sound track in the copied Dolby/other audio (TV app asks with stereo=1) -> AAC stereo
        # below; AAC, which every Samsung finds, is still copied
        tv_audio, normalize_downmix = False, True
    if tv_audio and audio and audio.get("codec") in ("aac", "ac3", "eac3"):
        cmd += ["-c:a", "copy"]  # Samsung plays AAC/AC3/E-AC3 (also 5.1) inside HLS/TS as they are
    elif tv_audio and audio and (audio.get("channels") or 2) > 2:
        cmd += ["-c:a", "eac3", "-ac", "6", "-b:a", "640k"]  # DTS/TrueHD/PCM surround -> Dolby Digital Plus 5.1 instead of a stereo downmix
    elif audio and audio.get("codec") in ("aac",) and (audio.get("channels") or 2) <= 2:
        cmd += ["-c:a", "copy"]
    else:
        if normalize_downmix and (audio or {}).get("channels", 2) > 2:
            cmd += ["-af", "dynaudnorm=f=250:g=15"]  # limit volume when folding surround into stereo (no clipping)
        cmd += ["-c:a", "aac", "-ac", "2", "-b:a", f"{abr or 160}k"]

    cmd += ["-f", "mp4", "-movflags", "frag_keyframe+empty_moov+default_base_moof", "-frag_duration", "2000000", "pipe:1"]
    return cmd


def remux_command(path: str, media: dict, start: float, audio_index: int | None, subtitle_index: int | None) -> list[str]:
    """Server-side jump without re-encoding: the chosen streams copied into a fresh Matroska that begins at the keyframe
    before `start`. For players that play the file directly but cannot seek in it over HTTP (Samsung AVPlay)."""
    video = next((s for s in media.get("streams", []) if s["type"] == "video" and s.get("codec") not in ("mjpeg", "png", "bmp")), None)
    cmd = [config.FFMPEG_PATH, "-hide_banner", "-loglevel", "warning", "-nostdin"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", path, "-map", f"0:{video['index']}" if video else "0:v:0"]
    cmd += ["-map", f"0:{audio_index}"] if audio_index is not None else ["-map", "0:a:0?"]
    if subtitle_index is not None:
        cmd += ["-map", f"0:{subtitle_index}"]
    cmd += ["-c", "copy", "-avoid_negative_ts", "make_zero", "-f", "matroska", "-cluster_time_limit", "1000", "-cluster_size_limit", "2097152", "pipe:1"]
    return cmd


def remux_file_command(path: str) -> list[str]:
    """A whole file (first video + first audio) copied into a Matroska stream, no re-encoding: trailers on the Samsung TVs,
    whose player gives up on MP4 files that keep their index at the end of the file."""
    return [config.FFMPEG_PATH, "-hide_banner", "-loglevel", "warning", "-nostdin", "-i", path, "-map", "0:v:0", "-map", "0:a:0?",
            "-c", "copy", "-f", "matroska", "-cluster_time_limit", "1000", "-cluster_size_limit", "2097152", "pipe:1"]


def extract_subtitle_command(path: str, subtitle_index: int, start: float = 0.0) -> list[str]:
    cmd = [config.FFMPEG_PATH, "-hide_banner", "-loglevel", "error", "-nostdin"]
    if start > 0:
        cmd += ["-ss", f"{start:.3f}"]
    cmd += ["-i", path, "-map", f"0:{subtitle_index}", "-f", "webvtt", "pipe:1"]
    return cmd


def thumbnail_command(path: str, at: float, out: str, width: int = 640) -> list[str]:
    seek = ["-ss", f"{at:.1f}"] if at > 0 else []  # images and cover art: no seeking
    return [config.FFMPEG_PATH, "-hide_banner", "-loglevel", "error", "-nostdin", *seek, "-i", path,
            "-map", "0:v:0", "-frames:v", "1", "-vf", f"scale='min({width},iw)':-2", "-q:v", "4", "-update", "1", "-y", out]


def audio_transcode_command(path: str, start: float = 0.0) -> list[str]:
    """Audio formats a browser can't play (wma, ape, alac, ...) -> MP3 on stdout."""
    seek = ["-ss", f"{start:.2f}"] if start > 0 else []
    return [config.FFMPEG_PATH, "-hide_banner", "-loglevel", "error", "-nostdin", *seek, "-i", path,
            "-map", "0:a:0", "-vn", "-c:a", "libmp3lame", "-b:a", "256k", "-f", "mp3", "pipe:1"]
