#!/bin/bash
# Double-click this file to start (macOS), or run ./start.command (Linux).
cd "$(dirname "$0")" || exit 1
for python in python3 python3.14 python3.13 python3.12 python3.11 python3.10; do
  if "$python" start.py --version-ok >/dev/null 2>&1; then
    exec "$python" start.py "$@"
  fi
done
if command -v python3 >/dev/null; then exec python3 start.py "$@"; fi     # it says which version is needed
echo "Python is not installed yet. Get it from https://www.python.org/downloads/ and start this again."
exit 1
