"""Exercise manual caption handover through the real importer, without live data."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

import caption_rewriters

ROOT = Path(__file__).resolve().parent
KIND = "map-of-the-day" if ROOT.name == "map_of_the_day" else "postcard-of-the-day"


class CaptionEditsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        for name in ("apply_decisions.py", "review_caption_edits.py"):
            shutil.copy(ROOT / name, self.root / name)
        self.source = "Europe in 1815. Published 1900"
        self.previous = {"was": self.source, "title": "Europe in 1815, 1900", "note": "An earlier rewrite"}
        (self.root / "pool.json").write_text(json.dumps({"entries": [{"id": "one", "t": self.source, "y": 1900}]}))
        self.curation = {"vetoed": [], "starred": [], "untranslate": ["one"], "reviewed_to": "2026-12-01"}
        (self.root / "curation.json").write_text(json.dumps(self.curation))
        self.write_corrections({"one": self.previous, "other": {"title": "Keep this"}})

    def write_corrections(self, value):
        (self.root / "corrections.json").write_text(json.dumps(value))

    def edit(self, **kw):
        return dict(id="one", was=self.source, title="Europe in 1815", previous=self.previous, **kw)

    def run_import(self, edits, **kw):
        block = dict(queue=KIND, captions=edits, **kw)
        return subprocess.run([sys.executable, "apply_decisions.py"], cwd=self.root,
                              input=json.dumps(block), text=True, capture_output=True)

    def test_owner_can_replace_an_already_rewritten_caption_and_replay_it(self):
        edit = self.edit()
        self.assertEqual(self.run_import([edit], starred=["one"]).returncode, 0)
        saved = json.loads((self.root / "corrections.json").read_text())
        self.assertEqual(saved["one"]["title"], "Europe in 1815")
        self.assertEqual(saved["one"]["was"], self.source)
        self.assertEqual(saved["other"], {"title": "Keep this"})
        self.assertEqual(self.run_import([edit]).returncode, 0)
        self.assertEqual(json.loads((self.root / "corrections.json").read_text()), saved)

    def test_can_write_first_correction_without_a_text_flag(self):
        self.write_corrections({})
        edit = dict(self.edit(), previous=None)
        self.assertEqual(self.run_import([edit]).returncode, 0)

    def test_invalid_or_stale_caption_refuses_all_decisions_before_writing(self):
        for edit in (dict(self.edit(), was="old source"), dict(self.edit(), previous=None),
                     dict(self.edit(), id="missing"), dict(self.edit(), title=""),
                     dict(self.edit(), title="x" * 121), dict(self.edit(), title="<script>"),
                     dict(self.edit(), title="two\nlines"), dict(self.edit(), previous="wrong")):
            before = {name: (self.root / name).read_bytes() for name in ("curation.json", "corrections.json")}
            result = self.run_import([edit], vetoed=["one"])
            self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
            for name, value in before.items():
                self.assertEqual((self.root / name).read_bytes(), value)

    def test_changed_source_or_newer_rewrite_cannot_be_overwritten(self):
        newer = dict(self.previous, title="A newer human caption")
        self.write_corrections({"one": newer})
        result = self.run_import([self.edit()])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("newer rewrite", result.stderr)
        self.assertEqual(json.loads((self.root / "corrections.json").read_text())["one"], newer)

    def test_whole_batch_is_validated_and_duplicate_ids_rejected(self):
        for edits in ([self.edit(), dict(self.edit(), id="missing")], [self.edit(), self.edit()], {}, None):
            before = (self.root / "corrections.json").read_bytes()
            self.assertNotEqual(self.run_import(edits).returncode, 0)
            self.assertEqual((self.root / "corrections.json").read_bytes(), before)

    def test_exact_display_date_ranges_and_postmarks_are_distinguished(self):
        self.assertEqual(caption_rewriters.display_date({"y": 1900}), "1900")
        self.assertEqual(caption_rewriters.display_date({"y": 1890, "y2": 1900}), "1890–1900")
        self.assertEqual(caption_rewriters.display_date({"y": 1900, "pm": "1905-04-03"}), "Posted 1905-04-03")


if __name__ == "__main__":
    unittest.main()
