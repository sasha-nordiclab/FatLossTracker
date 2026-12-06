#!/bin/bash
# Double-click in Finder: runs the tracker from source and opens it in the browser.
# Regular users want the ready-made FatLossTracker-<version>.dmg instead (see README).
cd "$(dirname "$0")" || exit 1
exec python3 app.py
