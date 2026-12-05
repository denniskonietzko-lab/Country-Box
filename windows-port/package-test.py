"""Assemble a Country-Box Windows ZIP; verify exact read-back bytes."""
import argparse
import hashlib
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--stage', type=Path, required=True, help='Directory that contains the staged Country-Box folder')
parser.add_argument('--out', type=Path, required=True, help='New ZIP path, must not exist')
parser.add_argument('--verify-dir', type=Path, required=True, help='Fresh path for the extracted verification copy')
parser.add_argument('--online-preview', action='store_true', help='Package the public preview without vendor tools')
a = parser.parse_args()
stage, archive, verify = (p.resolve() for p in (a.stage, a.out, a.verify_dir))
if archive.exists() or verify.exists() or archive.is_relative_to(stage) or verify.is_relative_to(stage):
    parser.error('Output and verify paths must not exist and must be outside the input stage.')
required = {
    'country-box-launcher.exe', 'SDL3.dll', 'START-HIER.txt', '1-Codec-von-Cisco.cmd',
    'portable.flag', 'prep/core/tools/build_linux.py', 'prep/build/xlate/mp4_xlate.exe',
    'prep/build/xlate/mp4_xlate.id', 'toolchain/python/python.exe', 'toolchain/llvm/bin/clang.exe',
    'toolchain/llvm/bin/ld.lld.exe', 'toolchain/deps-mingw/bin/ninja.exe',
    'toolchain/deps-mingw/bin/libopus-0.dll', 'toolchain/deps-mingw/bin/libunwind.dll',
}
if a.online_preview:
    required = {
        'country-box-launcher.exe', '1-Setup-Windows.cmd', '2-Codec-von-Cisco.cmd', 'Codec-von-Cisco.py',
        'START-WINDOWS.txt', 'setup-windows.py', 'windows-dependencies.json', 'portable.flag',
        '3-Update-From-1.0.9.cmd', 'upgrade-windows.py',
        'prep/core/tools/build_linux.py', 'prep/build/xlate/mp4_xlate.exe', 'prep/build/xlate/mp4_xlate.id',
        'Notices/README.md', 'Notices/Country-Box-MIT.txt', 'Notices/LLVM-LICENSE.txt',
    }


def digest(f):
    return hashlib.file_digest(f, 'sha256').digest()

root = stage / 'Country-Box'
items = {}
for p in sorted(root.rglob('*')):
    rel = p.relative_to(root)
    if p.is_symlink():
        raise ValueError(f'Symlink in stage: {rel}')
    if not p.is_file() or '__pycache__' in rel.parts or p.suffix.lower() == '.pyc':
        continue
    if p.name.lower() in {'openh264.dll', 'country-box.exe', 'library.ini', 'mp4.ini'} or {x.lower() for x in rel.parts} & {'exefs', 'romfs', 'country-box-data', '.git'} or p.suffix.lower() in {'.nso','.npdm','.nsp','.xci'}:
        raise ValueError(f'Unexpected generated/private payload: {rel}')
    if a.online_preview and (rel.parts[0].casefold() == 'toolchain' or
                             (p.suffix.casefold() in {'.exe', '.dll', '.pyd', '.a', '.lib', '.zip', '.whl', '.pdb', '.log', '.nupkg'} and
                              rel.as_posix() not in {'country-box-launcher.exe', 'prep/build/xlate/mp4_xlate.exe'})):
        raise ValueError(f'Unexpected public preview payload: {rel}')
    items[rel.as_posix()] = p
assert required <= items.keys(), required - items.keys()
assert len(items) == len({k.casefold() for k in items}), 'Case-insensitive Windows name collision'
with ZipFile(archive, 'x', ZIP_DEFLATED, compresslevel=3) as z:
    for name, path in items.items():
        z.write(path, 'Country-Box/' + name)
with ZipFile(archive) as z:
    assert z.testzip() is None
    assert set(z.namelist()) == {'Country-Box/' + k for k in items}
    verify.mkdir(exist_ok=False)
    z.extractall(verify)
for name, path in items.items():
    with path.open('rb') as a, (verify / 'Country-Box' / name).open('rb') as b:
        assert digest(a) == digest(b), name
with archive.open('rb') as f:
    print(archive, 'files:', len(items), 'bytes:', archive.stat().st_size, 'sha256:', digest(f).hex())
