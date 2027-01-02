#!/bin/bash
# Emerald OSD v1
dir=$(CDPATH="" cd -- "$(dirname -- "$0")" && pwd)
case "${1:-}" in
  vol-up|vol-down|mute|mic|bright-up|bright-down) ;;
  *) exec "$dir/media-before-osd.sh" "$@" ;;
esac
if [[ -z ${ZDWM_LEGACY_MEDIA:-} && -x "$dir/../bin/zdwmd" ]]; then
    "$dir/../bin/zdwmd" send "$1" && exit 0
    result=$?
    # 69 means the datagram was never sent. 126/127 cover a broken executable
    # or missing runtime library. An interrupted client may have sent already.
    case $result in
        69|126|127) ;;
        *) exit "$result" ;;
    esac
fi
"$dir/media-before-osd.sh" "$@" || exit $?
if [[ ${XDG_CURRENT_DESKTOP:-dwm} == dwm && -n ${DISPLAY:-} ]]; then
    python3 "$dir/emerald-osd.py" --show "$1" </dev/null >/dev/null 2>>"${XDG_RUNTIME_DIR:-$HOME}/emerald-osd.log" &
fi
exit 0
