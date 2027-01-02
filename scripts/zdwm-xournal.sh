#!/bin/sh
binary="$HOME/.local/opt/xournalpp-solid/bin/xournalpp"
if [ -x "$binary" ] && "$binary" --version >/dev/null 2>&1; then
    exec "$binary" "$@"
fi
exec /usr/bin/xournalpp "$@"
