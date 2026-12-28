#!/bin/sh
set -eu
case "${1:-}" in
    vol-up|vol-down|mute|mic) exec python3 "$(dirname "$0")/../zdwm/audio.py" "$1" ;;
    bright-up) brightnessctl -c backlight -q set +5% ;;
    bright-down) brightnessctl -c backlight --min-value=1 -q set 5%- ;;
    *) exit 2 ;;
esac
