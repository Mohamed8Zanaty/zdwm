#!/bin/sh
# Emerald Z / X11
set -eu
case "$1" in
  manual) set -- ;;
  foreground) set -- --nofork ;;
  *) exit 2 ;;
esac
export LC_TIME=C
locker=$(command -v i3lock-color || command -v i3lock)
bg=080d0c
accent=00dfa2
fg=edfffa
if [ -r "${ZDWM_GEN:-}/status.json" ]; then
    if values=$(python3 -c 'import json,os
from pathlib import Path
d=json.loads((Path(os.environ["ZDWM_GEN"])/"status.json").read_text())
print(d["lock"][1:],d["palette"]["primary"][1:],d["palette"]["text"][1:])'); then
    read -r bg accent fg <<COLORS
$values
COLORS
    fi
fi
if ! grep -aq greeter-text "$locker"; then exec "$locker" "$@" -e -c "$bg"; fi
exec "$locker" "$@" -e -c "$bg" \
  --clock --force-clock --indicator \
  --greeter-text='< Z />' --greeter-font='JetBrainsMono Nerd Font' \
  --greeter-color="${accent}ff" --greeter-size=38 --greeter-pos='x+w/2:y+h/2-124' \
  --time-str='%H:%M' --time-size=92 --time-color="${fg}ff" \
  --time-font='JetBrainsMono Nerd Font' --time-pos='x+w/2:y+h/2-4' \
  --date-str='%A  ·  %d %B %Y' --date-size=20 --date-color=90bbafff \
  --date-font='JetBrainsMono Nerd Font' --date-pos='x+w/2:y+h/2+48' \
  --ind-pos='x+w/2:y+h/2+158' --radius=55 --ring-width=3 \
  --line-color=00000000 --inside-color=0d1d19ff --ring-color=1f6552ff \
  --keyhl-color="${accent}ff" --bshl-color=ffcb6bff \
  --insidever-color=10362cff --ringver-color="${accent}ff" --verif-color=d8fff2ff \
  --insidewrong-color=381820ff --ringwrong-color=ff5370ff --wrong-color=ffd6ddff \
  --verif-text='Checking' --wrong-text='Retry' --verif-size=16 --wrong-size=16
