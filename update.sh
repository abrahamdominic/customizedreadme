#!/bin/sh
# Rebuilds the card with today's numbers and publishes it. Uses the GitHub CLI
# login on this machine, so no token is stored in the repo or on GitHub.
set -e
cd "$(dirname "$0")"
python3 build.py
git add print.svg timeline.svg stats.json
if git diff --cached --quiet; then
  echo "Card already up to date."
  exit 0
fi
git commit -m "Refresh profile card"
git push
