#!/bin/sh
set -eu

DATA_DIR="${DATA_DIR:-/app/data}"

if [ "$(id -u)" = "0" ]; then
    mkdir -p "${DATA_DIR}/uploads"
    chown -R appuser:appuser "${DATA_DIR}"
    export HOME=/home/appuser
    if command -v setpriv >/dev/null 2>&1; then
        exec setpriv --reuid=10001 --regid=10001 --init-groups "$@"
    fi
    exec python3 -c 'import os, pwd, sys; pw = pwd.getpwuid(10001); os.initgroups(pw.pw_name, pw.pw_gid); os.setgid(pw.pw_gid); os.setuid(pw.pw_uid); os.environ["HOME"] = pw.pw_dir; os.execvp(sys.argv[1], sys.argv[1:])' "$@"
fi

mkdir -p "${DATA_DIR}/uploads" 2>/dev/null || true
exec "$@"
