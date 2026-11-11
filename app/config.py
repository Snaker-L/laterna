"""Runtime configuration, all overridable via environment variables (LATERNA_*)."""
import os
from pathlib import Path


def _env(name: str, default: str = "") -> str:
    return os.environ.get(f"LATERNA_{name}", default)


def _env_int(name: str, default: int) -> int:
    try:
        return int(_env(name, str(default)))
    except ValueError:
        return default


CONFIG_DIR = Path(_env("CONFIG_DIR", "/config"))
TRANSCODE_DIR = Path(_env("TRANSCODE_DIR", "/transcode"))
DB_PATH = CONFIG_DIR / "laterna.db"
METADATA_DIR = CONFIG_DIR / "metadata"
# Network shares (SMB/NFS added in the UI) are mounted below this directory
MOUNT_ROOT = Path(_env("MOUNT_ROOT", "/mnt/shares"))
SCAN_SUBNETS = _env("SCAN_SUBNETS", "")  # extra networks for the share browser, e.g. "192.168.1.0/24,10.0.0.0/24"
LOG_LEVEL = _env("LOG_LEVEL", "info")

HOST = _env("HOST", "0.0.0.0")
PORT = _env_int("PORT", 8096)

# Initial libraries: "Name:type:/path;Name2:type:/path2"   type = movie | tv
LIBRARIES = _env("LIBRARIES", "")

# Metadata
TMDB_API_KEY = _env("TMDB_API_KEY", "")
METADATA_LANGUAGE = _env("METADATA_LANGUAGE", "de-DE")

# Transcoding
FFMPEG_PATH = _env("FFMPEG_PATH", "ffmpeg")
FFPROBE_PATH = _env("FFPROBE_PATH", "ffprobe")
# auto | vaapi | nvenc | qsv | v4l2m2m | software
HWACCEL = _env("HWACCEL", "auto").lower()
VAAPI_DEVICE = _env("VAAPI_DEVICE", "/dev/dri/renderD128")
TRANSCODE_THREADS = _env_int("TRANSCODE_THREADS", 0)  # 0 = ffmpeg default
MAX_TRANSCODE_SESSIONS = _env_int("MAX_TRANSCODE_SESSIONS", 4)

# Scanning
SCAN_INTERVAL_HOURS = _env_int("SCAN_INTERVAL_HOURS", 6)
SCAN_ON_STARTUP = _env("SCAN_ON_STARTUP", "true").lower() in ("1", "true", "yes")

# Remote access: "1" = allow clients outside private networks (default), "0" = home network only.
# Initial value only; afterwards set in the setup wizard / settings.
REMOTE_ACCESS_DEFAULT = _env("REMOTE_ACCESS", "true").lower() in ("1", "true", "yes")

# Security
SESSION_DAYS = _env_int("SESSION_DAYS", 30)
SECURE_COOKIES = _env("SECURE_COOKIES", "false").lower() in ("1", "true", "yes")

VIDEO_EXTENSIONS = {
    ".mkv", ".mp4", ".m4v", ".avi", ".mov", ".wmv", ".ts", ".m2ts", ".webm",
    ".mpg", ".mpeg", ".flv", ".ogm", ".ogv", ".3gp", ".vob", ".divx", ".iso",
}
AUDIO_EXTENSIONS = {
    ".mp3", ".flac", ".m4a", ".m4b", ".aac", ".ogg", ".oga", ".opus", ".wav", ".wma", ".aiff", ".aif", ".ape", ".wv",
    ".alac", ".mka", ".dsf",
}
PHOTO_EXTENSIONS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff", ".avif"}
# what a browser plays natively without transcoding (by container/codec as reported by ffprobe)
BROWSER_AUDIO_CODECS = {"mp3", "aac", "flac", "opus", "vorbis", "pcm_s16le", "pcm_s24le", "alac"}
SUBTITLE_EXTENSIONS = {".srt", ".vtt", ".ass", ".ssa", ".sub"}

QUALITY_PROFILES = {
    # name: (max_height, video_bitrate_kbps, audio_bitrate_kbps)
    "original": (None, None, None),
    "1080p": (1080, 8000, 192),
    "720p": (720, 4000, 160),
    "480p": (480, 1500, 128),
    "360p": (360, 800, 96),
}


def ensure_dirs() -> None:
    for d in (CONFIG_DIR, TRANSCODE_DIR, METADATA_DIR):
        d.mkdir(parents=True, exist_ok=True)
