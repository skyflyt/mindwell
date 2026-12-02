import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from mindwell import scaffold
from mindwell.fsio import atomic_write_bytes


class BackupIntegrityTests(unittest.TestCase):
    def test_preflight_detects_modified_missing_or_unlisted_files_before_writing(self):
        for fault in ("modify", "remove", "extra", "manifest", "valid", "legacy"):
            with self.subTest(fault=fault), tempfile.TemporaryDirectory() as tmp:
                vault = Path(tmp) / "vault"
                vault.mkdir()
                with patch.dict(os.environ, {"MINDWELL_BACKUPS": str(Path(tmp) / "backups")}):
                    for name in ("a", "b"):
                        (vault / name).write_bytes(b"\x00\xff\r\n")
                    backup = scaffold._backup_vault(vault, ["a", "b"])
                    for name in ("a", "b"):
                        (vault / name).write_bytes(b"user edit")
                    if fault == "modify":
                        (backup / "b").write_bytes(b"bad")
                    elif fault == "remove":
                        (backup / "b").unlink()
                    elif fault == "extra":
                        (backup / "c").touch()
                    elif fault in ("manifest", "legacy"):
                        (backup / ".manifest.json").unlink()
                        if fault == "legacy":
                            backup.rename(backup.with_name("20200101T000000Z"))
                    result = scaffold.restore_backup(vault, apply=True)
                    valid = fault in ("valid", "legacy")
                    self.assertEqual(valid, result["applied"])
                    if valid:
                        self.assertEqual("verified" if fault == "valid" else "legacy_unverified", result["integrity"])
                    else:
                        self.assertEqual("backup_preflight_failed", result["error"])
                        self.assertEqual(1, len(scaffold.list_backups(vault)))
                    for name in ("a", "b"):
                        self.assertEqual(b"\x00\xff\r\n" if valid else b"user edit", (vault / name).read_bytes())

    def test_restore_in_same_second_preserves_both_backup_generations(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'MINDWELL_CACHE': str(Path(tmp) / 'cache')}):
            vault = Path(tmp) / 'vault'
            vault.mkdir()
            note = vault / 'MEMORY.md'
            note.write_bytes(b'original\r\n')
            with patch.object(scaffold, 'datetime') as clock:
                clock.now.return_value.strftime.return_value = '20240101T010101Z'
                original = scaffold._backup_vault(vault, ['MEMORY.md'])
                note.write_bytes(b'new version\r\n')
                result = scaffold.restore_backup(vault, apply=True)
            self.assertTrue(result['applied'])
            self.assertEqual(b'original\r\n', note.read_bytes())
            self.assertEqual(b'original\r\n', (original / 'MEMORY.md').read_bytes())
            undo = Path(result['pre_restore_backup'])
            self.assertNotEqual(original, undo)
            self.assertEqual(b'new version\r\n', (undo / 'MEMORY.md').read_bytes())
            self.assertEqual(undo.name, scaffold.list_backups(vault)[0]['stamp'])

    def test_failed_backup_is_not_offered_as_a_restore_point(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {'MINDWELL_CACHE': str(Path(tmp) / 'cache')}):
            vault = Path(tmp) / 'vault'
            vault.mkdir()
            (vault / 'MEMORY.md').write_bytes(b'original')
            with patch.object(scaffold, 'atomic_write_bytes', side_effect=OSError('fictional disk full')):
                with self.assertRaises(OSError):
                    scaffold._backup_vault(vault, ['MEMORY.md'])
            self.assertEqual([], scaffold.list_backups(vault))
            self.assertEqual(b'original', (vault / 'MEMORY.md').read_bytes())

    def test_failed_binary_replace_preserves_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'binary.dat'
            path.write_bytes(b'\xff\x00original')
            with patch('mindwell.fsio.os.replace', side_effect=OSError('fictional failure')):
                with self.assertRaises(OSError):
                    atomic_write_bytes(path, b'new bytes')
            self.assertEqual(b'\xff\x00original', path.read_bytes())
