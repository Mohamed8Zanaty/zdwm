#!/bin/bash
# A new, authenticated X server and session bus. No applications on the user's display.
set -eu
cd -- "$(dirname -- "$0")/.."
umask 077
export CARGO_HOME="${CARGO_HOME:-$HOME/.cargo}" RUSTUP_HOME="${RUSTUP_HOME:-$HOME/.rustup}"
user_opt="$HOME/.local/opt/xournalpp-solid"
archive="${XDG_CACHE_HOME:-$HOME/.cache}/zdwm/zathura-2026.12.22.tar.xz"
if [ -f "$archive" ]; then export ZDWM_ZATHURA_SOURCE="${ZDWM_ZATHURA_SOURCE:-$archive}"; fi
user_tools="${XDG_DATA_HOME:-$HOME/.local/share}/zdwm"
tmp=$(mktemp -d)
export HOME="$tmp/demo home" XDG_RUNTIME_DIR="$tmp/run" XAUTHORITY="$tmp/auth"
mkdir -p "$HOME" "$XDG_RUNTIME_DIR"
unset DISPLAY DBUS_SESSION_BUS_ADDRESS XDG_CONFIG_HOME XDG_DATA_HOME XDG_STATE_HOME XDG_CACHE_HOME XDG_CONFIG_DIRS XDG_DATA_DIRS WAYLAND_DISPLAY GTK_THEME QT_QPA_PLATFORMTHEME QT_QPA_PLATFORM ZDWM_SOCKET ZDWM_GEN FONTCONFIG_FILE
export XDG_DATA_HOME="$HOME/.local/share"
export XDG_CURRENT_DESKTOP=test XDG_SESSION_TYPE=x11 PATH="$HOME/.local/bin:$PATH"
if [ -x "$user_opt/bin/xournalpp" ]; then
    mkdir -p "$HOME/.local/opt"
    ln -s "$user_opt" "$HOME/.local/opt/xournalpp-solid"
fi
if [ -f "$user_tools/mpv/thumbfast.lua" ]; then
    mkdir -p "$XDG_DATA_HOME/zdwm/mpv"
    cp "$user_tools/mpv/thumbfast.lua" "$XDG_DATA_HOME/zdwm/mpv/"
fi
if [ -d "$user_tools/tools/pdf-20261223" ]; then
    mkdir -p "$XDG_DATA_HOME/zdwm/tools"
    ln -s "$user_tools/tools/pdf-20261223" "$XDG_DATA_HOME/zdwm/tools/"
    ln -s "$user_tools/python" "$XDG_DATA_HOME/zdwm/python"
fi
export PYTHONDONTWRITEBYTECODE=1
./install.sh --full </dev/null
cookie=$(python3 -c 'import secrets; print(secrets.token_hex(16))')
touch "$XAUTHORITY"
xauth add :9999 . "$cookie"
cleanup() {
    if [ -n "${xpid:-}" ]; then kill "$xpid" 2>/dev/null || true; fi
    # Remove only the isolated directory created by this invocation.
    python3 -c 'import shutil,sys; shutil.rmtree(sys.argv[1])' "$tmp"
}
trap cleanup EXIT
for size in 1366x768 1920x1080 2700x900; do
    if [ "$size" = 2700x900 ] && ! command -v xrandr >/dev/null; then
        echo "Skipping two-monitor test because xrandr is unavailable"
        continue
    fi
    Xvfb -displayfd 3 -screen 0 "${size}x24" -auth "$XAUTHORITY" -nolisten tcp -noreset 3>"$tmp/display-$size" &
    xpid=$!
    for _ in {1..100}; do
        if [ -s "$tmp/display-$size" ]; then break; fi
        sleep .1
    done
    number=$(cat "$tmp/display-$size")
    [[ "$number" =~ ^[0-9]+$ ]] && kill -0 "$xpid" || exit 1
    export DISPLAY=":$number"
    xauth add "$DISPLAY" . "$cookie"
    if [ "$size" = 1366x768 ] && [ "${ZDWM_PICKER_ONLY:-0}" != 1 ]; then
        ZDWM_PDF_TEST_HOME="$HOME" XDG_CURRENT_DESKTOP=dwm GSK_RENDERER=cairo dbus-run-session -- python3 tests/pdf_x11.py
        # Run palette tests with fresh settings inside the disposable home.
        mv "$HOME/.config/zdwm/pdf-tools.toml" "$tmp/first-session.toml"
        ZDWM_PDF_TEST_HOME="$HOME" XDG_CURRENT_DESKTOP=dwm GSK_RENDERER=cairo dbus-run-session -- python3 tests/pdf_brush_x11.py
    fi
    picker_args=()
    if [ "$size" = 2700x900 ]; then
        xrandr --setmonitor First 1600/400x900/225+0+0 screen
        xrandr --setmonitor Second 1100/275x750/188+1600+0 none
        picker_args=(--monitors)
    elif [ "${ZDWM_PICKER_ONLY:-0}" != 1 ]; then
        dbus-run-session -- python3 tests/x11.py "$size"
        # Xvfb -noreset retains the previous manager's properties after logout.
        xprop -root -remove _NET_SUPPORTING_WM_CHECK -remove _ZDWM_REVISION
    fi
    XDG_CURRENT_DESKTOP=dwm dbus-run-session -- python3 tests/picker_x11.py "${picker_args[@]}"
    kill "$xpid"
    wait "$xpid" || true
    xpid=
done
