#!/bin/sh
scripts=$(dirname -- "$0")
if [ -x "$scripts/../bin/zdwmd" ]; then
    exec "$scripts/../bin/zdwmd"
fi
exec "$scripts/emerald-bar.py" --status
