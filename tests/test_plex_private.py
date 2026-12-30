"""Run the private console workflow against a fake manager. No Docker or live login."""
from contextlib import redirect_stderr, redirect_stdout
import io
import json
from pathlib import Path
import ssl
import sys
import unittest
from unittest.mock import Mock, patch
import warnings

sys.path.insert(0, str(Path(__file__).resolve().parent))
import plex_private as live


HOST = '192.168.5.6'
BASE = '/home/test/mediabox-web'
STACK = 'private-test'
PASSWORD = 'test-admin-password'
CODE = 'claim-fixture_12345678'
COOKIE = '__Host-mediabox=private-session'
CSRF = 'private-csrf'
NEW = dict(claimed=False, revision='a'*64, version='1.43.0.1234-deadbeef')
LINKED = dict(NEW, claimed=True)


class PrivatePlex(unittest.TestCase):
    def stub(self, target, name, **kwargs):
        p = patch.object(target, name, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def setUp(self):
        self.output = io.StringIO()
        self.output.isatty = lambda: True
        for context in (redirect_stdout(self.output), redirect_stderr(self.output),
                        patch.dict(live.os.environ, {}, clear=True)):
            context.__enter__()
            self.addCleanup(context.__exit__, None, None, None)
        self.stdin = self.stub(sys, 'stdin')
        self.stdin.isatty.return_value = True
        self.secret = self.stub(live.getpass, 'getpass', side_effect=[PASSWORD, CODE])
        self.answer = self.stub(live, 'input', create=True, return_value='')
        self.stub(live.time, 'sleep')
        self.settings = dict(base=BASE, host=HOST, port=9443)
        self.stub(Path, 'read_text', side_effect=lambda: json.dumps(self.settings))
        self.cert = self.stub(ssl.SSLContext, 'load_verify_locations')
        self.connection = self.stub(live.http.client, 'HTTPSConnection')
        self.requests = []
        self.client = self.connection.return_value
        self.client.request.side_effect = lambda method, path, body, headers: self.requests.append(
            (method, path, json.loads(body) if body else None, headers.copy()))
        self.state = dict(installed=True, project=STACK, host=HOST, issues=[], jobs=[],
                          config=dict(channel='beta', services=['plex']))
        self.login = [dict(paired=True), dict(role='admin', csrf=CSRF)]
        self.job = dict(id='job1', stack=STACK, action='plex-claim', status='success')

    def run_script(self, *responses, argv=None):
        def reply(value):
            if isinstance(value, Exception):
                return value
            response = Mock(status=value if isinstance(value, int) else 200)
            response.read.return_value = json.dumps(value).encode()
            response.getheader.return_value = COOKIE+'; Secure'
            return response
        self.client.getresponse.side_effect = [reply(v) for v in responses]
        try:
            live.main(['--live', '--manager', BASE, '--stack', STACK] if argv is None else argv)
        finally:
            for private in (PASSWORD, CODE, COOKIE, CSRF, NEW['revision']):
                self.assertNotIn(private, self.output.getvalue())

    def test_ready_then_claim_once_and_skip_restart(self):
        def prompt(label):
            if 'claim' in label:
                for field in (HOST, STACK, NEW['version'], 'plex.tv/claim'):
                    self.assertIn(field, self.output.getvalue())
                return CODE
            return PASSWORD
        self.secret.side_effect = prompt
        pending = dict(self.state, jobs=[dict(self.job, status='running')])
        self.run_script(*self.login, self.state, 400, NEW, dict(id='job1'), pending,
                        dict(self.state, jobs=[self.job]), LINKED, {})
        self.cert.assert_called_once_with(cafile=BASE+'/web/cert.pem')
        self.assertEqual(self.connection.call_args.args, (HOST, 9443))
        options = self.connection.call_args.kwargs
        self.assertEqual(options['source_address'], (HOST, 0))
        self.assertTrue(options['context'].check_hostname)
        self.assertEqual(options['context'].verify_mode, ssl.CERT_REQUIRED)
        self.assertEqual(self.secret.call_count, 2)
        self.assertEqual([r[2] for r in self.requests if r[0]=='POST'], [
            dict(role='admin', password=PASSWORD),
            dict(stack=STACK, action='plex-claim', revision=NEW['revision'], claimCode=CODE), {}])
        for method, path, _, headers in self.requests[2:]:
            self.assertIn(path, ['/api/state?stack='+STACK, '/api/plex?stack='+STACK,
                                 '/api/action', '/api/logout'])
            self.assertEqual(headers['Origin'], 'https://'+HOST+':9443')
            self.assertEqual(headers['Cookie'], COOKIE)
            self.assertEqual(headers['X-CSRF'], CSRF)

    def test_restart_requires_explicit_consent_and_targets_only_plex(self):
        self.answer.return_value = 'restart'
        self.run_script(*self.login, self.state, NEW, dict(id='job1'), dict(self.state, jobs=[self.job]),
                        LINKED, dict(id='job2'), dict(self.state, jobs=[dict(self.job, id='job2', action='restart')]),
                        400, dict(LINKED, version='1.44.2'), {})
        actions = [r[2] for r in self.requests if r[1]=='/api/action']
        self.assertEqual(actions[1:], [dict(stack=STACK, action='restart', app='plex')])
        self.assertIn('1.44.2', self.output.getvalue())

    def test_no_automated_input_or_accidental_cli_secrets(self):
        for argv in ([], ['--live', '--code', CODE], ['--live', '--stack', 'a&stack=b']):
            with self.assertRaises(SystemExit):
                self.run_script(argv=argv)
        with patch.dict(live.os.environ, CI='true'), self.assertRaises(SystemExit):
            self.run_script()
        self.stdin.isatty.return_value = False
        with self.assertRaises(SystemExit):
            self.run_script()
        self.connection.assert_not_called()
        self.secret.assert_not_called()

    def test_never_allow_echo_fallback(self):
        self.secret.side_effect = lambda _: warnings.warn('fallback', live.getpass.GetPassWarning)
        with self.assertRaises(SystemExit):
            self.run_script(self.login[0])
        self.assertEqual(len(self.requests), 1)

    def test_login_rejection_never_retries_or_asks_for_a_code(self):
        for failure in (401, dict(role='household', csrf=CSRF), dict(role='admin', csrf='')):
            self.requests.clear()
            self.secret.side_effect = [PASSWORD]
            with self.assertRaises(SystemExit):
                self.run_script(self.login[0], failure)
            self.assertEqual([r[1] for r in self.requests], ['/api/session', '/api/login'])

    def test_readiness_deadline_stops_before_code_prompt(self):
        with patch.object(live.time, 'monotonic', side_effect=[0, 1, 181]), self.assertRaises(SystemExit):
            self.run_script(*self.login, self.state, 400, {})
        self.secret.assert_called_once()
        self.assertEqual(self.requests[-1][1], '/api/logout')

    def test_invalid_host_failed_local_bind_tls_or_redirect_before_password(self):
        for host in ('127.0.0.1', '169.254.5.2', '8.8.8.8', 'example.com'):
            self.settings['host'] = host
            with self.assertRaises(SystemExit):
                self.run_script()
        self.connection.assert_not_called()
        self.settings['host'] = HOST
        for failure in (OSError(), ssl.SSLError(), 302):
            with self.assertRaises(SystemExit):
                self.run_script(failure)
        self.assertEqual(len(self.requests), 3)
        self.secret.assert_not_called()

    def test_wrong_stack_channel_or_claimed_server_no_code_prompt(self):
        for replies in ([dict(self.state, project='wrong')],
                        [dict(self.state, config=dict(channel='public', services=['plex']))],
                        [self.state, LINKED]):
            self.secret.side_effect = [PASSWORD]
            with self.assertRaises(SystemExit):
                self.run_script(*self.login, *replies, {})
            self.assertEqual(self.requests[-1][1], '/api/logout')
        self.assertEqual(self.secret.call_count, 3)

    def test_bad_code_never_submitted(self):
        self.secret.side_effect = [PASSWORD, 'account-password']
        with self.assertRaises(SystemExit):
            self.run_script(*self.login, self.state, NEW, {})
        self.assertFalse(any(r[1]=='/api/action' for r in self.requests))

    def test_failed_or_ambiguous_claim_never_retries_or_prints_details(self):
        job = [dict(id='job1'), dict(self.state, jobs=[self.job])]
        for result in ([TimeoutError(CODE)], [302],
                       [job[0], dict(self.state, jobs=[dict(self.job, status='failed', message=CODE)])],
                       [job[0], dict(self.state, jobs=[dict(self.job, stack='other')])],
                       [*job, NEW], [*job, dict(LINKED, revision='b'*64)]):
            self.requests.clear()
            self.secret.side_effect = [PASSWORD, CODE]
            with self.assertRaises(SystemExit) as failure:
                self.run_script(*self.login, self.state, NEW, *result, {})
            self.assertNotIn(CODE, str(failure.exception))
            self.assertEqual(sum(r[1]=='/api/action' for r in self.requests), 1)
            self.assertEqual(self.requests[-1][1], '/api/logout')
            self.answer.assert_not_called()
