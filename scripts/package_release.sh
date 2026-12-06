#!/bin/sh
# Only package a freshly built public app. No catalog, models or collection.
set -eu
cd "$(dirname "$0")/.."
target_arch="${1:-$(uname -m)}"
python_bin="${POKE_BUILD_PYTHON:-$PWD/.venv/bin/python}"
app="$PWD/build/public-dist-$target_arch/PokeArchivo.app"
out="${2:-$PWD/build/releases}"
mkdir -p "$out"
out=$(cd "$out" && pwd -P)
zip="$out/PokeArchivo-v0.1.0-beta.1-macos-$target_arch.zip"
test ! -e "$zip" || { echo 'Ya existe el ZIP; usa un directorio nuevo.' >&2; exit 2; }
codesign --verify --deep --strict "$app"
stage=$(mktemp -d "$PWD/build/public-package.XXXXXX")
trap 'rm -r -- "$stage"' EXIT HUP INT TERM
mkdir "$stage/PokeArchivo"
ditto --norsrc "$app" "$stage/PokeArchivo/PokeArchivo.app"
cp scripts/Preparar_recursos.command "$stage/PokeArchivo/Preparar_recursos.command"
chmod +x "$stage/PokeArchivo/Preparar_recursos.command"
cp docs/INSTALACION.md "$stage/PokeArchivo/LEEME.md"
cp THIRD_PARTY_NOTICES.md "$stage/PokeArchivo/TERCEROS.md"
cp LICENSE "$stage/PokeArchivo/LICENSE"
ditto --norsrc licenses "$stage/PokeArchivo/LICENCIAS"
arch "-$target_arch" "$python_bin" scripts/collect_notices.py "$stage/PokeArchivo/LICENCIAS/runtime"
mkdir "$stage/PokeArchivo/PokeArchivo-resources"
cp docs/RECURSOS.md "$stage/PokeArchivo/PokeArchivo-resources/LEEME.md"
ditto -c -k --norsrc --keepParent "$stage/PokeArchivo" "$stage/PokeArchivo.zip"
mkdir "$stage/verified"
ditto -x -k "$stage/PokeArchivo.zip" "$stage/verified"
codesign --verify --deep --strict "$stage/verified/PokeArchivo/PokeArchivo.app"
arch "-$target_arch" "$python_bin" scripts/audit_public_zip.py "$stage/PokeArchivo.zip" --binary
mv "$stage/PokeArchivo.zip" "$zip"
shasum -a 256 "$zip"
