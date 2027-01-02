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
listener=
cleanup() {
    if [[ -n $listener ]]; then kill "$listener" 2>/dev/null || :; fi
    kill "$child" 2>/dev/null || :
}
trap cleanup EXIT
trap 'exit' HUP INT TERM
shopt -s nullglob
lids=(/proc/acpi/button/lid/*/state)
if (( ${#lids[@]} )) && [[ ${ZDWM_LID:-Lock only} == "Lock only" ]]; then
    prev=open
    check_lids() {
        state=open
        for lid in "${lids[@]}"; do
            if read -r _ value < "$lid" && [[ $value == closed ]]; then state=closed; fi
        done
        if [[ $state == closed && $prev == open ]]; then
            xset s activate 9>&-
        fi
        prev=$state
    }

    # acpid delivers button/lid events even when a docked lid is inhibited.
    # Keep /proc as the source of truth for machines with multiple switches.
    if [[ -S /run/acpid.socket ]] && command -v acpi_listen >/dev/null; then
        exec 8< <(exec stdbuf -oL acpi_listen 9>&-)
        listener=$!
        check_lids
        while kill -0 "$child" 2>/dev/null; do
            if read -r -t 1 event <&8; then
                if [[ $event == button/lid* ]]; then check_lids; fi
            elif (( $? <= 128 )); then
                # EOF or read error, fall back immediately.
                kill "$listener" 2>/dev/null || :
                wait "$listener" 2>/dev/null || :
                listener=
                break
            fi
        done
        exec 8<&-
    fi

    # elogind's LidClosed need not emit change signals. On Linux, opening both
    # ends of a private pipe gives Bash a timeout without forking sleep per tick.
    exec 8<> <(:)
    while kill -0 "$child" 2>/dev/null; do
        check_lids
        read -r -t 1 -u 8 _ || :
    done
    exec 8>&-
else
    echo "No readable ACPI lid file. Only elogind sleep/lock events are available." >&2
fi
wait "$child"
notify-send -a Emerald -u critical "zdwm lock" "Automatic lock stopped. Check the session log." 9>&- || :
