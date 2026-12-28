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
muted=90bbaf
surface=0d1d19
border=1f6552
warning=ffcb6b
selection=10362c
error=ff5370
if [ -r "${ZDWM_GEN:-}/status.json" ]; then
    if values=$(python3 -c 'import json,os
from pathlib import Path
d=json.loads((Path(os.environ["ZDWM_GEN"])/"status.json").read_text())
print(d["lock"][1:], *(d["palette"][k][1:] for k in "primary text muted surface border warning selection error".split()))'); then
    read -r bg accent fg muted surface border warning selection error <<COLORS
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
  --date-str='%A  ·  %d %B %Y' --date-size=20 --date-color="${muted}ff" \
  --date-font='JetBrainsMono Nerd Font' --date-pos='x+w/2:y+h/2+48' \
  --ind-pos='x+w/2:y+h/2+158' --radius=55 --ring-width=3 \
  --line-color=00000000 --inside-color="${surface}ff" --ring-color="${border}ff" \
  --keyhl-color="${accent}ff" --bshl-color="${warning}ff" \
  --insidever-color="${selection}ff" --ringver-color="${accent}ff" --verif-color="${fg}ff" \
  --insidewrong-color="${surface}ff" --ringwrong-color="${error}ff" --wrong-color="${fg}ff" \
  --verif-text='Checking' --wrong-text='Retry' --verif-size=16 --wrong-size=16
