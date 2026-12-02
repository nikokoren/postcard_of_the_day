"""Starred-cycle validation and owner-checked review-comment replay."""
from datetime import date, timedelta
from unittest.mock import patch
import unittest

import daily
import review_comment


class RotationTest(unittest.TestCase):
    def setUp(self):
        self.entries = [{'id': str(n)} for n in range(221)]
        self.stars = {str(n) for n in range(105)}

    def candidates(self, day, borrowed_day):
        def candidate(entries, key, requested):
            return [{'id': requested.isoformat()},
                    {'id': borrowed_day.isoformat() if requested == day else 'distant-spare'}]
        return candidate

    def test_starred_boundary_uses_105_card_rotation_not_221_card_pool(self):
        day = date(2026, 12, 2)
        neighbour = day + timedelta(days=1)
        self.assertNotEqual(daily.day_index(day) // 105, daily.day_index(neighbour) // 105)
        self.assertEqual(daily.day_index(day) // 221, daily.day_index(neighbour) // 221)
        with patch.object(daily, '_starred', self.stars), patch.object(daily, 'candidates_for', side_effect=self.candidates(day, neighbour)):
            self.assertEqual(daily.stand_in_failures(self.entries, 'test', day), [])

    def test_same_cycle_borrowing_a_neighbours_card_is_still_rejected(self):
        day = date(2026, 12, 10)
        with patch.object(daily, '_starred', self.stars), patch.object(daily, 'candidates_for', side_effect=self.candidates(day, day + timedelta(days=1))):
            self.assertTrue(daily.stand_in_failures(self.entries, 'test', day))

    def test_raw_cycle_still_applies_before_star_threshold(self):
        day = date(2026, 12, 2)
        with patch.object(daily, '_starred', set()), patch.object(daily, 'candidates_for', side_effect=self.candidates(day, day + timedelta(days=1))):
            self.assertTrue(daily.stand_in_failures(self.entries, 'test', day))


class ReviewCommentTest(unittest.TestCase):
    def setUp(self):
        self.repo = 'owner/repo'
        self.comment = {'user': {'login': 'owner'}, 'body': '{"queue":"map-of-the-day"}',
                        'issue_url': 'https://api.github.com/repos/owner/repo/issues/12'}

    def replay(self, comment=None, actor='owner', comment_id='123'):
        calls = []
        def fetch(path):
            calls.append(path)
            return self.comment if comment is None else comment
        value = review_comment.load_comment({'inputs': {'comment_id': comment_id}}, self.repo, 'owner', actor, 'workflow_dispatch', fetch)
        self.assertEqual(calls, ['repos/owner/repo/issues/comments/123'])
        return value

    def test_replay_fetches_exact_comment_and_preserves_its_body(self):
        self.assertEqual(self.replay(), ('12', self.comment['body']))

    def test_webhook_and_replay_have_same_owner_and_issue_validation(self):
        result = review_comment.load_comment({'comment': self.comment}, self.repo, 'owner', 'owner', 'issue_comment', lambda _: self.fail('unexpected API call'))
        self.assertEqual(result, self.replay())

    def test_non_owner_and_cross_repository_comments_cannot_be_replayed(self):
        for comment in [{**self.comment, 'user': {'login': 'stranger'}},
                        {**self.comment, 'issue_url': 'https://api.github.com/repos/other/repo/issues/12'},
                        {**self.comment, 'body': None}]:
            with self.assertRaises(ValueError): self.replay(comment)
        with self.assertRaises(ValueError): self.replay(actor='stranger')

    def test_comment_id_cannot_be_a_path_or_shell_fragment(self):
        for value in ['', '0', '../123', '123; command', '123\nissue=4']:
            with self.assertRaises(ValueError): self.replay(comment_id=value)


class PushReportingTest(unittest.TestCase):
    def run_push(self, succeeds):
        import os
        from pathlib import Path
        import shutil
        import subprocess
        import tempfile
        import textwrap
        workflow = (Path(__file__).parent / '.github/workflows/apply-decisions.yml').read_text()
        chunk = workflow.split('      - name: Push\n', 1)[1].split('      - name:', 1)[0]
        script = textwrap.dedent(chunk.split('        run: |\n', 1)[1])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); work = root / 'work'; work.mkdir(); binaries = root / 'bin'; binaries.mkdir()
            git = shutil.which('git')
            subprocess.run([git, 'init', '-q', '--initial-branch=main'], cwd=work, check=True)
            subprocess.run([git, 'config', 'user.name', 'Test'], cwd=work, check=True)
            subprocess.run([git, 'config', 'user.email', 'test@example.invalid'], cwd=work, check=True)
            (work / 'curation.json').write_text('{}')
            subprocess.run([git, 'add', '.'], cwd=work, check=True)
            subprocess.run([git, 'commit', '-qm', 'Initial'], cwd=work, check=True)
            (work / 'curation.json').write_text('{"starred":["new"]}')
            (work / 'summary.txt').write_text('one new star')
            (binaries / 'git').write_text('#!/bin/sh\ncase "$1" in\n push) exit ' + ('0' if succeeds else '1') + ';;\n pull) exit 0;;\n *) exec ' + git + ' "$@";;\nesac\n')
            (binaries / 'git').chmod(0o755)
            (binaries / 'sleep').write_text('#!/bin/sh\nexit 0\n'); (binaries / 'sleep').chmod(0o755)
            output = root / 'outputs'
            result = subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', script], cwd=work,
                                    env=dict(os.environ, PATH=str(binaries)+os.pathsep+os.environ['PATH'], GITHUB_OUTPUT=str(output)),
                                    capture_output=True, text=True)
            return result.returncode, output.read_text() if output.exists() else '', (work/'reply.md').read_text() if (work/'reply.md').exists() else ''

    def test_exhausted_push_retries_cannot_claim_saved_decisions(self):
        status, outputs, reply = self.run_push(False)
        self.assertNotEqual(status, 0)
        self.assertNotIn('saved=true', outputs)
        self.assertNotIn('Applied:', reply)

    def test_successful_push_reports_saved_decisions(self):
        status, outputs, reply = self.run_push(True)
        self.assertEqual(status, 0)
        self.assertIn('saved=true', outputs)
        self.assertIn('Applied:', reply)


if __name__ == '__main__':
    unittest.main()
