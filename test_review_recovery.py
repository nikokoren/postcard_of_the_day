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
    def run_push(self, succeeds, concurrent=False):
        import json
        import os
        from pathlib import Path
        import subprocess
        import tempfile
        import textwrap
        workflow = (Path(__file__).parent / '.github/workflows/apply-decisions.yml').read_text()
        chunk = workflow.split('      - name: Push\n', 1)[1].split('      - name:', 1)[0]
        script = textwrap.dedent(chunk.split('        run: |\n', 1)[1])
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder); work = root / 'work'; work.mkdir(); binaries = root / 'bin'; binaries.mkdir()
            remote = root / 'remote.git'; runtime = root / 'runtime'; runtime.mkdir()
            def git(*args, cwd=work):
                return subprocess.run(['git', *args], cwd=cwd, check=True, capture_output=True, text=True).stdout
            git('init', '--bare', '--initial-branch=main', str(remote), cwd=root)
            git('init', '-q', '--initial-branch=main')
            git('config', 'user.name', 'Test'); git('config', 'user.email', 'test@example.invalid')
            git('remote', 'add', 'origin', str(remote))
            (work / 'curation.json').write_text('{"starred":[]}')
            (work / 'corrections.json').write_text('{"caption":"original"}')
            (work / 'apply_decisions.py').write_text('''
import json, pathlib, sys
p=pathlib.Path('curation.json'); votes=json.loads(p.read_text()); block=json.load(sys.stdin)
votes['starred']=sorted(set(votes['starred']) | set(block['starred']))
p.write_text(json.dumps(votes)); print('one new star')
''')
            (work / 'daily.py').write_text('''
import json, pathlib, sys
expected={'votes':json.loads(pathlib.Path('curation.json').read_text()),
          'captions':json.loads(pathlib.Path('corrections.json').read_text())}
p=pathlib.Path('today.json')
if '--selftest' in sys.argv: assert json.loads(p.read_text()) == expected
else: p.write_text(json.dumps(expected))
''')
            (work / 'rebuild_reviews.py').write_text("from pathlib import Path\nPath('review.json').write_text(Path('today.json').read_text())\n")
            for command in [['python3', 'daily.py'], ['python3', 'rebuild_reviews.py']]:
                subprocess.run(command, cwd=work, check=True)
            git('add', '.'); git('commit', '-qm', 'Initial'); git('push', '-u', 'origin', 'main')
            # Prepare the review exactly as the preceding workflow steps do.
            (runtime / 'review-comment.txt').write_text('{"starred":["new"]}')
            with open(runtime / 'review-comment.txt') as body:
                subprocess.run(['python3', 'apply_decisions.py'], cwd=work, stdin=body,
                               stdout=subprocess.DEVNULL, check=True)
            (work / 'summary.txt').write_text('one new star')
            for command in [['python3', 'daily.py'], ['python3', 'rebuild_reviews.py']]:
                subprocess.run(command, cwd=work, check=True)
            if concurrent:
                other = root / 'other'; git('clone', str(remote), str(other), cwd=root)
                git('config', 'user.name', 'Test', cwd=other); git('config', 'user.email', 'test@example.invalid', cwd=other)
                (other / 'corrections.json').write_text('{"caption":"new human correction"}')
                (other / 'curation.json').write_text('{"starred":["concurrent"]}')
                (other / 'review.json').write_text('{"concurrent":"page refresh"}')
                git('add', '.', cwd=other)
                git('commit', '-qm', 'Concurrent correction and page refresh', cwd=other)
                git('push', 'origin', 'main', cwd=other)
            if not succeeds:
                hook = remote / 'hooks/pre-receive'; hook.write_text('#!/bin/sh\nexit 1\n'); hook.chmod(0o755)
            (binaries / 'sleep').write_text('#!/bin/sh\nexit 0\n'); (binaries / 'sleep').chmod(0o755)
            output = root / 'outputs'
            result = subprocess.run(['bash', '-e', '-o', 'pipefail', '-c', script], cwd=work,
                                    env=dict(os.environ, PATH=str(binaries)+os.pathsep+os.environ['PATH'],
                                             GITHUB_OUTPUT=str(output), RUNNER_TEMP=str(runtime)),
                                    capture_output=True, text=True)
            self.push_log = result.stdout + result.stderr
            published = json.loads(git('show', 'main:today.json', cwd=remote))
            return result.returncode, output.read_text() if output.exists() else '', (work/'reply.md').read_text() if (work/'reply.md').exists() else '', published

    def test_exhausted_push_retries_cannot_claim_saved_decisions(self):
        status, outputs, reply, published = self.run_push(False)
        self.assertNotEqual(status, 0)
        self.assertNotIn('saved=true', outputs)
        self.assertNotIn('Applied:', reply)
        self.assertEqual(published['votes']['starred'], [])

    def test_successful_push_reports_saved_decisions(self):
        status, outputs, reply, published = self.run_push(True)
        self.assertEqual(status, 0, self.push_log)
        self.assertIn('saved=true', outputs)
        self.assertIn('Applied:', reply)
        self.assertEqual(published['votes']['starred'], ['new'])

    def test_concurrent_caption_and_page_updates_are_preserved_and_feed_is_rebuilt(self):
        status, outputs, reply, published = self.run_push(True, concurrent=True)
        self.assertEqual(status, 0, self.push_log)
        self.assertIn('saved=true', outputs)
        self.assertEqual(published['votes']['starred'], ['concurrent', 'new'])
        self.assertEqual(published['captions']['caption'], 'new human correction')


if __name__ == '__main__':
    unittest.main()
