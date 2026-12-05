"""Exercise the complete updater transaction against disposable installations."""
import hashlib
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[1] / 'upgrade-windows.py'
spec = importlib.util.spec_from_file_location('updater', SCRIPT)
assert spec is not None and spec.loader is not None
u = importlib.util.module_from_spec(spec)
spec.loader.exec_module(u)


class UpgradeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.top = Path(tmp.name) / 'Existing Folder'
        self.old = self.top / 'Country-Box'
        self.data = self.top / 'Country-Box-data'
        self.new = Path(tmp.name) / 'Extracted Update' / 'Country-Box'
        self.copy = Path(tmp.name) / 'My Game Copy'
        self.copy.mkdir()
        self.old_exe = self.put(self.old, 'country-box-launcher.exe', b'old executable')
        self.put(self.old, 'portable.flag', b'')
        self.put(self.old, 'leftover.dll', b'old runtime')
        for name in ('country-box-launcher.exe', 'portable.flag', 'prep/lifter.id', 'Notices/README.md',
                     'SDL3.dll', '1-Setup-Windows.cmd', '2-Codec-von-Cisco.cmd', 'Codec-von-Cisco.py',
                     'setup-windows.py', 'windows-dependencies.json', 'START-WINDOWS.txt',
                     '3-Update-From-1.0.9.cmd', 'upgrade-windows.py', 'toolchain/python/python.exe',
                     'toolchain/llvm/bin/clang.exe', 'toolchain/deps-mingw/bin/SDL3.dll',
                     'toolchain/deps-mingw/bin/ninja.exe'):
            self.put(self.new, name, b'new package')
        for game in ('dkcrhd', 'dkctf'):
            self.put(self.data, f'games/{game}/profile/nested/save.bin', game.encode())
            self.put(self.data, f'games/{game}/country-box.exe', b'old game')
            self.put(self.data, f'games/{game}/vulkan-1.dll', b'old loader')
            self.put(self.data, f'games/{game}/mp4.ini', b'# settings\n')
        self.put(self.data, 'gen/stale', b'rebuild me')
        self.put(self.data, 'library.ini', f'[dkcrhd]\ncopy = {self.copy}\ncopy_manifest = old-manifest\n'
                 f'build = {self.data / "games/dkcrhd"}\n[dkctf]\ncopy = {self.copy}\n'.encode())
        self.original_data = self.files(self.data)
        self.original_app = self.files(self.old)
        auth = patch.object(u, 'OLD_LAUNCHERS', {hashlib.sha256(self.old_exe.read_bytes()).hexdigest()})
        auth.start()
        self.addCleanup(auth.stop)

    @staticmethod
    def put(root, rel, content):
        file = root / rel
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(content)
        return file

    @staticmethod
    def files(root):
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file()}

    def assert_original(self):
        self.assertEqual(self.original_app, self.files(self.old))
        self.assertEqual(self.original_data, self.files(self.data))

    def test_backup_and_clean_rebuild_with_same_paths_and_saves(self):
        backup = u.upgrade(self.new, self.old)
        self.assertEqual(self.original_app, self.files(backup / self.old.name))
        self.assertEqual(self.original_data, self.files(backup / self.data.name))
        self.assertFalse((self.old / 'leftover.dll').exists())
        self.assertFalse((self.data / 'gen').exists())
        self.assertEqual(self.old_exe.read_bytes(), b'new package')
        for game in ('dkcrhd', 'dkctf'):
            actual = self.files(self.data / 'games' / game)
            self.assertEqual(actual, {'profile/nested/save.bin': game.encode(), 'mp4.ini': b'# settings\n'})
        self.assertEqual((self.data / 'library.ini').read_bytes(),
                         f'[dkcrhd]\ncopy = {self.copy}\n\n[dkctf]\ncopy = {self.copy}\n'.encode())

    def test_rejects_unrecognized_old_version_without_writes(self):
        with patch.object(u, 'OLD_LAUNCHERS', set()):
            with self.assertRaisesRegex(ValueError, '1.0.9'):
                u.upgrade(self.new, self.old)
        self.assert_original()
        self.assertEqual({p.name for p in self.top.iterdir()}, {self.old.name, self.data.name})

    def test_refuses_custom_library_and_external_build(self):
        marker = self.put(self.data, 'library-location', b'other')
        with self.assertRaisesRegex(ValueError, 'library'):
            u.upgrade(self.new, self.old)
        marker.unlink()
        ini = self.data / 'library.ini'
        ini.write_bytes(b'[dkcrhd]\nbuild = ' + str(self.copy).encode())
        with self.assertRaisesRegex(ValueError, 'build'):
            u.upgrade(self.new, self.old)
        self.assertEqual(ini.read_bytes(), b'[dkcrhd]\nbuild = ' + str(self.copy).encode())

    def test_refuses_game_copy_inside_moved_tree(self):
        nested = self.data / 'my-game-copy'
        nested.mkdir()
        ini = self.data / 'library.ini'
        ini.write_bytes(b'[dkcrhd]\ncopy = ' + str(nested).encode())
        with self.assertRaisesRegex(ValueError, 'game copy'):
            u.upgrade(self.new, self.old)
        self.assertTrue(nested.is_dir())

    def test_refuses_reference_through_a_link_in_a_moved_tree(self):
        nested = self.data / 'alias-to-game-copy'
        nested.symlink_to(self.copy, target_is_directory=True)
        ini = self.data / 'library.ini'
        ini.write_bytes(b'[dkcrhd]\ncopy = ' + str(nested).encode())
        with self.assertRaisesRegex(ValueError, 'game copy'):
            u.upgrade(self.new, self.old)
        self.assertTrue(nested.is_symlink())

    def test_refuses_outer_link_that_hops_through_a_moved_tree(self):
        nested = self.data / 'alias-to-game-copy'
        nested.symlink_to(self.copy, target_is_directory=True)
        outer = self.top / 'apparently-external-copy'
        outer.symlink_to(nested, target_is_directory=True)
        ini = self.data / 'library.ini'
        ini.write_bytes(b'[dkcrhd]\ncopy = ' + str(outer).encode())
        with self.assertRaisesRegex(ValueError, 'game copy'):
            u.upgrade(self.new, self.old)
        self.assertEqual(outer.resolve(), self.copy)

    def test_detects_newer_save_after_staging_and_keeps_it_active(self):
        save = self.data / 'games/dkcrhd/profile/nested/save.bin'
        real = u.checked_tree

        def copy_then_write(src, dst):
            real(src, dst)
            if src == save.parents[1]:
                save.write_bytes(b'newer save')

        with patch.object(u, 'checked_tree', side_effect=copy_then_write):
            with self.assertRaisesRegex(ValueError, 'saves or settings changed'):
                u.upgrade(self.new, self.old)
        self.assertEqual(self.original_app, self.files(self.old))
        self.assertEqual(save.read_bytes(), b'newer save')
        self.assertFalse((self.top / '.country-box-upgrade.lock').exists())

    def test_refuses_to_change_while_a_game_is_running(self):
        with patch.object(u, 'check_idle', side_effect=ValueError('Country-Box is running')):
            with self.assertRaisesRegex(ValueError, 'running'):
                u.upgrade(self.new, self.old)
        self.assert_original()

    def test_each_failed_rename_rolls_back_without_original_changes(self):
        real = u.move
        for failed in range(1, 5):
            with self.subTest(failed=failed):
                calls = 0

                def fail_once(src, dest):
                    nonlocal calls
                    calls += 1
                    if calls == failed:
                        raise OSError('injected rename refusal')
                    real(src, dest)

                with patch.object(u, 'move', side_effect=fail_once):
                    with self.assertRaisesRegex(OSError, 'injected rename refusal'):
                        u.upgrade(self.new, self.old)
                self.assert_original()

    def test_interrupt_immediately_after_each_rename_rolls_back(self):
        real = u.move
        for interrupted in range(1, 5):
            with self.subTest(interrupted=interrupted):
                calls = 0

                def interrupt_once(src, dest):
                    nonlocal calls
                    calls += 1
                    real(src, dest)
                    if calls == interrupted:
                        raise KeyboardInterrupt

                with patch.object(u, 'move', side_effect=interrupt_once):
                    with self.assertRaises(KeyboardInterrupt):
                        u.upgrade(self.new, self.old)
                self.assert_original()
                self.assertFalse((self.top / '.country-box-upgrade.lock').exists())

    def test_incomplete_rollback_keeps_lock_and_per_folder_recovery_guide(self):
        real = u.move
        calls = 0

        def fail_moves(src, dest):
            nonlocal calls
            calls += 1
            if calls >= 2:
                raise OSError('injected loss of permission')
            return real(src, dest)

        with patch.object(u, 'move', side_effect=fail_moves):
            with self.assertRaisesRegex(RuntimeError, 'RESTORE.txt'):
                u.upgrade(self.new, self.old)
        lock = self.top / '.country-box-upgrade.lock'
        self.assertTrue(lock.is_dir())
        backup, = self.top.glob('Country-Box-1.0.9-backup-*')
        self.assertEqual(self.original_app, self.files(backup / self.old.name))
        self.assertEqual(self.original_data, self.files(self.data))
        self.assertIn('If that folder is NOT in the backup, leave its live copy alone.',
                      (backup / 'RESTORE.txt').read_text(encoding='utf-8'))

    def test_killed_child_leaves_backup_location_and_data_in_place(self):
        code = '''
import os, runpy, sys
from pathlib import Path
m = runpy.run_path(sys.argv[1])
u = m['upgrade']
u.__globals__['OLD_LAUNCHERS'] = {sys.argv[4]}
orig = m['move']
def rename_and_die(src, dst):
    orig(src, dst)
    os._exit(73)
u.__globals__['move'] = rename_and_die
u(Path(sys.argv[2]), Path(sys.argv[3]))
'''
        result = subprocess.run([sys.executable, '-B', '-c', code, str(SCRIPT), str(self.new),
                                 str(self.old), next(iter(u.OLD_LAUNCHERS))], capture_output=True)
        self.assertEqual(result.returncode, 73, result.stderr)
        locator = self.top / '.country-box-upgrade.lock' / 'backup.txt'
        backup = Path(locator.read_text(encoding='utf-8').strip())
        self.assertFalse(self.old.exists())
        self.assertFalse((backup / self.data.name).exists())
        self.assertEqual(self.original_app, self.files(backup / self.old.name))
        self.assertEqual(self.original_data, self.files(self.data))
        self.assertIn('If that folder is NOT in the backup, leave its live copy alone.',
                      (backup / 'RESTORE.txt').read_text(encoding='utf-8'))

    def test_recreated_live_data_keeps_lock_and_does_not_restore_launcher(self):
        real = u.move

        def move_then_recreate(src, dst):
            real(src, dst)
            if src == self.data:
                self.put(self.data, 'different.txt', b'not the original data')

        with patch.object(u, 'move', side_effect=move_then_recreate):
            with self.assertRaisesRegex(RuntimeError, 'RESTORE.txt'):
                u.upgrade(self.new, self.old)
        loc = self.top / '.country-box-upgrade.lock' / 'backup.txt'
        backup = Path(loc.read_text(encoding='utf-8').strip())
        self.assertEqual(self.original_data, self.files(backup / self.data.name))
        self.assertEqual(self.original_app, self.files(backup / self.old.name))
        self.assertEqual(self.files(self.data), {'different.txt': b'not the original data'})
        self.assertFalse(self.old.exists())

    def test_failed_launcher_rollback_never_switches_live_data(self):
        real = u.move

        def fail_after_activation(src, dest):
            if src == self.old and dest.name == 'app':
                raise PermissionError('activated launcher cannot be moved')
            real(src, dest)
            if src.name == 'app' and dest == self.old:
                raise KeyboardInterrupt

        with patch.object(u, 'move', side_effect=fail_after_activation):
            with self.assertRaisesRegex(u.RecoveryRequired, 'RESTORE.txt'):
                u.upgrade(self.new, self.old)
        loc = self.top / '.country-box-upgrade.lock' / 'backup.txt'
        backup = Path(loc.read_text(encoding='utf-8').strip())
        self.assertEqual(self.original_app, self.files(backup / self.old.name))
        self.assertEqual(self.original_data, self.files(backup / self.data.name))
        self.assertEqual(self.old_exe.read_bytes(), b'new package')
        self.assertFalse((self.data / 'gen/stale').exists())
        self.assertEqual((self.data / 'games/dkcrhd/profile/nested/save.bin').read_bytes(), b'dkcrhd')

    def test_original_data_identity_is_captured_before_staging(self):
        real = u.checked_tree
        displaced = self.data.with_name('Displaced originals')
        save = self.data / 'games/dkctf/profile/nested/save.bin'

        def swap_after_copy(src, dst):
            real(src, dst)
            if src == save.parents[1]:
                self.data.rename(displaced)
                self.put(self.data, 'different.txt', b'not the original data')
                self.put(self.data, 'library.ini', (displaced / 'library.ini').read_bytes())

        with patch.object(u, 'checked_tree', side_effect=swap_after_copy), patch.object(u, 'move', wraps=u.move) as move:
            with self.assertRaises((ValueError, u.RecoveryRequired)):
                u.upgrade(self.new, self.old)
            move.assert_not_called()
        self.assertEqual(self.original_data, self.files(displaced))
        self.assertEqual(self.original_app, self.files(self.old))
        self.assertEqual((self.data / 'different.txt').read_bytes(), b'not the original data')

    def test_interruption_without_confirmed_rollback_keeps_pointer(self):
        def interrupted_transaction(steps, *_args):
            u.move(*steps[0])
            raise KeyboardInterrupt

        with patch.object(u, 'install_moves', side_effect=interrupted_transaction):
            with self.assertRaises((KeyboardInterrupt, u.RecoveryRequired)):
                u.upgrade(self.new, self.old)
        loc = self.top / '.country-box-upgrade.lock' / 'backup.txt'
        backup = Path(loc.read_text(encoding='utf-8').strip())
        self.assertEqual(self.original_app, self.files(backup / self.old.name))
        self.assertEqual(self.original_data, self.files(self.data))
        self.assertFalse(self.old.exists())

    def test_unsupported_filesystem_is_refused_before_any_move(self):
        with patch.object(u, 'supports_directory_ids', return_value=False, create=True), patch.object(u, 'move', wraps=u.move) as move:
            with self.assertRaisesRegex(ValueError, 'NTFS'):
                u.upgrade(self.new, self.old)
            move.assert_not_called()
        self.assert_original()
        self.assertEqual({p.name for p in self.top.iterdir()}, {self.old.name, self.data.name})

    def test_raw_reparse_attributes_are_checked_before_stat(self):
        original = Path.lstat

        def followed(path):
            if path == self.copy:
                self.fail('lstat must not open a path with an unrecognized reparse tag')
            return original(path)

        with (patch.object(u, 'windows_file_attributes', side_effect=lambda p: 0x400 if p == self.copy else 0, create=True),
              patch.object(Path, 'lstat', followed)):
            with self.assertRaisesRegex(ValueError, 'game copy'):
                u.upgrade(self.new, self.old)
        self.assert_original()

    def test_only_known_codec_can_be_taken_from_previous_install(self):
        rel = 'toolchain/deps-mingw/bin/openh264.dll'
        self.put(self.old, rel, b'known codec')
        with patch.object(u, 'CODEC_SHA256', hashlib.sha256(b'known codec').hexdigest()):
            u.upgrade(self.new, self.old)
        self.assertEqual((self.old / rel).read_bytes(), b'known codec')

    def test_existing_upgrade_lock_is_not_removed(self):
        lock = self.top / '.country-box-upgrade.lock'
        lock.mkdir()
        with self.assertRaises(FileExistsError):
            u.upgrade(self.new, self.old)
        self.assert_original()
        self.assertTrue(lock.is_dir())


if __name__ == '__main__':
    unittest.main()
