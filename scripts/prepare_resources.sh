#!/bin/sh
# Download only pinned upstream resources. Does not inspect a collection.
set -eu
cd "$(dirname "$0")/.."
python_bin="${POKE_BUILD_PYTHON:-$PWD/.venv/bin/python}"
"$python_bin" -m desktop.product --prepare-resources "$@"
