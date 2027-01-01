# Laterna media server - runs on amd64 and arm64 (Raspberry Pi 4/5, Apple Silicon hosts, x86 NAS)
FROM python:3.12-slim-bookworm

ARG DEBIAN_FRONTEND=noninteractive
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1 \
    LATERNA_CONFIG_DIR=/config LATERNA_TRANSCODE_DIR=/transcode LATERNA_PORT=8096 \
    LIBVA_DRIVERS_PATH=/usr/lib/x86_64-linux-gnu/dri:/usr/lib/aarch64-linux-gnu/dri \
    NVIDIA_DRIVER_CAPABILITIES=compute,video,utility

# ffmpeg + VA-API drivers (Intel iHD/i965, AMD mesa). Intel drivers only exist on amd64. rclone: Sicherungen nach OneDrive, Google Drive, Dropbox …
# mkvtoolnix: falsche Sprachangabe in der Datei korrigieren (app/langfix.py)
RUN set -eux; \
    sed -i 's/ main$/ main contrib non-free non-free-firmware/' /etc/apt/sources.list.d/debian.sources; \
    apt-get update; \
    apt-get install -y --no-install-recommends ffmpeg libva2 libva-drm2 mesa-va-drivers tzdata ca-certificates curl \
        cifs-utils nfs-common smbclient sudo openssl rclone mkvtoolnix; \
    if [ "$(dpkg --print-architecture)" = "amd64" ]; then \
        apt-get install -y --no-install-recommends intel-media-va-driver-non-free i965-va-driver-shaders; \
    fi; \
    apt-get clean; rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
# Whisper "base" model for the language of untagged audio tracks (app/langdetect.py), baked in: no download at runtime
RUN python -c "from faster_whisper import download_model; download_model('base', output_dir='/opt/whisper/base'); download_model('small', output_dir='/opt/whisper/small')"
COPY app ./app
# Android-APK aus dem Release-Workflow (lokal leer); app/clients.py stellt sie bereit
COPY clients ./clients
COPY docker/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh && mkdir -p /config /transcode /mnt/shares

EXPOSE 8096
VOLUME ["/config", "/transcode"]
HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD curl -fsS http://127.0.0.1:${LATERNA_PORT}/api/health || exit 1

ENTRYPOINT ["/entrypoint.sh"]
