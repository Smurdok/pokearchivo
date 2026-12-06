"""Reject a macOS bundle with wrong-architecture or too-new Mach-O binaries."""
from pathlib import Path
import argparse
import re
import subprocess

MACHO = {bytes.fromhex(x) for x in ('feedface', 'cefaedfe', 'feedfacf', 'cffaedfe', 'cafebabe', 'bebafeca', 'cafebabf', 'bfbafeca')}


def verify(bundle, arch, maximum):
    checked = 0
    failures = []
    for path in sorted(bundle.rglob('*')):
        if path.is_symlink() or not path.is_file():
            continue
        with path.open('rb') as stream:
            if stream.read(4) not in MACHO:
                continue
        slices = subprocess.check_output(['lipo', '-archs', str(path)], text=True).split()
        if arch not in slices:
            failures.append(f'{path.relative_to(bundle)}: {slices} missing {arch}')
            continue
        build = subprocess.check_output(['xcrun', 'vtool', '-arch', arch, '-show-build', str(path)], text=True)
        versions = re.findall(r'^\s*(?:minos|version)\s+(\d+(?:\.\d+){0,2})\s*$', build, re.M)
        # Tool version also appears under LD, so choose minos or the legacy
        # LC_VERSION_MIN_MACOSX version explicitly, never a tool version.
        minimum = re.search(r'^\s*minos\s+(\d+(?:\.\d+){0,2})', build, re.M)
        if minimum is None and 'LC_VERSION_MIN_MACOSX' in build and versions:
            version = tuple(map(int, versions[0].split('.')))
        elif minimum:
            version = tuple(map(int, minimum[1].split('.')))
        else:
            failures.append(f'{path.relative_to(bundle)}: missing macOS deployment target')
            continue
        if version > maximum:
            failures.append(f'{path.relative_to(bundle)}: minimum macOS {".".join(map(str, version))}')
        checked += 1
    if not checked or failures:
        raise SystemExit('\n'.join(failures) or 'No native binaries found')
    print(f'{checked} Mach-O binaries include {arch} and target macOS <= {".".join(map(str, maximum))}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('bundle', type=Path)
    parser.add_argument('arch', choices=['arm64', 'x86_64'])
    args = parser.parse_args()
    # The Intel Tesseract extension in the official pinned wheel declares
    # 15.7 at Mach-O level, despite the wheel's 15.0 filename tag.
    verify(args.bundle, args.arch, (15, 7, 0) if args.arch == 'x86_64' else (15, 0, 0))
