"""The browser must distinguish submission, persistence and later failures."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch
import os
import tempfile
import review_comment
import review_page
from review_receipt import receipt


class ReceiptTest(unittest.TestCase):
    def make(self, saved='', applied='true', result='failure'):
        return receipt('123', saved, applied, result,
                       'https://github.com/owner/repo/actions/runs/99', 'owner/repo')

    def test_only_confirmed_push_and_success_report_applied(self):
        self.assertEqual(self.make('true', result='success')['state'], 'applied')
        self.assertEqual(self.make(result='success')['state'], 'failed')

    def test_later_failure_distinguishes_saved_votes(self):
        self.assertEqual(self.make('true')['state'], 'saved')
        self.assertEqual(self.make('true', result='cancelled')['state'], 'saved')

    def test_rejected_input_and_failed_processing_are_distinct(self):
        self.assertEqual(self.make(applied='false', result='success')['state'], 'rejected')
        self.assertEqual(self.make()['state'], 'failed')

    def test_receipt_is_bound_to_source_comment_and_repository(self):
        self.assertEqual(self.make()['comment_id'], 123)
        for comment, url in [('123\nstate=applied', 'https://github.com/owner/repo/actions/runs/99'),
                             ('123', 'https://example.invalid/'),
                             ('123', 'https://github.com/owner/other/actions/runs/99')]:
            with self.assertRaises(ValueError): receipt(comment, '', '', '', url, 'owner/repo')

    def test_webhook_comment_id_is_preserved_for_the_result_receipt(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            event = root / 'event.json'
            body = '```queue\n{"queue":"map-of-the-day"}\n```'
            event.write_text(json.dumps({'comment': {'id': 123, 'body': body,
                'user': {'login': 'owner'}, 'issue_url': 'https://api.github.com/repos/owner/repo/issues/12'}}))
            env = {'GITHUB_EVENT_PATH': str(event), 'GITHUB_REPOSITORY': 'owner/repo',
                   'REPO_OWNER': 'owner', 'GITHUB_ACTOR': 'owner', 'GITHUB_EVENT_NAME': 'issue_comment',
                   'RUNNER_TEMP': str(root), 'GITHUB_OUTPUT': str(root/'output')}
            with patch.dict(os.environ, env): self.assertEqual(review_comment.main(), 0)
            self.assertEqual((root/'review-comment.txt').read_text(), body)
            self.assertIn('comment_id=123', (root/'output').read_text())

    def test_catalogue_text_cannot_escape_an_embedded_json_script(self):
        value = {'title': '</script><script>window.stolen=true</script>&',
                 'context': {'note': '<img src=x onerror=alert(1)>'}}
        encoded = review_page.embedded_json(value)
        self.assertNotIn('<', encoded)
        self.assertNotIn('>', encoded)
        self.assertEqual(json.loads(encoded), value)

    def test_handover_source_is_embedded_and_data_placeholders_are_filled(self):
        shell = '<script id="data">__DATA__</script><script>__HANDOVER_JS__</script>'
        rendered = review_page.render_shell(shell, review_page.embedded_json({'kind': 'map-of-the-day'}))
        self.assertNotIn('__HANDOVER_JS__', rendered)
        self.assertNotIn('__DATA__', rendered)
        self.assertIn('DailyReviewHandover', rendered)


if __name__ == '__main__':
    unittest.main()
