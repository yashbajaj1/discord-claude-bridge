#!/bin/sh
# Starts the bridge. Creates the venv on first run (needs Python 3.10+; Homebrew python3.13 here).
set -e
cd "$(dirname "$0")"
[ -d .venv ] || python3.13 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
exec .venv/bin/python bot.py
