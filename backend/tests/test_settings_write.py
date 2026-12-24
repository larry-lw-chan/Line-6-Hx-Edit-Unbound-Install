"""Concurrent settings updates must preserve every key and leave valid JSON."""
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest import mock

import nam_catalog


class SettingsWriteTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name, 'HX Edit NAM', 'settings.json')
        patcher = mock.patch.object(nam_catalog, 'SETTINGS', self.path)
        patcher.start()
        self.addCleanup(patcher.stop)
        reader = mock.patch.object(nam_catalog, 'load_settings', self.read)
        reader.start()
        self.addCleanup(reader.stop)
        self.addCleanup(self.folder.cleanup)

    def read(self):
        try:
            return json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return {}

    def test_saves_from_many_threads_keep_every_key(self):
        nam_catalog.save_setting('layout', 'stage')
        start = threading.Barrier(8)

        def save(number):
            start.wait()
            for value in range(25):
                nam_catalog.save_setting(f'key{number}', value)

        threads = [threading.Thread(target=save, args=(number,)) for number in range(8)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        settings = json.loads(self.path.read_text(encoding='utf-8'))
        self.assertEqual(settings, {'layout': 'stage', **{f'key{number}': 24 for number in range(8)}})
        self.assertEqual([path.name for path in self.path.parent.iterdir()], ['settings.json'])

    def test_overlapping_reads_do_not_lose_each_others_keys(self):
        read = self.read
        start = threading.Barrier(2)

        def slow_read():
            settings = read()
            time.sleep(0.05)
            return settings

        def save(key):
            start.wait()
            nam_catalog.save_setting(key, True)

        with mock.patch.object(nam_catalog, 'load_settings', slow_read):
            threads = [threading.Thread(target=save, args=(key,)) for key in ('floorLiveJson', 'layout')]
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join()
        self.assertEqual(self.read(), {'floorLiveJson': True, 'layout': True})

    def test_failed_write_leaves_the_previous_file_intact(self):
        nam_catalog.save_setting('layout', 'stage')
        before = self.path.read_bytes()
        with mock.patch.object(nam_catalog.os, 'replace', side_effect=OSError('disk full')):
            with self.assertRaises(OSError):
                nam_catalog.save_setting('floorLiveJson', 'new-path')
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual([path.name for path in self.path.parent.iterdir()], ['settings.json'])

    def test_gear_choice_uses_the_same_atomic_write(self):
        nam_catalog.save_setting('layout', 'stage')
        self.assertTrue(nam_catalog.save_gear_choice('helix-3d'))
        settings = self.read()
        self.assertEqual(settings['layout'], 'stage')
        self.assertEqual(settings[nam_catalog.GEAR_CHOICE_KEY], 'helix-3d')


if __name__ == '__main__':
    unittest.main()