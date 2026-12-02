"""Corrections can update a published title without changing its card."""
import unittest
from datetime import date
from unittest.mock import patch

import daily


class CarriedCaptionsTest(unittest.TestCase):
    def setUp(self):
        self.entry = {"id": "one", "t": "Source caption", "te": "Old translation"}
        self.row = ["https://example.invalid/card.jpg", "Old translation", "1900", "A place"]

    def carried(self, correction, refresh=True, entries=None, row=None):
        entries = [self.entry] if entries is None else entries
        standing = self.row if row is None else row
        with patch.object(daily, "image_url", return_value=self.row[0]), \
                patch.object(daily, "vetoed", return_value=set()), \
                patch.object(daily, "corrections", return_value=correction), \
                patch.object(daily, "pick") as picker:
            result = daily.picks_for_day(entries, ["cell"], date(2026, 11, 30),
                                         {"cell": standing}, False,
                                         refresh_captions=refresh)
            picker.assert_not_called()
            return result

    def test_matching_correction_refreshes_only_the_title(self):
        before = self.row.copy()
        picks, count, probed, missed = self.carried({
            "one": {"was": "Source caption", "title": "A corrected headline"}})
        self.assertEqual(picks["cell"], [before[0], "A corrected headline", *before[2:]])
        self.assertEqual((count, probed, missed), (1, 0, 0))
        self.assertEqual(self.row, before)
        self.assertEqual(self.entry["te"], "Old translation")

    def test_missing_correction_leaves_the_row_alone(self):
        picks, _, _, _ = self.carried({})
        self.assertEqual(picks["cell"], self.row)

    def test_stale_correction_refreshes_caption_to_current_catalogue_text(self):
        picks, count, _, _ = self.carried({
            "one": {"was": "A different source", "title": "Wrong answer"}})
        self.assertEqual(picks["cell"], [self.row[0], "Source caption", *self.row[2:]])
        self.assertEqual(count, 1)
        self.assertEqual(self.row[1], "Old translation")

    def test_card_no_longer_in_pool_keeps_its_published_caption(self):
        picks, count, _, _ = self.carried({}, entries=[])
        self.assertEqual(picks["cell"], self.row)
        self.assertEqual(count, 1)

    def test_source_language_feed_opts_out_of_english_refresh(self):
        picks, _, _, _ = self.carried({
            "one": {"was": "Source caption", "title": "English correction"}}, refresh=False)
        self.assertEqual(picks["cell"], self.row)


if __name__ == "__main__":
    unittest.main()
