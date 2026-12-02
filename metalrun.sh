#!/bin/sh
# Shortcut to run metalrun without installing it: ./metalrun.sh doctor
DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHONPATH="$DIR${PYTHONPATH:+:$PYTHONPATH}" exec python3 -m metalrun "$@"
