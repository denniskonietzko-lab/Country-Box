"""Populate a portable Country-Box install from pinned publisher downloads."""
import argparse
import hashlib
import json
import platform
import re
import shutil
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parent
LOCK = ROOT / 'windows-dependencies.json'


def fetch(item, directory):
    destination = directory / item['file']
    request = urllib.request.Request(item['url'], headers={'User-Agent': 'Country-Box-Windows-Setup/1'})
    print(f"Downloading {item['file']}", flush=True)
    digest = hashlib.sha256()
    total = 0
    with urllib.request.urlopen(request, timeout=60) as response, destination.open('xb') as output:
        if not response.geturl().startswith('https://'):
            raise ValueError('Download did not end on HTTPS')
        while chunk := response.read(1 << 20):
            total += len(chunk)
            if total > item['size']:
                raise ValueError(f"Unexpected size: {item['file']}")
            digest.update(chunk)
            output.write(chunk)
    if total != item['size'] or digest.hexdigest() != item['sha256']:
        raise ValueError(f"Download verification failed: {item['file']}")
    return destination


def member_path(name):
    path = PurePosixPath(name)
    if not path.parts or path.is_absolute() or '..' in path.parts or ':' in name or '\\' in name:
        raise ValueError(f'Unsafe archive member: {name}')
    if any(p[-1:] in ('.', ' ') for p in path.parts):
        raise ValueError(f'Unsafe Windows name: {name}')
    return path.parts


def unpack(archive, route):
    """Route only regular files; installing DLLs is not an archive-wide extraction."""
    seen = set()

    def install(name, stream):
        dest = route(member_path(name))
        if dest is None:
            return
        key = str(dest).casefold()
        if key in seen or dest.exists():
            raise ValueError(f'Duplicate file: {name}')
        seen.add(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        with stream() as source, dest.open('xb') as output:
            shutil.copyfileobj(source, output)

    if archive.suffix in {'.whl', '.zip'}:
        with zipfile.ZipFile(archive) as z:
            for item in z.infolist():
                if not item.is_dir():
                    if ((item.external_attr >> 16) & 0o170000) == 0o120000:
                        raise ValueError(f'Unexpected symlink: {item.filename}')
                    install(item.filename, lambda: z.open(item))
    else:
        with tarfile.open(archive, 'r|*') as t:
            for item in t:
                if item.isfile():
                    install(item.name, lambda: t.extractfile(item))
                elif not item.isdir():
                    raise ValueError(f'Unexpected tar member: {item.name}')


def assemble(root, work, cache=None):
    lock = json.loads(LOCK.read_text(encoding='utf-8'))
    names = {item['id'] for item in lock}
    if len(names) != len(lock):
        raise ValueError('Duplicate package ID')
    bundle = work / 'toolchain'
    deps = bundle / 'deps-mingw'
    python = bundle / 'python'
    llvm = bundle / 'llvm'
    bin_dir = deps / 'bin'

    def route(package, parts):
        if package == 'llvm':
            if parts[0] != 'llvm-mingw-20251104-ucrt-x86_64':
                raise ValueError('Unexpected LLVM archive layout')
            return llvm.joinpath(*parts[1:])
        if package == 'python':
            if parts[0] != 'python':
                raise ValueError('Unexpected Python archive layout')
            return python.joinpath(*parts[1:])
        if package in {'capstone', 'numpy', 'unicorn'}:
            return (python / 'Lib' / 'site-packages').joinpath(*parts)
        if package == 'ninja':
            return bin_dir / 'ninja.exe' if parts == ('ninja.exe',) else None
        if package == 'sdl':
            if parts[:2] == ('SDL3-3.2.28', 'x86_64-w64-mingw32') and (
                parts[2] in {'include', 'lib'} or parts[2:] == ('bin', 'SDL3.dll')
            ):
                return deps.joinpath(*parts[2:])
            if parts == ('SDL3-3.2.28', 'LICENSE.txt'):
                return deps / 'share' / 'licenses' / 'SDL3' / 'LICENSE.txt'
            return None
        if parts[0] != 'ucrt64' or len(parts) < 3:
            return None
        if parts[1:3] == ('share', 'licenses'):
            return deps.joinpath(*parts[1:])
        if package == 'msys-openh264':
            return deps.joinpath(*parts[1:]) if parts[1:3] == ('include', 'wels') else None
        if parts[1] in {'include', 'lib'}:
            return deps.joinpath(*parts[1:])
        if parts[1:] == ('bin', 'libopus-0.dll'):
            return bin_dir / parts[-1]
        return None

    for item in lock:
        package = item['id']
        if not re.fullmatch(r'[a-z0-9-]+', package):
            raise ValueError('Invalid dependency name')
        if cache is not None:
            archive = cache / item['file']
            with archive.open('rb') as handle:
                if archive.stat().st_size != item['size'] or hashlib.file_digest(handle, 'sha256').hexdigest() != item['sha256']:
                    raise ValueError(f"Local dependency does not match lock: {item['file']}")
        else:
            archive = fetch(item, work)
        print(f'Installing {package}', flush=True)
        unpack(archive, lambda parts: route(package, parts))
        if cache is None:
            archive.unlink()

    shutil.copyfile(llvm / 'x86_64-w64-mingw32' / 'bin' / 'libunwind.dll', bin_dir / 'libunwind.dll')
    required = [llvm / 'bin' / 'clang.exe', llvm / 'bin' / 'ld.lld.exe', python / 'python.exe',
                bin_dir / 'ninja.exe', bin_dir / 'SDL3.dll', bin_dir / 'libopus-0.dll',
                *[deps / 'lib' / n for n in ['libSDL3.dll.a', 'libvulkan-1.dll.a', 'libvpx.a', 'libz.a', 'libwinpthread.a']],
                *[python / 'Lib' / 'site-packages' / n / '__init__.py' for n in ('capstone', 'numpy', 'unicorn')]]
    if not all(p.is_file() for p in required):
        raise ValueError(f'Incomplete toolchain: {[p.name for p in required if not p.is_file()]}')
    root_sdl = root / 'SDL3.dll'
    if root_sdl.exists() and root_sdl.read_bytes() != (bin_dir / 'SDL3.dll').read_bytes():
        raise ValueError('Existing SDL3.dll does not match. Please use a fresh extraction.')
    if (root / 'toolchain').exists():
        raise ValueError('toolchain already exists. Please use a fresh extraction.')
    if not root_sdl.exists():
        with root_sdl.open('xb') as output, (bin_dir / 'SDL3.dll').open('rb') as source:
            shutil.copyfileobj(source, output)
    bundle.rename(root / 'toolchain')


def main():
    argparse.ArgumentParser(description=__doc__).parse_args()
    if platform.system() != 'Windows' or platform.machine().lower() not in {'amd64', 'x86_64'}:
        raise SystemExit('This setup requires 64-bit x86 Windows.')
    if not (ROOT / 'country-box-launcher.exe').is_file():
        raise SystemExit('Extract the complete Country-Box release ZIP first.')
    if (ROOT / 'toolchain').exists():
        raise SystemExit('Toolchain already exists. Start country-box-launcher.exe or extract a fresh copy.')
    with tempfile.TemporaryDirectory(prefix='.countrybox-setup-', dir=ROOT) as d:
        assemble(ROOT, Path(d))
    print('Setup complete. Start country-box-launcher.exe from this folder.')


if __name__ == '__main__':
    main()
