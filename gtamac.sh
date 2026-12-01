#!/bin/sh
# Atajo para ejecutar gtamac sin instalarlo: ./gtamac.sh doctor
DIR="$(cd "$(dirname "$0")" && pwd)"
PYTHONPATH="$DIR${PYTHONPATH:+:$PYTHONPATH}" exec python3 -m gtamac "$@"
