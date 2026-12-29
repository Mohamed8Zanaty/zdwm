#!/usr/bin/env bash
# zdwm power menu v1
set -u
root=$(CDPATH="" cd -- "$(dirname -- "$0")/.." && pwd)
theme="$root/config/rofi/emerald.rasi"
if [[ -n ${ZDWM_GEN:-} ]]; then theme="$ZDWM_GEN/launcher.rasi"; fi
mode=${1:-menu}
case "$mode" in menu|logout|lock|--preview) ;; *) exit 2 ;; esac

fail() {
    echo "$1" >&2
    notify-send -a Emerald -u critical "zdwm Power" "$1" 2>/dev/null || :
    exit 1
}
if [[ "$mode" != --preview ]]; then
    [[ ${XDG_CURRENT_DESKTOP:-} == dwm && ${XDG_SESSION_TYPE:-} == x11 ]] ||
        fail "Open this menu from the zdwm X11 session."
fi
lock_screen() {
    "$root/scripts/emerald-lock.sh" manual || fail "Lock failed. Sleep cancelled."
}
if [[ "$mode" == lock ]]; then lock_screen; exit 0; fi

choose() {
    local title="$1"
    shift
    printf '%s\n' "$@" | rofi -dmenu -i -no-custom -no-auto-select -format s \
        -p "$title" -theme "$theme" -theme-str "window { width: calc(44ch max 310px min 94%); } listview { lines: $#; } element-text { font: @popup-button; } entry { placeholder: \"Choose…\"; }"
}
heading='Z  /  POWER'

if [[ "$mode" == logout ]]; then item="   Log out"; else
item=$(choose "$heading" '   Lock' '   Sleep' '   Log out' '   Restart' '   Shut down') || exit 0
fi
case "$item" in
    *'   Lock') action=lock ;;
    *'   Sleep') action=suspend ;;
    *'   Log out') action=logout ;;
    *'   Restart') action=reboot ;;
    *'   Shut down') action=poweroff ;;
    *) exit 0 ;;
esac
if [[ "$action" != lock ]]; then
    confirm="Confirm · $item"
    answer=$(choose 'Z  /  CONFIRM' 'Cancel' "$confirm") || exit 0
    [[ "$answer" == "$confirm" ]] || exit 0
fi
if [[ "$mode" == --preview ]]; then echo "Preview only: $action"; exit 0; fi
case "$action" in
    lock) lock_screen ;;
    suspend) lock_screen; loginctl suspend || fail "Suspend failed. Check elogind permissions." ;;
    logout) if [[ -n ${ZDWM_SOCKET:-} ]]; then
            exec python3 -c 'import os,socket
with socket.socket(socket.AF_UNIX) as s:
    s.settimeout(5)
    s.connect(os.environ["ZDWM_SOCKET"])
    s.sendall(b"logout")
    if s.recv(8)!=b"ok":raise SystemExit("Logout was not acknowledged")'
        fi
        xdotool key --clearmodifiers super+shift+q || fail "Could not send the dwm quit shortcut." ;;
    reboot|poweroff) loginctl "$action" || fail "Power action failed. Check elogind and polkit." ;;
esac
