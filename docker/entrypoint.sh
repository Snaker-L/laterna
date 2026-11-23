#!/bin/sh
# Runs Laterna as PUID:PGID (linuxserver.io convention) and grants access to GPU devices.
set -e
PUID="${PUID:-1000}"
PGID="${PGID:-1000}"
UMASK="${UMASK:-022}"

if [ "$(id -u)" = "0" ]; then
    if ! getent group "$PGID" >/dev/null; then groupadd -g "$PGID" laterna; fi
    if ! getent passwd "$PUID" >/dev/null; then useradd -u "$PUID" -g "$PGID" -d /config -M -s /usr/sbin/nologin laterna; fi
    USER_NAME="$(getent passwd "$PUID" | cut -d: -f1)"
    # GPU devices: add the user to the owning groups of /dev/dri/* and /dev/video* (render, video, or arbitrary gid)
    EXTRA_GROUPS=""
    for dev in /dev/dri/* /dev/video* /dev/nvidia*; do
        [ -e "$dev" ] || continue
        gid="$(stat -c %g "$dev")"
        getent group "$gid" >/dev/null || groupadd -g "$gid" "devgrp$gid"
        EXTRA_GROUPS="$EXTRA_GROUPS,$(getent group "$gid" | cut -d: -f1)"
    done
    EXTRA_GROUPS="$(echo "$EXTRA_GROUPS" | sed 's/^,//' | tr ',' '\n' | sort -u | tr '\n' ',' | sed 's/,$//')"
    [ -n "$EXTRA_GROUPS" ] && usermod -a -G "$EXTRA_GROUPS" "$USER_NAME" 2>/dev/null || true
    # only what does not belong to PUID:PGID yet: a full chown -R rewrote every poster on each start (minutes on a
    # big /config, 2026-11-23); find only reads the ownership
    find /config /transcode \( ! -user "$PUID" -o ! -group "$PGID" \) -exec chown -h "$PUID:$PGID" {} + 2>/dev/null || true
    # Network shares (SMB/NFS from the UI): mount root for the app user, mount/umount via sudo.
    # Needs cap_add SYS_ADMIN + apparmor=unconfined on the container, otherwise the UI reports it.
    MOUNT_ROOT="${LATERNA_MOUNT_ROOT:-/mnt/shares}"
    mkdir -p "$MOUNT_ROOT" && chown "$PUID:$PGID" "$MOUNT_ROOT"
    if command -v sudo >/dev/null 2>&1 && [ -d /etc/sudoers.d ]; then
        printf 'Defaults:%s !requiretty\n%s ALL=(root) NOPASSWD: /usr/bin/mount, /usr/bin/umount, /bin/mount, /bin/umount\n' \
            "$USER_NAME" "$USER_NAME" > /etc/sudoers.d/laterna-mount
        chmod 440 /etc/sudoers.d/laterna-mount
    fi
    umask "$UMASK"
    echo "Laterna startet als $USER_NAME ($PUID:$PGID), Gruppen: $(id -Gn "$USER_NAME")"
    exec setpriv --reuid="$PUID" --regid="$PGID" --init-groups \
        python -m uvicorn app.main:app --host "${LATERNA_HOST:-0.0.0.0}" --port "${LATERNA_PORT:-8096}" --no-proxy-headers "$@"
else
    umask "$UMASK"
    exec python -m uvicorn app.main:app --host "${LATERNA_HOST:-0.0.0.0}" --port "${LATERNA_PORT:-8096}" --no-proxy-headers "$@"
fi
