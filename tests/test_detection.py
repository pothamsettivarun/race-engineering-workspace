"""Local recording discovery and change detection without a simulator."""
import os
from pathlib import Path
import shutil
import struct
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from recordings import file_version, inspect_candidate, retain
import server
from test_workspace import make_log


class DetectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root/'run.ibt'
        make_log(self.path)
        roots = patch.object(server, 'telemetry_dirs', return_value=[self.root])
        roots.start()
        self.addCleanup(roots.stop)

    def age(self):
        then = time.time()-15
        os.utime(self.path, (then, then))

    def test_only_finalized_header_becomes_ready(self):
        now = time.time()
        os.utime(self.path, (now, now))
        self.assertEqual(server.local_files()[0]['status'], 'recent')
        self.age()
        row, = server.local_files()
        self.assertEqual(row['status'], 'ready')
        self.assertEqual(server.resolve_local(row['token']), self.path)
        raw = bytearray(self.path.read_bytes())
        struct.pack_into('<i', raw, 140, 0)
        self.path.write_bytes(raw)
        self.age()
        self.assertEqual(server.local_files()[0]['status'], 'incomplete')
        with self.assertRaisesRegex(ValueError, 'changed or moved'):
            server.resolve_local(row['token'])
        struct.pack_into('<i', raw, 140, 362)
        self.path.write_bytes(raw)
        self.age()
        self.assertEqual(server.local_files()[0]['status'], 'incomplete')

    def test_in_place_header_edit_with_identical_metadata(self):
        self.age()
        info = self.path.stat()
        row, = server.local_files()
        raw = bytearray(self.path.read_bytes())
        for declared, expected in [(0, 'incomplete'), (360, 'ready')]:
            struct.pack_into('<i', raw, 140, declared)
            self.path.write_bytes(raw)
            os.utime(self.path, ns=(info.st_atime_ns, info.st_mtime_ns))
            changed, = server.local_files()
            self.assertEqual(changed['status'], expected)
            self.assertNotEqual(row['token'], changed['token'])
            with self.assertRaisesRegex(ValueError, 'changed or moved'):
                server.resolve_local(row['token'])

    def test_placeholder_flags_skip_even_opening_the_header(self):
        for flag in [0x1000, 0x40000, 0x400000]:
            attrs = {'st_file_attributes': flag}
            info = self.path.stat()
            for field in ('st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_mtime'):
                attrs[field] = getattr(info, field)
            with patch.object(Path, 'open', side_effect=AssertionError('Placeholder opened')):
                self.assertEqual(inspect_candidate(self.path, SimpleNamespace(**attrs), time.time())[1], 'online')

    def test_same_size_replacement_and_change_during_copy(self):
        self.age()
        original = file_version(self.path, self.path.stat())
        make_log(self.path, arb=5)
        data = self.root/'data'
        with self.assertRaisesRegex(ValueError, 'changed'):
            retain(data, self.path, expected_version=original)
        version = file_version(self.path, self.path.stat())
        copy = shutil.copyfile
        def growing(path, target):
            copy(path, target)
            with path.open('ab') as stream:
                stream.write(b'x')
        with patch.object(shutil, 'copyfile', side_effect=growing):
            with self.assertRaisesRegex(ValueError, 'during import'):
                retain(data, self.path, expected_version=version)
        self.assertFalse(list((data/'recordings').iterdir()))

    def test_bound_the_scan_before_reading_headers(self):
        (self.root/'folder.ibt').mkdir()
        for i in range(103):
            path = self.root/f'{i}.ibt'
            path.touch()
            os.utime(path, (1000+i, 1000+i))
        rows = server.local_files()
        self.assertEqual(len(rows), 100)
        self.assertEqual(rows[0]['name'], 'run.ibt')
        self.assertEqual(rows[-1]['name'], '4.ibt')
        self.assertNotIn('folder.ibt', [r['name'] for r in rows])
