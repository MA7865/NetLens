#!/usr/bin/env bash
# netwatch.sh - start NetWatch on Linux (capture backend via sudo + dashboard), then open the browser.
# Usage: ./netwatch.sh        (make it runnable once with: chmod +x netwatch.sh)
cd "$(dirname "$(readlink -f "$0")")" || exit 1
if [ ! -x .venv/bin/python ]; then
    echo "Virtual environment not found. Create it once:"
    echo "  python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
    read -r -p "Press Enter to close." _
    exit 1
fi
exec .venv/bin/python launcher.py
