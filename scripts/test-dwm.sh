#!/bin/sh
set -eu
root=$(CDPATH="" cd -- "$(dirname -- "$0")/.." && pwd)
exec "$root/tests/x11.sh"
