#!/bin/sh
# Private per-window state. Never pass member names or secrets through a shell.
set -eu
umask 077
state=$(mktemp -d "${XDG_RUNTIME_DIR:-${TMPDIR:-/tmp}}/zdwm-files.XXXXXXXX")
export ZDWM_QUEUE="$state/selection"
cleanup() {
    for file in "$state/selection" "$state/browser"; do
        if [ -f "$file" ]; then unlink "$file"; fi
    done
    rmdir "$state"
}
trap cleanup EXIT
yazi -- "$@"
