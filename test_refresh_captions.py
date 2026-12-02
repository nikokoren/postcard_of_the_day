"""Regressions from pool refreshes dropping or re-cataloguing reviewed items."""
import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import daily
import pending_rewrites

IS_MAP = hasattr(daily, 'maps_for')


class RefreshCaptionsTest(unittest.TestCase):
    def test_removed_item_keeps_its_correction_and_reactivates_on_return(self):
        fix = {'was': 'Source', 'title': 'Correct headline'}
        entry = {'id': 'one', 't': 'Source', 'te': fix['title']}
        with patch.object(daily, '_corrections', {'one': fix}), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(daily.correction_failures([]), [])
            self.assertIn('retained', out.getvalue())
            self.assertEqual(daily.corrected(entry), 'Correct headline')
            self.assertEqual(daily.correction_failures([entry]), [])
            self.assertEqual(daily.corrections()['one'], fix)

    def test_active_correction_failing_to_reach_feed_is_still_fatal(self):
        entry = {'id': 'one', 't': 'Source'}
        with patch.object(daily, '_corrections', {'one': {'was': 'Source', 'title': 'Right'}}):
            if IS_MAP:
                with patch.object(daily, 'title_line', return_value='Wrong'):
                    self.assertTrue(daily.correction_failures([entry]))
            else:
                self.assertTrue(daily.correction_failures([dict(entry, te='Wrong')]))

    def test_changed_source_returns_to_queue_without_deleting_old_rewrite(self):
        fix = {'was': 'Old source', 'title': 'Old rewrite'}
        entry = {'id': 'one', 't': 'New source'}
        with tempfile.TemporaryDirectory() as folder:
            paths = [Path(folder) / f for f in ('pool.json', 'corrections.json', 'flagged_text.json')]
            for path, data in zip(paths, [{'entries': [entry]}, {'one': fix}, []]):
                path.write_text(json.dumps(data))
            with patch.object(pending_rewrites, 'POOL', str(paths[0])), patch.object(pending_rewrites, 'CORRECTIONS', str(paths[1])), patch.object(pending_rewrites, 'FLAGGED', str(paths[2])):
                waiting = pending_rewrites.pending()
                self.assertEqual([x['id'] for x in waiting], ['one'])
                self.assertEqual(waiting[0]['reason'], 'catalogue changed')
                # An existing flag must not produce a duplicate queue item.
                paths[2].write_text(json.dumps([{'id': 'one', 'source': 'Old source'}] * 2))
                self.assertEqual(len(pending_rewrites.pending()), 1)
                self.assertEqual(json.loads(paths[1].read_text()), {'one': fix})
                # Reappearance with the original caption restores the old fix.
                paths[0].write_text(json.dumps({'entries': [dict(entry, t='Old source')]}))
                self.assertEqual(pending_rewrites.pending(), [])

    def test_changed_source_uses_catalogue_without_stale_or_machine_english(self):
        entry = {'id': 'one', 't': 'New source', 'o': 'landscape', 'b': 'https://example.invalid/iiif/one'}
        fix = {'was': 'Old source', 'title': 'Old rewrite'}
        with patch.object(daily, '_corrections', {'one': fix}), patch.object(daily, '_stale', set()), patch.object(daily, '_untranslated', set()), contextlib.redirect_stdout(io.StringIO()):
            if IS_MAP:
                with patch.object(daily, '_english', {'New source': {'en': 'Machine text'}}):
                    self.assertEqual(daily.title_line(entry), 'New source')
            else:
                with tempfile.TemporaryDirectory() as folder:
                    pool = Path(folder) / 'pool.json'
                    pool.write_text(json.dumps({'entries': [dict(entry, te='Embedded old English', ple='Old place', pl='Source place')]}))
                    with patch.object(daily, 'POOL_PATH', str(pool)), patch.object(daily, 'load_quality', return_value={}), patch.object(daily, 'load_translations', return_value={'New source': {'en': 'Machine text'}}):
                        entry = daily.load_pool()[0]
                        self.assertNotIn('te', entry)
                        self.assertNotIn('ple', entry)
                        self.assertEqual(daily.title_line(entry), 'New source')
            self.assertIsNone(daily.corrected(entry))
            self.assertEqual(daily.correction_failures([entry]), [])

    @unittest.skipIf(IS_MAP, 'Postcard fixed image provider')
    def test_direct_europeana_jpeg_is_both_scan_and_panel_link(self):
        entry = {'id': 'europeana:one', 'src': 'europeana', 'k': 'fixed',
                 'b': 'https://example.invalid/card.jpg'}
        with patch.object(daily, 'load_loc_iiif', return_value={}):
            self.assertEqual(daily.master_url(entry), entry['b'])
            self.assertEqual(daily.image_url(entry), entry['b'])


if __name__ == '__main__':
    unittest.main()
