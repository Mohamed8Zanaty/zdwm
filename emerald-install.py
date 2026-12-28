#!/usr/bin/env python3
"""Compatibility entry for previous install commands."""

import os
import sys
from pathlib import Path

installer = Path(__file__).resolve().with_name("install.sh")
options = {"--check": "--dry-run", "--restore": "--rollback", "--install": "--full"}
os.execv(installer, [str(installer), *(options.get(a, a) for a in sys.argv[1:])])
