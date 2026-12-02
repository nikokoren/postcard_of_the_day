"""Subscription auth, tool isolation, API rejection and credential cleanup."""
import contextlib
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

import subscription_codex as subscription

AUTH = {'auth_mode': 'chatgpt', 'OPENAI_API_KEY': None, 'tokens': {
    'access_token': 'fixture-access', 'refresh_token': 'fixture-refresh', 'id_token': 'fixture-id'}}


class SubscriptionTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.inputs = self.root / 'inputs'; self.inputs.mkdir()
        (self.inputs / 'prompt.md').write_text('Caption task with source data')
        (self.inputs / 'schema.json').write_text('{}')
        self.output = self.root / 'response.json'
        self.auth = self.root / '.codex/auth.json'
        for target in [patch.object(subscription.Path, 'home', return_value=self.root),
                       patch.dict(os.environ, {'GITHUB_ACTIONS': 'true', 'SUBSCRIPTION_AUTH': json.dumps(AUTH),
                                               'OPENAI_API_KEY': 'api-fixture', 'CODEX_API_KEY': 'api-fixture',
                                               'CODEX_HOME': ''})]:
            target.start(); self.addCleanup(target.stop)

    def run_request(self, returncode=0):
        def cli(args, **kw):
            self.assertEqual(self.auth.stat().st_mode & 0o777, 0o600)
            self.assertEqual(json.loads(self.auth.read_text()), AUTH)
            self.assertNotEqual(Path(kw['cwd']), self.inputs)
            for name in ('SUBSCRIPTION_AUTH', 'OPENAI_API_KEY', 'CODEX_API_KEY'):
                self.assertNotIn(name, kw['env'])
            self.assertEqual(kw['input'], (self.inputs / 'prompt.md').read_text())
            self.assertIn('shell_tool', args); self.assertIn('apps', args); self.assertIn('plugins', args)
            self.assertIn('read-only', args); self.assertIn('--ignore-user-config', args)
            if not returncode: self.output.write_text('{"corrections": []}')
            return subprocess.CompletedProcess(args, returncode, 'PRIVATE RESPONSE', 'PRIVATE ERROR')
        with patch.object(subscription.subprocess, 'run', side_effect=cli):
            return subscription.run(self.inputs, self.output)

    def test_subscription_request_cleans_credentials_and_keeps_response(self):
        self.assertEqual(self.run_request(), 0)
        self.assertFalse(self.auth.exists()); self.assertTrue(self.output.is_file())

    def test_failure_falls_back_without_printing_secrets_or_raw_logs(self):
        with contextlib.redirect_stderr(io.StringIO()) as out:
            self.assertEqual(self.run_request(returncode=1), 1)
        self.assertFalse(self.auth.exists())
        for secret in ['PRIVATE ERROR', 'PRIVATE RESPONSE', 'fixture-access', 'fixture-refresh']:
            self.assertNotIn(secret, out.getvalue())

    def test_timeouts_still_remove_credentials(self):
        with patch.object(subscription.subprocess, 'run', side_effect=subprocess.TimeoutExpired('codex', 900)):
            with self.assertRaises(subprocess.TimeoutExpired): subscription.run(self.inputs, self.output)
        self.assertFalse(self.auth.exists())

    def test_existing_managed_or_personal_login_is_never_overwritten(self):
        self.auth.parent.mkdir(); self.auth.write_text('existing login')
        with self.assertRaises(FileExistsError): subscription.run(self.inputs, self.output)
        self.assertEqual(self.auth.read_text(), 'existing login')
        with patch.dict(os.environ, CODEX_HOME='managed'):
            with self.assertRaises(ValueError): subscription.run(self.inputs, self.output)

    def test_login_check_requires_a_real_exact_response(self):
        def response(value):
            def run(inputs, output):
                output.write_text(json.dumps(value))
                return 0
            return run
        with patch.object(subscription, 'run', side_effect=response({'status': 'subscription-auth-ok'})):
            self.assertEqual(subscription.login_test(), 0)
        with patch.object(subscription, 'run', side_effect=response({'status': 'Something else'})):
            with self.assertRaises(ValueError): subscription.login_test()
        with patch.object(subscription, 'run', return_value=1):
            self.assertEqual(subscription.login_test(), 1)

    def test_api_and_missing_token_files_are_rejected(self):
        for auth in [{'OPENAI_API_KEY': 'paid-api-key'}, {**AUTH, 'auth_mode': 'api_key'},
                     {**AUTH, 'OPENAI_API_KEY': 'paid-api-key'}, {}, {'tokens': {}}, []]:
            with self.subTest(auth=auth), self.assertRaises(ValueError):
                subscription.subscription_auth(json.dumps(auth))
        self.assertEqual(subscription.subscription_auth(json.dumps(AUTH)), AUTH)

    def test_runner_only_and_success_without_output_cannot_pass(self):
        with patch.dict(os.environ, GITHUB_ACTIONS='false'):
            with self.assertRaises(ValueError): subscription.run(self.inputs, self.output)
        with patch.object(subscription.subprocess, 'run', return_value=subprocess.CompletedProcess('codex', 0)):
            with self.assertRaises(ValueError): subscription.run(self.inputs, self.output)
        self.assertFalse(self.auth.exists())


if __name__ == '__main__':
    unittest.main()
