"""Provider fallback, scoped result validation and publication rebasing."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import caption_rewriters as writers
import pending_rewrites


def result(item="new", was="Source caption", title="Place. A clear subject"):
    return {"corrections": [{"id": item, "was": was, "title": title,
                             "note": "Translated the subject and removed catalogue punctuation"}]}


class ResultTest(unittest.TestCase):
    def setUp(self):
        self.expected = {"new": {"was": "Source caption"}}
        self.sources = {"new": {"t": "Source caption"}}

    def accepted(self, value, baseline=None, completed=()):
        return writers.additions_for(value, baseline or {}, self.expected, self.sources, completed)

    def test_only_first_successful_validated_provider_wins(self):
        for codex_result, codex_accepted, claude_result, claude_accepted, expected in [
                ("success", "true", "success", "true", "codex"),
                ("success", "", "success", "true", "claude"),
                ("failure", "true", "success", "true", "claude"),
                ("skipped", "", "success", "true", "claude"),
                ("failure", "", "failure", "", None),
                ("success", "false", "skipped", "", None)]:
            self.assertEqual(writers.choose_provider(codex_result, codex_accepted,
                                                     claude_result, claude_accepted), expected)

    def test_valid_response_becomes_only_a_caption_entry(self):
        additions = self.accepted(result())
        self.assertEqual(set(additions), {"new"})
        self.assertEqual(set(additions["new"]), {"was", "title", "note"})

    def test_empty_prose_and_malformed_results_cannot_win(self):
        for value in [None, "A prose answer", [], {}, {"corrections": []},
                      {"corrections": "text"}, {**result(), "code": "do something"}]:
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.accepted(value)

    def test_duplicate_unrequested_or_extra_fields_reject_entire_attempt(self):
        duplicate = result(); duplicate["corrections"] *= 2
        extra = result(); extra["corrections"][0]["place"] = "Invented"
        unrelated = result(); unrelated["corrections"].append(result("unrelated")["corrections"][0])
        for value in [duplicate, extra, unrelated]:
            with self.assertRaises(ValueError):
                self.accepted(value)

    def test_source_must_match_both_snapshot_and_current_pool(self):
        with self.assertRaises(ValueError):
            self.accepted(result(was="Truncated source…"))
        self.sources["new"]["t"] = "Recatalogued caption"
        with self.assertRaises(ValueError):
            self.accepted(result())

    def test_recomposed_accent_is_the_same_source_and_keeps_catalogue_spelling(self):
        decomposed = "Map of Cho\u0304sen"
        self.expected["new"]["was"] = self.sources["new"]["t"] = decomposed
        additions = self.accepted(result(was="Map of Ch\u014dsen"))
        self.assertEqual(additions["new"]["was"], decomposed)
        with self.assertRaises(ValueError):
            self.accepted(result(was="Map of Chosen"))

    def test_existing_or_removed_cards_cannot_be_overwritten(self):
        with self.assertRaises(ValueError):
            self.accepted(result(), baseline={"new": {"title": "Human correction"}})
        self.sources.clear()
        with self.assertRaises(ValueError):
            self.accepted(result())

    def test_stale_rewrite_is_replaced_once_and_other_entries_are_preserved(self):
        baseline = {"new": {"was": "Old caption", "title": "Old answer"},
                    "keep": {"was": "Other source", "title": "Reviewed"}}
        additions = self.accepted(result(), baseline=baseline)
        original = json.dumps(baseline, ensure_ascii=False, indent=1) + "\n"
        merged = writers.append_corrections(original, additions)
        self.assertEqual(merged.count('"new":'), 1)
        self.assertEqual(json.loads(merged)["new"], additions["new"])
        self.assertEqual(json.loads(merged)["keep"], baseline["keep"])
        self.assertIn('"keep": ' + original.split('"keep": ', 1)[1], merged)

    def test_main_accepts_rereview_of_stale_source_but_preserves_new_applicable_work(self):
        main = {"new": {"was": "Old caption", "title": "Old answer"}}
        branch = self.accepted(result(), baseline=main)
        with patch.object(writers, "sources", return_value=self.sources):
            merged = writers.reconcile_main(json.dumps(main), json.dumps(branch))
            self.assertEqual(json.loads(merged), branch)
            main["new"] = {"was": "Source caption", "title": "New human answer"}
            with self.assertRaises(ValueError):
                writers.reconcile_main(json.dumps(main), json.dumps(branch))

    def test_bad_style_and_wrong_types_are_rejected(self):
        for title in [None, "x" * 121, "[Place]. Subject", "Caption…", " A caption", "<b>Caption</b>"]:
            with self.subTest(title=title), self.assertRaises(ValueError):
                self.accepted(result(title=title))

    def test_newer_human_decisions_survive_publication(self):
        self.assertEqual(self.accepted(result(), baseline={"new": {"title": "Human correction"}},
                                       completed={"new"}), {})

    def test_partial_valid_batch_leaves_unanswered_captions_pending(self):
        self.expected["second"] = {"was": "Second caption"}
        self.sources["second"] = {"t": "Second caption"}
        self.assertEqual(set(self.accepted(result())), {"new"})

    def test_appending_preserves_existing_text_and_is_valid_json(self):
        original = '{\n "old": {"title": "Already reviewed", "was": "Original", "note": "Keep"}\n}\n'
        merged = writers.append_corrections(original, self.accepted(result()))
        self.assertIn(original[:original.rfind("}")].rstrip(), merged)
        self.assertEqual(json.loads(merged)["old"], json.loads(original)["old"])
        self.assertEqual(writers.append_corrections(original, {}), original)
        self.assertEqual(set(json.loads(writers.append_corrections("{}", self.accepted(result())))), {"new"})

    def test_no_provider_reports_setup_instead_of_claiming_rewrites(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            env = {"CODEX_RESULT": "skipped", "CODEX_ACCEPTED": "", "CLAUDE_RESULT": "skipped",
                   "CLAUDE_ACCEPTED": "", "CODEX_READY": "false", "CLAUDE_READY": "false",
                   "GITHUB_OUTPUT": str(path / "outputs"), "GITHUB_STEP_SUMMARY": str(path / "summary")}
            with patch.dict(os.environ, env):
                writers.select()
            self.assertFalse((path / "outputs").exists())
            self.assertIn("remain queued", (path / "summary").read_text())

    def test_failed_configured_providers_report_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            env = {"CODEX_RESULT": "failure", "CODEX_ACCEPTED": "", "CLAUDE_RESULT": "failure",
                   "CLAUDE_ACCEPTED": "", "CODEX_READY": "true", "CLAUDE_READY": "true",
                   "GITHUB_STEP_SUMMARY": str(Path(directory) / "summary")}
            with patch.dict(os.environ, env), self.assertRaises(ValueError):
                writers.select()

    def test_existing_pr_keeps_main_entries_and_branch_only_work(self):
        main = {"main": {"title": "Main answer"}}
        branch = {**main, "unmerged": {"title": "Unmerged answer"}}
        self.assertEqual(json.loads(writers.reconcile_main(json.dumps(main), json.dumps(branch))), branch)

    def test_conflicting_main_and_pr_captions_require_resolution(self):
        with self.assertRaises(ValueError):
            writers.reconcile_main('{"same": {"title": "Human answer"}}',
                                   '{"same": {"title": "Different answer"}}')


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / ".github").mkdir()
        (self.root / ".github/caption-rewrite-prompt.md").write_text("Return scoped JSON")
        (self.root / "CAPTION_STYLE.md").write_text("Use a concise English headline")
        for name, value in {
                "pool.json": {"entries": [{"id": "new", "t": "Source caption", "y": 1900, "y2": 1905, "pm": "1906-04-03"},
                                            {"id": "second", "t": "Another caption"}]},
                "corrections.json": {},
                "flagged_text.json": [{"id": "new", "source": "Old truncated source…"},
                                      {"id": "second"}, {"id": "removed"}]}.items():
            (self.root / name).write_text(json.dumps(value))
        self.directory = self.root / "inputs"
        for target, attribute, value in [
                (writers, "ROOT", self.root),
                (pending_rewrites, "POOL", str(self.root / "pool.json")),
                (pending_rewrites, "FLAGGED", str(self.root / "flagged_text.json")),
                (pending_rewrites, "CORRECTIONS", str(self.root / "corrections.json"))]:
            patcher = patch.object(target, attribute, value); patcher.start(); self.addCleanup(patcher.stop)
        writers.prepare(self.directory)
        self.candidate = self.root / "candidate.json"
        self.candidate.write_text(json.dumps(result()))

    def test_stale_existing_correction_is_rereviewed_without_duplicate_json_keys(self):
        old = {"new": {"was": "Old source", "title": "Old answer", "note": "Keep until reviewed"}}
        (self.root / "corrections.json").write_text(json.dumps(old))
        writers.prepare(self.directory)
        writers.accept(self.directory, self.candidate, check=False)
        text = (self.root / "corrections.json").read_text()
        self.assertEqual(text.count('"new":'), 1)
        self.assertEqual(json.loads(text)["new"]["was"], "Source caption")
        self.assertNotIn("new", [f["id"] for f in pending_rewrites.pending()])

    def test_newer_human_edits_to_even_a_stale_correction_are_preserved(self):
        old = {"new": {"was": "Old source", "title": "Old answer"}}
        (self.root / "corrections.json").write_text(json.dumps(old))
        writers.prepare(self.directory)
        old["new"]["note"] = "New human decision after preparation"
        (self.root / "corrections.json").write_text(json.dumps(old))
        with self.assertRaises(ValueError):
            writers.accept(self.directory, self.candidate, allow_completed=True, check=False)
        self.assertEqual(writers.load(self.root / "corrections.json"), old)

    def test_snapshot_uses_full_current_source_and_reports_removed_flags(self):
        data = writers.load(self.directory / "pending.json")
        self.assertEqual(data[0]["was"], "Source caption")
        self.assertEqual(data[0]["display_date"], "Posted 1906-04-03")
        self.assertEqual(data[0]["context"]["y"], 1900)
        self.assertEqual(data[0]["context"]["y2"], 1905)
        self.assertEqual(data[0]["context"]["pm"], "1906-04-03")
        self.assertEqual(len(data), 2)
        self.assertEqual(writers.load(self.directory / "meta.json")["pending"], 3)
        self.assertIn("Use a concise English headline", (self.directory / "prompt.md").read_text())

    def test_failed_checks_restore_baseline_and_do_not_mark_success(self):
        before = (self.root / "corrections.json").read_text()
        output = self.root / "outputs"
        with patch.dict(os.environ, GITHUB_OUTPUT=str(output)), \
                patch.object(writers, "run_checks", side_effect=subprocess.CalledProcessError(1, "check")):
            with self.assertRaises(subprocess.CalledProcessError):
                writers.accept(self.directory, self.candidate)
        self.assertEqual((self.root / "corrections.json").read_text(), before)
        self.assertFalse(output.exists())

    def test_valid_partial_reports_real_added_and_remaining_counts(self):
        output = self.root / "outputs"
        with patch.dict(os.environ, GITHUB_OUTPUT=str(output)), patch.object(writers, "run_checks") as checks:
            writers.accept(self.directory, self.candidate)
        checks.assert_called_once()
        self.assertIn("added=1", output.read_text())
        self.assertIn("remaining=2", output.read_text())

    def test_publisher_preserves_newer_corrections_and_avoids_duplicate_work(self):
        new = {"new": {"was": "Source caption", "title": "Human answer", "note": "Latest"}}
        (self.root / "corrections.json").write_text(json.dumps(new))
        with self.assertRaises(ValueError):
            writers.accept(self.directory, self.candidate, check=False)
        writers.accept(self.directory, self.candidate, allow_completed=True, check=False)
        self.assertEqual(writers.load(self.root / "corrections.json"), new)

    def test_modified_snapshot_is_rejected(self):
        (self.directory / "baseline.json").write_text('{"changed": {}}')
        with self.assertRaises(ValueError):
            writers.accept(self.directory, self.candidate, check=False)


if __name__ == "__main__":
    unittest.main()
