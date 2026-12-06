#!/bin/sh
# Build one target; no resource data is embedded.
set -eu
cd "$(dirname "$0")/.."
target_arch="${1:-$(uname -m)}"
python_bin="${POKE_BUILD_PYTHON:-$PWD/.venv/bin/python}"
case "$target_arch" in
  arm64) minimum=15.0; probe="$PWD/build/pdf-probe/vision_probe" ;;
  x86_64) minimum=15.7; probe="$PWD/build/pdf-probe-intel/vision_probe" ;;
  *) echo 'Arquitectura no admitida.' >&2; exit 2 ;;
esac
arch "-$target_arch" "$python_bin" -c 'import platform,sys; assert platform.machine()==sys.argv[1] and sys.version_info[:2]==(3,12)' "$target_arch"
output="$PWD/build/public-dist-$target_arch"
work="$PWD/build/pyinstaller-$target_arch"
export PYINSTALLER_CONFIG_DIR="$PWD/build/pyinstaller-cache-$target_arch"
export MACOSX_DEPLOYMENT_TARGET=15.0
mkdir -p "$(dirname "$probe")" "$work" "build/swift-cache-$target_arch"
swiftc -O -target "$target_arch-apple-macosx15.0" -module-cache-path "build/swift-cache-$target_arch" scripts/spikes/vision_probe.swift -o "$probe"
arch "-$target_arch" "$python_bin" scripts/build_icon.py
set --
if [ "$target_arch" = x86_64 ]; then set -- --collect-all tesserocr; fi
arch "-$target_arch" "$python_bin" -m PyInstaller --noconfirm --onedir --windowed \
  --name PokeArchivo --icon "$PWD/build/PokeArchivo.icns" --target-arch "$target_arch" --paths . \
  --osx-bundle-identifier "${POKE_BUNDLE_ID:-org.pokearchivo.app}" \
  --distpath "$output" --workpath "$work" --specpath "$work" \
  --add-data "$PWD/frontend:frontend" --add-binary "$probe:." \
  --collect-data pypdfium2_raw --collect-binaries pypdfium2_raw \
  --collect-binaries onnxruntime "$@" desktop/product.py
plist="$output/PokeArchivo.app/Contents/Info.plist"
/usr/libexec/PlistBuddy -c "Set :LSMinimumSystemVersion $minimum" "$plist" || /usr/libexec/PlistBuddy -c "Add :LSMinimumSystemVersion string $minimum" "$plist"
/usr/libexec/PlistBuddy -c 'Set :CFBundleShortVersionString 0.1.0' "$plist" || /usr/libexec/PlistBuddy -c 'Add :CFBundleShortVersionString string 0.1.0' "$plist"
codesign --force --sign - "$output/PokeArchivo.app"
codesign --verify --deep --strict "$output/PokeArchivo.app"
arch "-$target_arch" "$python_bin" scripts/verify_macos_bundle.py "$output/PokeArchivo.app" "$target_arch"
echo "BUILD_OK: $output/PokeArchivo.app"
