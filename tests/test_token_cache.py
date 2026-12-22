from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import Mock, patch

from token_cache import TokenCache


class TokenCacheTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / '.cache'

        class Cache(TokenCache):
            SKETCHFAB_CACHE_FILE = self.path

        self.cache = Cache

    @unittest.skipUnless(os.name == 'posix' and hasattr(os, 'fchmod'), 'POSIX file modes')
    def test_new_and_legacy_files_use_owner_only_permissions(self):
        self.cache.save_key('api_token', 'synthetic')
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)
        self.path.chmod(0o644)
        self.assertEqual(self.cache.get_key('api_token'), 'synthetic')
        self.assertEqual(stat.S_IMODE(self.path.stat().st_mode), 0o600)

    def test_windows_cache_restore_and_save_skip_posix_permission_change(self):
        self.path.write_text('{"api_token": "previous"}')
        self.path.chmod(0o644)
        windows_os = Mock(wraps=os, O_NOFOLLOW=0, O_RDONLY=os.O_RDONLY)
        windows_os.name = 'nt'
        windows_os.fchmod = Mock(side_effect=PermissionError(13, 'Access is denied'))
        with patch('token_cache.os', windows_os):
            self.assertEqual(self.cache.get_key('api_token'), 'previous')
            self.cache.save_key('api_token', 'replacement')
            self.assertEqual(self.cache.get_key('api_token'), 'replacement')
            windows_os.fchmod.assert_not_called()

    def test_manual_save_recovers_from_invalid_json_or_non_object_cache(self):
        for raw in ('bad json', 'null', '[]'):
            with self.subTest(raw=raw):
                self.path.write_text(raw)
                with self.assertRaises(ValueError):
                    self.cache.read()
                self.cache.save_key('api_token', 'synthetic')
                self.assertEqual(json.loads(self.path.read_text()), {'api_token': 'synthetic'})

    def test_save_creates_missing_cache_directory(self):
        self.cache.SKETCHFAB_CACHE_FILE = self.path.parent / 'sketchfab_cache' / '.cache'
        self.cache.save_key('api_token', 'synthetic')
        self.assertEqual(self.cache.get_key('api_token'), 'synthetic')

    def test_save_replaces_symlink_without_modifying_target(self):
        target = self.path.with_name('target.json')
        for target_exists in (True, False):
            with self.subTest(target_exists=target_exists):
                if target_exists:
                    target.write_text('{"api_token": "previous"}')
                try:
                    self.path.symlink_to(target)
                except OSError as error:
                    self.skipTest(f'Symlinks unavailable: {error}')
                with self.assertRaises(OSError):
                    self.cache.read()
                self.cache.save_key('api_token', 'synthetic')
                self.assertFalse(self.path.is_symlink())
                self.assertEqual(self.cache.get_key('api_token'), 'synthetic')
                self.path.unlink()
                if target_exists:
                    self.assertEqual(json.loads(target.read_text()), {'api_token': 'previous'})
                    target.unlink()
                else:
                    self.assertFalse(target.exists())

    def test_unavailable_cache_path_cannot_be_written(self):
        self.cache.SKETCHFAB_CACHE_FILE = None
        self.assertEqual(self.cache.read(), {})
        with self.assertRaises(OSError):
            self.cache.save_key('api_token', 'synthetic')

    def test_failed_replacement_leaves_original_and_removes_temporary_file(self):
        self.cache.save_key('api_token', 'original')
        error = PermissionError(13, 'Sensitive exception message', self.path)
        error.winerror = 5
        output = io.StringIO()
        with patch('token_cache.os.replace', side_effect=error), redirect_stdout(output):
            with self.assertRaises(PermissionError):
                self.cache.save_key('api_token', 'replacement')
        self.assertEqual(output.getvalue(), '[Sketchfab] Replace token cache failed: PermissionError errno=13 winerror=5\n')
        self.assertEqual(self.cache.get_key('api_token'), 'original')
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])

    def test_invalid_cache_logs_the_read_failure_without_its_contents(self):
        self.path.write_text('invalid cache containing a synthetic token')
        output = io.StringIO()
        with redirect_stdout(output), self.assertRaises(ValueError):
            self.cache.read()
        self.assertEqual(output.getvalue(), '[Sketchfab] Read token cache failed: JSONDecodeError\n')

    def test_logout_clears_credential_fields(self):
        self.cache.write({'api_token': 'synthetic', 'access_token': 'legacy', 'username': 'test', 'other': 1})
        self.cache.delete_keys('api_token', 'access_token', 'username')
        self.assertEqual(self.cache.read(), {'other': 1})
