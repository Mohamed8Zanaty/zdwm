#!/bin/sh
# zdwm v3.0.0 installer
set -eu
cd -- "$(dirname -- "$0")"
if ! command -v python3 >/dev/null; then
    echo "Python 3.11 or newer is needed to run the installer." >&2
    for opt in "$@"; do
        case "$opt" in --dry-run|--help|--build-only) exit 1 ;; esac
    done
    if [ -t 0 ] && [ "$(id -u)" != 0 ] && command -v xbps-install >/dev/null; then
        printf 'Review Python installation with XBPS? [y/N] '
        read -r answer
        case "$answer" in y|Y) sudo xbps-install python3 ;; *) exit 1 ;; esac
    else
        exit 1
    fi
fi
# rustup may be installed before the login shell adds its bin directory.
if [ -z "${CARGO:-}" ] && ! command -v cargo >/dev/null; then
    if [ -x "${CARGO_HOME:-$HOME/.cargo}/bin/cargo" ]; then
        export CARGO="${CARGO_HOME:-$HOME/.cargo}/bin/cargo"
    fi
fi
# Also find the existing per-user yt-dlp and QuickJS launchers outside a login shell.
export PATH="$HOME/.local/bin:$PATH"
exec python3 -B -m zdwm.install "$@"
