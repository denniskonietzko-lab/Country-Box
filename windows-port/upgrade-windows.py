"""Replace a supported portable 1.0.9 Windows install, retaining a rollback copy."""
import argparse
from functools import lru_cache
import hashlib
import os
from pathlib import Path
import shutil
import stat
import tempfile

APP = 'country-box-launcher.exe'
DATA = 'Country-Box-data'
GAMES = ('dkcrhd', 'dkctf')
OLD_LAUNCHERS = {  # Public Windows Preview 1 and the earlier private Windows Test 1.
    'daa717ebe1531aef0589b0bd2d62d4619c4c793e5f7e8c8a9283cee258becab1',
    '3d7146619f5af37abaf984a1389c0e43c099af60ba8909c67553229147b4852e',
}
CODEC = Path('toolchain/deps-mingw/bin/openh264.dll')
CODEC_SHA256 = '0ef5e7f3b38753b15c13afa0418d4d7805fa228e6adfd3e425bbf758cff1c288'
APP_FILES = (APP, 'portable.flag', 'SDL3.dll', '1-Setup-Windows.cmd', '2-Codec-von-Cisco.cmd',
             '3-Update-From-1.0.9.cmd', 'setup-windows.py', 'upgrade-windows.py',
             'Codec-von-Cisco.py', 'windows-dependencies.json', 'START-WINDOWS.txt')
APP_DIRS = ('prep', 'Notices', 'toolchain')
REQUIRED_SETUP = ('prep/lifter.id', 'toolchain/python/python.exe', 'toolchain/llvm/bin/clang.exe',
                  'toolchain/deps-mingw/bin/SDL3.dll', 'toolchain/deps-mingw/bin/ninja.exe')


@lru_cache(maxsize=1)
def windows_filesystem_api():
    if os.name != 'nt':
        raise RuntimeError('Win32 filesystem API is unavailable')
    import ctypes as c
    from ctypes import wintypes as w

    k = c.WinDLL('kernel32', use_last_error=True)
    k.GetFileAttributesW.argtypes = [w.LPCWSTR]
    k.GetFileAttributesW.restype = w.DWORD
    k.GetDriveTypeW.argtypes = [w.LPCWSTR]
    k.GetDriveTypeW.restype = w.UINT
    k.GetVolumeInformationW.argtypes = [w.LPCWSTR, w.LPWSTR, w.DWORD, w.LPDWORD,
                                       w.LPDWORD, w.LPDWORD, w.LPWSTR, w.DWORD]
    k.GetVolumeInformationW.restype = w.BOOL
    return c, k


def windows_file_attributes(path):
    if os.name != 'nt':
        return 0
    c, k = windows_filesystem_api()
    attrs = k.GetFileAttributesW(str(path))
    if attrs == 0xffffffff:  # INVALID_FILE_ATTRIBUTES
        raise c.WinError(c.get_last_error())
    return attrs


def supports_directory_ids(path):
    if os.name != 'nt':
        return True  # host-side transaction tests
    c, k = windows_filesystem_api()
    if k.GetDriveTypeW(path.anchor) != 3:  # DRIVE_FIXED; no network or removable drives
        return False
    filesystem = c.create_unicode_buffer(32)
    if not k.GetVolumeInformationW(path.anchor, None, 0, None, None, None, filesystem, len(filesystem)):
        raise c.WinError(c.get_last_error())
    return filesystem.value.upper() == 'NTFS'


def clean(path, *, missing=False):
    """Check the object itself, including junctions and dangling reparse points."""
    try:
        # Windows lstat may follow reparse tags it does not recognize.
        if windows_file_attributes(path) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise ValueError(f'Linked path is not supported: {path}')
        info = path.lstat()
    except FileNotFoundError:
        if missing:
            return None
        raise
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise ValueError(f'Linked path is not supported: {path}')
    return info


def ordinary(path, kind):
    info = clean(path)
    if info is None or not kind(info.st_mode):
        raise ValueError(f'Unexpected file or folder type: {path}')
    return path


def same_or_inside(path, base):
    return path == base or path.is_relative_to(base)


def sha(path):
    with ordinary(path, stat.S_ISREG).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def checked_copy(src, dst):
    expected = sha(src)
    dst.parent.mkdir(parents=True, exist_ok=True)
    # The destination tree is private staging; still refuse an existing file.
    with src.open('rb') as a, dst.open('xb') as b:
        shutil.copyfileobj(a, b)
    if sha(dst) != expected or sha(src) != expected:
        raise OSError(f'File changed during the copy: {src}')


def checked_tree(src, dst):
    ordinary(src, stat.S_ISDIR)
    dst.mkdir(parents=True)
    for child in src.iterdir():
        target = dst / child.name
        info = clean(child)
        if info is not None and stat.S_ISDIR(info.st_mode):
            checked_tree(child, target)
        else:
            checked_copy(child, target)


def tree_digest(root):
    info = clean(root, missing=True)
    if info is None:
        return None
    if stat.S_ISDIR(info.st_mode):
        return {p.name: tree_digest(p) for p in root.iterdir()}
    return sha(root)


def saved_content(data):
    games = data / 'games'
    if clean(games, missing=True) is not None:
        ordinary(games, stat.S_ISDIR)
    entries = {}
    for game in GAMES:
        directory = games / game
        if clean(directory, missing=True) is not None:
            ordinary(directory, stat.S_ISDIR)
        entries[game] = (tree_digest(directory / 'profile'), tree_digest(directory / 'mp4.ini'))
    return entries


def check_idle():
    if os.name != 'nt':
        return  # the portable transaction is unit-tested on this host too
    import ctypes as c
    from ctypes import wintypes as w

    class Entry(c.Structure):
        _fields_ = [('size', w.DWORD), ('usage', w.DWORD), ('pid', w.DWORD), ('heap', c.c_size_t),
                    ('module', w.DWORD), ('threads', w.DWORD), ('parent', w.DWORD), ('priority', w.LONG),
                    ('flags', w.DWORD), ('exe', w.WCHAR * 260)]

    k = c.WinDLL('kernel32', use_last_error=True)
    k.CreateToolhelp32Snapshot.argtypes = [w.DWORD, w.DWORD]
    k.CreateToolhelp32Snapshot.restype = w.HANDLE
    k.CloseHandle.argtypes = [w.HANDLE]
    k.CloseHandle.restype = w.BOOL
    for api in (k.Process32FirstW, k.Process32NextW):
        api.argtypes = [w.HANDLE, c.POINTER(Entry)]
        api.restype = w.BOOL
    handle = k.CreateToolhelp32Snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if handle == c.c_void_p(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        entry = Entry(size=c.sizeof(Entry))
        if not k.Process32FirstW(handle, c.byref(entry)):
            raise c.WinError(c.get_last_error())
        while True:
            if entry.exe.casefold() in {APP, 'country-box.exe'}:
                raise ValueError('Country-Box is running. Close all Country-Box games and launchers first.')
            if not k.Process32NextW(handle, c.byref(entry)):
                if c.get_last_error() != 18:  # ERROR_NO_MORE_FILES
                    raise c.WinError(c.get_last_error())
                break
    finally:
        k.CloseHandle(handle)


def check_library_path(path, message):
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError(message)
    # Inspect the route before resolving aliases. Resolving a chain first can hide
    # an intermediate link that would stop working as soon as the old tree moves.
    for component in (*reversed(path.parents), path):
        try:
            info = clean(component, missing=True)
        except ValueError as exc:
            raise ValueError(message) from exc
        if info is None:  # A build or external copy may not be present yet.
            break
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError(message)


def read_library(app, data):
    # Match the launcher's INI parsing; keep the original encoding of copy paths.
    if clean(data / 'library-location', missing=True) is not None:
        raise ValueError('This installation has a custom library location. Use a separate installation.')
    ini = ordinary(data / 'library.ini', stat.S_ISREG)
    if ini.stat().st_size > 1_000_000:
        raise ValueError('Unexpected library.ini size')
    raw = ini.read_bytes()
    values = {game.encode(): {} for game in GAMES}
    game = None
    for line in raw.split(b'\n'):
        line = line.strip(b' \t\r')
        if not line or line.startswith(b'#'):
            continue
        if line.startswith(b'[') and line.endswith(b']'):
            game = line[1:-1].lower()
        elif game in values and b'=' in line:
            key, val = line.split(b'=', 1)
            values[game][key.strip()] = val.strip(b' \t\r')
    out = []
    moved_roots = (app, data, app.resolve(), data.resolve())
    for game, rec in values.items():
        if val := rec.get(b'build'):
            actual = Path(os.fsdecode(val))
            message = 'This installation uses a custom or linked game build folder. Use a separate installation.'
            check_library_path(actual, message)
            if actual.resolve() != (data / 'games' / game.decode()).resolve():
                raise ValueError(message)
        if val := rec.get(b'copy'):
            copy = Path(os.fsdecode(val))
            message = 'The game copy must use an unlinked path outside the program and data folders before upgrading.'
            check_library_path(copy, message)
            if any(same_or_inside(candidate, moved)
                   for candidate in (copy, copy.resolve()) for moved in moved_roots):
                raise ValueError(message)
            out.extend((b'[' + game + b']', b'copy = ' + val, b''))
    # Do not trust a v1.0.9 verification stamp in v1.0.10. The launcher will offer a re-check.
    return raw, b'\n'.join(out)


def move(src, dest):
    if clean(dest, missing=True) is not None:
        raise FileExistsError(f'Will not overwrite an existing folder: {dest}')
    src.rename(dest)


class RecoveryRequired(RuntimeError):
    pass


def directory_id(path):
    info = clean(path, missing=True)
    if info is None:
        return None
    if not stat.S_ISDIR(info.st_mode) or not info.st_ino:
        raise ValueError(f'Cannot verify the folder identity: {path}')
    return info.st_dev, info.st_ino


def require_directory(path, expected):
    if directory_id(path) != expected:
        raise ValueError(f'Folder identity changed: {path}')


def install_moves(steps, identities, backup, validate_frozen, confirmed):
    if None in identities or len(set(identities)) != len(steps):
        raise ValueError('Cannot distinguish the original and staged folders. Nothing was replaced.')
    transactions = list(zip(steps, identities))
    for (src, _), expected in transactions:
        require_directory(src, expected)
    try:
        for i, ((src, dst), expected) in enumerate(transactions):
            if i == 2:  # Both old folders must still be frozen under their backup names.
                for (_, frozen), original in transactions[:2]:
                    require_directory(frozen, original)
                validate_frozen()
            if i == 3:  # Never activate the launcher against an unknown data folder.
                require_directory(steps[2][1], identities[2])
            require_directory(src, expected)
            move(src, dst)
            require_directory(dst, expected)
        for (_, dst), expected in transactions:
            require_directory(dst, expected)
    except (Exception, KeyboardInterrupt) as exc:
        failures = []
        # An interrupt can land after a rename. Identify every folder, not just its name,
        # and restore the old launcher only after the original data is back in place.
        for i in reversed(range(len(transactions))):
            (src, dst), expected = transactions[i]
            try:
                current = directory_id(src)
                if current == expected:
                    continue
                if i in (1, 2) and directory_id(steps[0][0]) is not None:
                    raise ValueError('Will not change live data while a launcher is still at the original program path.')
                if i == 0:
                    require_directory(steps[1][0], identities[1])
                if current is not None:
                    raise FileExistsError(f'Will not overwrite an unexpected folder: {src}')
                require_directory(dst, expected)
                move(dst, src)
                require_directory(src, expected)
            except (Exception, KeyboardInterrupt) as err:
                failures.append(str(err))
        if failures:
            raise RecoveryRequired(f'Automatic rollback could not finish. Do not start the launcher. '
                                   f'See RESTORE.txt in {backup}. {"; ".join(failures)}') from exc
        for (src, _), expected in transactions:
            require_directory(src, expected)
        confirmed()
        raise
    confirmed()


def upgrade(source, old):
    if any(os.environ.get(k) for k in ('CB_LAUNCHER_HOME', 'CB_PORTABLE_EXE')):
        raise ValueError('Custom launcher paths are not supported by this update.')
    source, old = map(lambda p: Path(os.path.abspath(p)), (source, old))
    data = old.parent / DATA
    lock = old.parent / '.country-box-upgrade.lock'
    if clean(lock, missing=True) is not None:
        raise FileExistsError(f'Another update is running or was interrupted. See {lock / "backup.txt"}.')
    for path in (source, old, data):
        for dir_ in (*reversed(path.parents), path):
            ordinary(dir_, stat.S_ISDIR)
    if not supports_directory_ids(old):
        raise ValueError('The old installation must be on a fixed local NTFS drive for a safe update.')
    original_ids = (directory_id(old), directory_id(data))
    if old.name.casefold() == DATA.casefold() or source.parent == old.parent or any(
            same_or_inside(source, p) or same_or_inside(p, source) for p in (old, data)):
        raise ValueError('Extract the new ZIP in a separate parent folder and select the old program folder.')
    if sha(old / APP) not in OLD_LAUNCHERS or not ordinary(old / 'portable.flag', stat.S_ISREG).is_file():
        raise ValueError('Select the portable Country-Box 1.0.9 Windows Preview 1 or Test 1 program folder.')
    for rel in (*APP_FILES, *REQUIRED_SETUP):
        ordinary(source / rel, stat.S_ISREG)
    for rel in APP_DIRS:
        ordinary(source / rel, stat.S_ISDIR)
    original_ini, new_ini = read_library(old, data)
    check_idle()
    lock.mkdir()
    pointer = lock / 'backup.txt'
    keep_lock = False
    backup = None
    try:
        # One volume: directory renames don't copy or delete the old installation or its data.
        backup = Path(tempfile.mkdtemp(prefix='Country-Box-1.0.9-backup-', dir=old.parent))
        stage = backup / 'staging'
        next_app, next_data = stage / 'app', stage / 'data'
        next_app.mkdir(parents=True)
        next_data.mkdir()
        (backup / 'RESTORE.txt').write_text(
            'Close all Country-Box games and launchers.\n'
            'For EACH original folder listed below, look in this backup first.\n'
            'If that folder is NOT in the backup, leave its live copy alone.\n'
            'If it IS in the backup, first rename any live folder at that exact path (keep it and its saves).\n'
            'Then move the backed-up folder back to that path. Never merge or overwrite the folders.\n'
            f'Original program: {old}\nOriginal data: {data}\n'
            'Only after the original program and data are both back in place, remove the leftover\n'
            '.country-box-upgrade.lock folder, if present, before retrying the update.\n',
            encoding='utf-8',
        )
        with pointer.open('x', encoding='utf-8') as f:
            f.write(str(backup) + '\n')
            f.flush()
            os.fsync(f.fileno())
        print('Staging the new program and checking the save copies...', flush=True)
        for rel in APP_FILES:
            checked_copy(source / rel, next_app / rel)
        for rel in APP_DIRS:
            checked_tree(source / rel, next_app / rel)
        if sha(next_app / 'SDL3.dll') != sha(next_app / 'toolchain/deps-mingw/bin/SDL3.dll'):
            raise ValueError('The new setup is incomplete or uses mismatched SDL3.dll files.')
        if clean(next_app / CODEC, missing=True) is not None:
            if sha(next_app / CODEC) != CODEC_SHA256:
                raise ValueError('The new folder has an unrecognized OpenH264 DLL. Use the Cisco installer.')
        elif clean(old / CODEC, missing=True) is not None and sha(old / CODEC) == CODEC_SHA256:
            checked_copy(old / CODEC, next_app / CODEC)
        if clean(data / 'games', missing=True) is not None:
            ordinary(data / 'games', stat.S_ISDIR)
        for game in GAMES:
            src, dst = data / 'games' / game, next_data / 'games' / game
            if clean(src, missing=True) is None:
                continue
            ordinary(src, stat.S_ISDIR)
            if clean(src / 'profile', missing=True) is not None:
                checked_tree(src / 'profile', dst / 'profile')
            if clean(src / 'mp4.ini', missing=True) is not None:
                checked_copy(src / 'mp4.ini', dst / 'mp4.ini')
        (next_data / 'library.ini').write_bytes(new_ini)
        check_idle()
        if read_library(old, data)[0] != original_ini or sha(old / APP) not in OLD_LAUNCHERS:
            raise ValueError('The old installation changed while preparing the update. Nothing was replaced.')
        def validate_frozen():
            check_idle()
            if ((backup / DATA / 'library.ini').read_bytes() != original_ini or
                    saved_content(backup / DATA) != saved_content(next_data)):
                raise ValueError('The saves or settings changed while the upgrade was staging. Restoring version 1.0.9.')

        def confirmed():
            nonlocal keep_lock
            keep_lock = False

        # Leave the old program absent (not startable at its original path) until data is installed.
        identities = (*original_ids, directory_id(next_data), directory_id(next_app))
        keep_lock = True  # only release after a verified commit or a verified complete rollback
        install_moves(((old, backup / old.name), (data, backup / DATA), (next_data, data), (next_app, old)),
                      identities, backup, validate_frozen, confirmed)
        return backup
    except RecoveryRequired:
        raise
    except (Exception, KeyboardInterrupt) as exc:
        if keep_lock and backup is not None:
            raise RecoveryRequired(f'Update or rollback could not be verified. Do not start the launcher. '
                                   f'See RESTORE.txt in {backup}. {exc}') from exc
        raise
    finally:
        if not keep_lock:
            pointer.unlink(missing_ok=True)
            lock.rmdir()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('old_program_folder', type=Path)
    a = p.parse_args()
    if os.name != 'nt':
        p.exit(1, 'Windows update only.\n')
    try:
        backup = upgrade(Path(__file__).parent, a.old_program_folder)
    except (OSError, ValueError, RuntimeError) as exc:
        p.exit(1, f'Update stopped: {exc}\n')
    print(f'Update complete. Backup and restore instructions: {backup}')
    print('Open your usual launcher, check your game copy again, then select Prepare before Play.')


if __name__ == '__main__':
    main()
