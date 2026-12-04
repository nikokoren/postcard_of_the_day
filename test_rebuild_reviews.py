"""Exercise decision/caption changes through manifests into embedded page data."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent


def embedded(path):
    match = re.search(r'<script id="data" type="application/json">(.*?)</script>',
                      path.read_text(), re.S)
    return json.loads(match.group(1))


class RebuildReviewsTest(unittest.TestCase):
    def test_saved_votes_and_corrections_reach_both_snapshots_and_html(self):
        is_map = "def maps_for(" in (ROOT / "daily.py").read_text()
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            for pattern in ("*.py", "*.html", "*.js", "words_en.txt.gz"):
                for path in ROOT.glob(pattern):
                    shutil.copy(path, tmp / path.name)
            entries = []
            for n in range(20):
                entry = {"id": f"fixture-{n}", "t": f"Source caption {n}",
                         "y": 1900, "w": 1600, "h": 1000, "h_px": 1000,
                         "g": ["exploration"], "p": "France", "c": "France",
                         "cn": "France", "ct": "Europe", "o": "landscape",
                         "k": "iiif", "s": f"service:gmd:fixture{n}",
                         "b": f"https://example.invalid/iiif/fixture{n}"}
                entries.append(entry)
            (tmp / "pool.json").write_text(json.dumps({
                "maps" if is_map else "entries": entries, "count": len(entries)}))
            for filename in ("curation.json", "corrections.json", "translations.json",
                             "quality.json", "loc_iiif.json"):
                (tmp / filename).write_text("{}")
            # Catch even an attempted request that the application swallows.
            # Also prove this offline path needs no optional image libraries.
            (tmp / "sitecustomize.py").write_text('''
import builtins, pathlib, socket
def blocked(*args, **kwargs):
    pathlib.Path("network-attempted").touch()
    raise AssertionError("Review refresh must be offline")
socket.socket.connect = blocked
original_import = builtins.__import__
def without_images(name, *args, **kwargs):
    if name.split(".")[0] in ("PIL", "numpy"):
        raise ImportError("Optional image libraries are not installed")
    return original_import(name, *args, **kwargs)
builtins.__import__ = without_images
''')
            env = dict(os.environ, PYTHONPATH=str(tmp))

            def rebuild():
                result = subprocess.run([sys.executable, "rebuild_reviews.py",
                                         "--date", "2026-11-30"], cwd=tmp,
                                        env=env, capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertFalse((tmp / "network-attempted").exists())

            rebuild()
            initial = json.loads((tmp / "review.json").read_text())
            self.assertGreaterEqual(len(initial["items"]), 2)
            banned, fixed = [row["id"] for row in initial["items"][:2]]
            source = next(entry["t"] for entry in entries if entry["id"] == fixed)
            (tmp / "curation.json").write_text(json.dumps({
                "vetoed": [banned], "starred": [], "untranslate": [fixed]}))
            (tmp / "corrections.json").write_text(json.dumps({fixed: {
                "was": source, "title": "A corrected headline", "note": "Editorial fix"}}))
            previous = json.loads((tmp / "corrections.json").read_text())[fixed]
            imported = subprocess.run([sys.executable, "apply_decisions.py"], cwd=tmp, env=env,
                input=json.dumps({"queue": "map-of-the-day" if is_map else "postcard-of-the-day",
                    "captions": [{"id": fixed, "was": source, "title": "Owner revised headline",
                                  "previous": previous}]}), capture_output=True, text=True)
            self.assertEqual(imported.returncode, 0, imported.stdout + imported.stderr)
            # Keep a previous measurement only when it names the same image.
            if is_map:
                thin = initial["items"][2]["id"]
                for row in initial["items"]:
                    if row["id"] == fixed:
                        row["density"] = 1234
                    elif row["id"] == thin:
                        row["density"] = 1
                (tmp / "review.json").write_text(json.dumps(initial))
            rebuild()
            manifest = json.loads((tmp / "review.json").read_text())
            rows = {row["id"]: row for row in manifest["items"]}
            self.assertNotIn(banned, rows)
            self.assertEqual(rows[fixed]["title"], "Owner revised headline")
            self.assertTrue(rows[fixed]["fixed"])
            if is_map:
                self.assertEqual(rows[fixed]["density"], 1234)
                self.assertNotIn(thin, rows)
                # A second rebuild must remember the excluded measurement.
                rebuild()
                again = json.loads((tmp / "review.json").read_text())
                self.assertNotIn(thin, {row["id"] for row in again["items"]})
            page = embedded(tmp / "docs/index.html")
            self.assertIn(banned, page["vetoed"])
            self.assertIn(fixed, page["flagged"])
            page_rows = {row["id"]: row for row in page["items"]}
            self.assertNotIn(banned, page_rows)
            self.assertEqual(page_rows[fixed]["t"], "Owner revised headline")
            self.assertEqual(page["caption_sources"][fixed]["was"], source)
            self.assertEqual(page["caption_sources"][fixed]["previous"]["title"], "Owner revised headline")
            self.assertTrue(page_rows[fixed]["fx"])
            for filename in ("curate.json", "docs/curate.html"):
                data = (json.loads((tmp / filename).read_text())
                        if filename.endswith(".json") else embedded(tmp / filename))
                self.assertNotIn(banned, {row["id"] for row in data["items"]})

    def test_failed_generator_does_not_draw_a_successful_page(self):
        with tempfile.TemporaryDirectory() as directory:
            tmp = Path(directory)
            shutil.copy(ROOT / "rebuild_reviews.py", tmp)
            (tmp / "daily.py").write_text("raise SystemExit(7)\n")
            (tmp / "review_page.py").write_text(
                'from pathlib import Path\nPath("rendered").touch()\n')
            result = subprocess.run([sys.executable, "rebuild_reviews.py"], cwd=tmp,
                                    capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((tmp / "rendered").exists())


if __name__ == "__main__":
    unittest.main()
