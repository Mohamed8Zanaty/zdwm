#!/bin/sh
set -eu
case "${1:-}" in
    vol-up) wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%+ -l 1.0 ;;
    vol-down) wpctl set-volume @DEFAULT_AUDIO_SINK@ 5%- ;;
    mute) wpctl set-mute @DEFAULT_AUDIO_SINK@ toggle ;;
    mic) wpctl set-mute @DEFAULT_AUDIO_SOURCE@ toggle ;;
    bright-up) brightnessctl -c backlight -q set +5% ;;
    bright-down) brightnessctl -c backlight --min-value=1 -q set 5%- ;;
    *) exit 2 ;;
esac
