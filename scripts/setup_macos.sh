#!/bin/sh
# Native build dependencies, exact hashes, no collection access.
set -eu
cd "$(dirname "$0")/.."
python_bin="${POKE_PYTHON:-python3.12}"
test "$(uname -s)" = Darwin || { echo 'Se requiere macOS.' >&2; exit 2; }
xcrun --find swiftc >/dev/null
"$python_bin" -c 'import platform,sys; assert sys.version_info[:2]==(3,12) and platform.machine() in ("arm64","x86_64"), "Se requiere CPython 3.12 nativo"'
[ -e .venv ] || "$python_bin" -m venv .venv
.venv/bin/python -c 'import platform,sys; assert sys.version_info[:2]==(3,12) and platform.machine()==sys.argv[1], "Entorno incompatible: usa una carpeta de trabajo nueva"' "$(uname -m)"
case "$(uname -m)" in
  arm64) .venv/bin/python -m pip install --only-binary=:all: --require-hashes -r requirements-spike-arm64.txt -r requirements-export.txt ;;
  x86_64) .venv/bin/python -m pip install --only-binary=:all: --require-hashes -r requirements-intel.txt ;;
  *) exit 2 ;;
esac
.venv/bin/python -m pip check
echo 'SETUP_OK. Siguiente: sh scripts/prepare_resources.sh'
