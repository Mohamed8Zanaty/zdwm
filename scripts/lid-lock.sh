#!/bin/bash
# Emerald Z / dwm only
set -u
[[ ${XDG_SESSION_TYPE:-} == x11 && ${XDG_CURRENT_DESKTOP:-} == dwm ]] || exit 1
dir=$(CDPATH="" cd -- "$(dirname -- "$0")" && pwd)
exec 9>"${XDG_RUNTIME_DIR:?}/zanaty-lock-${DISPLAY//\//_}.pid"
flock -n 9 || exit 0
if [[ ${ZDWM_LID:-Lock only} == "Lock only" ]] && compgen -G '/proc/acpi/button/lid/*/state' >/dev/null; then
elogind-inhibit --what=handle-lid-switch --who=zdwm --why=Lock-only --mode=block tail --pid=$$ -f /dev/null 9>&- &
fi
xset s "${ZDWM_IDLE:-0}" 0
xss-lock --transfer-sleep-lock -- "$dir/emerald-lock.sh" foreground 9>&- &
child=$!
trap 'kill "$child" 2>/dev/null || true' EXIT
trap 'exit' HUP INT TERM
shopt -s nullglob
lids=(/proc/acpi/button/lid/*/state)
if (( ${#lids[@]} )) && [[ ${ZDWM_LID:-Lock only} == "Lock only" ]]; then
    prev=open
    while kill -0 "$child" 2>/dev/null; do
        state=open
        for lid in "${lids[@]}"; do
            if read -r _ value < "$lid" && [[ $value == closed ]]; then state=closed; fi
        done
        if [[ $state == closed && $prev == open ]]; then
            xset s activate 9>&-
        fi
        prev=$state
        sleep 1 9>&-
    done
else
    echo "No readable ACPI lid file. Only elogind sleep/lock events are available." >&2
fi
wait "$child"
notify-send -a Emerald -u critical "zdwm lock" "Automatic lock stopped. Check the session log." 9>&- || :
