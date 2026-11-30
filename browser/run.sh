#!/bin/sh
set -eu
cd "$(dirname "$0")/.."
export PYTHONPATH="$PWD/src"
exec .venv/bin/python browser/server.py "$@"
