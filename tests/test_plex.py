"""Exercise the local Plex claim protocol without an account or Docker daemon."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'lib'))
import plex
import worker


CODE = 'claim-test_only-0123456789'
IMAGE = 'plexinc/pms-docker@sha256:' + 'a'*64
CID = 'd'*64
NEW = b'<MediaContainer claimed="0" machineIdentifier="fixture-machine" version="1.43.0-test"/>'
LINKED = NEW.replace(b'claimed="0"', b'claimed="1"')


def response(data):
    return subprocess.CompletedProcess([], 0, stdout=data)


class Plex(unittest.TestCase):
    def setUp(self):
        self.stack = Mock(ids=['plex'], env={'PMSTAG':'beta'})
        self.stack.call.return_value = CID+'\n'
        self.stack.lock.read_text.return_value = json.dumps({'services':{'plex':{'image':IMAGE}}})
        self.check = self.enter_patch(plex.engine, 'check_project')
        self.inspect = self.enter_patch(plex.engine, 'run', return_value='docker.io/'+IMAGE+'\n')
        self.sleep = self.enter_patch(plex.time, 'sleep')
        self.run = self.enter_patch(plex.subprocess, 'run', return_value=response(NEW))

    def enter_patch(self, obj, name, **options):
        p = patch.object(obj, name, **options)
        self.addCleanup(p.stop)
        return p.start()

    def body(self):
        state = plex.status(self.stack)
        self.assertFalse(state['claimed'])
        self.assertEqual(state['version'], '1.43.0-test')
        self.assertEqual(set(state), {'claimed', 'version', 'revision'})
        self.assertNotIn('fixture-machine', json.dumps(state))
        self.run.reset_mock()
        return dict(action='plex-claim', claimCode=CODE, revision=state['revision'])

    def test_local_claim_confirms_identity_and_uses_stdin_only(self):
        body = self.body()
        self.run.side_effect = [response(NEW), response(b'200'), response(LINKED)]
        with redirect_stdout(io.StringIO()) as log:
            plex.claim(self.stack, body)
        self.assertNotIn(CODE, log.getvalue())
        self.assertIn('Restart Plex', log.getvalue())
        self.check.assert_called_with(self.stack.env)
        self.assertEqual(self.run.call_count, 3)
        for i, call in enumerate(self.run.call_args_list):
            cmd = call.args[0]
            self.assertEqual(cmd[:7], ['docker','exec','-i','--user','plex',CID,'/usr/bin/curl'])
            self.assertNotIn(CODE, str(cmd))
            self.assertNotIn('env', call.kwargs)
            self.assertEqual(call.kwargs['stderr'], subprocess.DEVNULL)
            self.assertEqual(cmd[-2:], ['--config','-'])
            self.assertEqual(cmd[7], '-q')
            seconds = int(cmd[cmd.index('--max-time')+1])
            self.assertEqual(seconds, 90 if i==1 else 4)
            self.assertEqual(call.kwargs['timeout'], seconds+5)
            self.assertEqual(cmd[cmd.index('--noproxy')+1], '*')
            self.assertNotIn('--location', cmd)
            path = '/identity'
            if i == 1:
                path = '/myplex/claim?token='+CODE
                self.assertEqual(cmd[cmd.index('--output')+1], '/dev/null')
                self.assertIn('POST', cmd)
            self.assertEqual(call.kwargs['input'], f'url = "http://127.0.0.1:32400{path}"\n'.encode())

    def test_wrong_image_or_no_running_container_never_receives_a_code(self):
        body = self.body()
        for locked, running in [(IMAGE, IMAGE[:-1]+'b'), ('other@sha256:'+'a'*64,)*2]:
            self.stack.lock.read_text.return_value = json.dumps({'services':{'plex':{'image':locked}}})
            self.inspect.return_value = running
            with self.assertRaisesRegex(ValueError,'image'):
                plex.claim(self.stack, body)
        self.stack.call.return_value = ''
        with self.assertRaisesRegex(ValueError,'not ready'):
            plex.claim(self.stack, body)
        self.run.assert_not_called()

    def test_malformed_code_rejected_before_docker(self):
        for code in (None, '', 'claim-short', 'account-password', CODE+'\n', CODE+'"', 'claim-'+'x'*129):
            with self.assertRaisesRegex(ValueError,'fresh claim'):
                plex.claim(self.stack, {'claimCode':code})
        self.check.assert_not_called()
        self.run.assert_not_called()

    def test_already_claimed_or_replaced_server_blocks_post(self):
        body = self.body()
        for raw in (LINKED, NEW.replace(b'fixture-machine', b'different')):
            self.run.return_value = response(raw)
            with self.assertRaises(ValueError):
                plex.claim(self.stack, body)
        self.assertEqual(self.run.call_count, 2)
        self.assertNotIn(CODE, str(self.run.call_args_list))

    def test_expired_code_or_redirect_never_retried(self):
        body = self.body()
        for result in (subprocess.CalledProcessError(22, [CODE]),
                       response(b'401'), response(b'302')):
            self.run.reset_mock()
            self.run.side_effect = [response(NEW), result]
            with self.assertRaisesRegex(ValueError, 'fresh claim') as error:
                plex.claim(self.stack, body)
            self.assertNotIn(CODE, str(error.exception))
            self.assertEqual(self.run.call_count, 2)

    def test_delayed_link_after_success_timeout_or_lost_reply(self):
        body = self.body()
        for outcome in (response(b'200'), subprocess.TimeoutExpired([CODE],95),
                        *(subprocess.CalledProcessError(n,[CODE]) for n in (28,52,56))):
            self.run.reset_mock()
            self.sleep.reset_mock()
            self.run.side_effect = [response(NEW), outcome, subprocess.TimeoutExpired([],9),
                                    response(NEW),response(LINKED)]
            with redirect_stdout(io.StringIO()) as log:
                plex.claim(self.stack,body)
            self.assertNotIn(CODE, log.getvalue())
            self.assertIn('Plex is linked', log.getvalue())
            self.assertEqual(self.sleep.call_count,2)
            self.assertEqual(self.run.call_count,5)
            for i, call in enumerate(self.run.call_args_list):
                self.assertIn(CID, call.args[0])
                self.assertEqual('POST' in call.args[0], i==1)
                self.assertEqual(CODE.encode() in call.kwargs['input'],i==1)

    def test_unconfirmed_claim_is_bounded_and_never_reposted(self):
        body = self.body()
        for outcome in (response(b'200'), subprocess.TimeoutExpired([CODE],95)):
            self.run.reset_mock()
            self.run.side_effect = [response(NEW),outcome] + [response(NEW)]*4
            with self.assertRaisesRegex(ValueError,'could not confirm') as result:
                plex.claim(self.stack,body)
            self.assertNotIn(CODE,str(result.exception))
            self.assertEqual(self.run.call_count,6)
            self.assertEqual(sum('POST' in c.args[0] for c in self.run.call_args_list),1)

    def test_replaced_server_stops_confirmation_immediately(self):
        body = self.body()
        self.run.side_effect = [response(NEW),response(b'200'),
                                response(LINKED.replace(b'fixture-machine',b'different')),response(LINKED)]
        with self.assertRaisesRegex(ValueError,'Plex changed'):
            plex.claim(self.stack,body)
        self.assertEqual(self.run.call_count,3)
        self.sleep.assert_not_called()

    def test_replaced_container_after_sign_in_cannot_report_success(self):
        body = self.body()
        self.stack.call.side_effect = [CID,'a'*64]
        self.run.side_effect = [response(NEW),response(b'200'),response(LINKED)]
        with self.assertRaisesRegex(ValueError,'Plex changed'):
            plex.claim(self.stack,body)

    def test_invalid_identity_fails_closed(self):
        for raw in (b'', b'<MediaContainer/>', b'<!DOCTYPE example>'+NEW, NEW+b' '*16384):
            self.run.return_value = response(raw)
            with self.assertRaisesRegex(ValueError, 'not ready'):
                plex.status(self.stack)

    def test_status_and_claim_require_admin(self):
        body = self.body()
        with patch.object(worker.compose,'record',return_value=None), \
                patch.object(worker.project,'current',return_value=self.stack), \
                patch.object(worker.project,'locked'), patch.object(worker,'submit') as submit, \
                patch.dict(worker.plans,{},clear=True):
            for role in (None,'household'):
                with self.assertRaises(ValueError):
                    worker.dispatch('GET','/api/plex',role,{})
                with self.assertRaises(ValueError):
                    worker.dispatch('POST','/api/action',role,body)
            submit.assert_not_called()
            self.run.assert_not_called()
            self.assertFalse(worker.dispatch('GET','/api/plex','admin',{})['claimed'])
            worker.dispatch('POST','/api/action','admin',body)
            submit.assert_called_once_with('plex-claim',body)

    def test_redacts_claim_codes_and_keeps_job_history_private(self):
        for sensitive in ([], [CODE]):
            self.assertNotIn(CODE, worker.public_output('Plex message '+CODE, sensitive))
        with tempfile.TemporaryDirectory() as tmp, patch.object(worker,'PRIVATE',Path(tmp)), \
                patch.object(worker,'jobs',[dict(action='plex-claim',status='failed',message=CODE,output=CODE)]):
            worker.persist()
            self.assertNotIn(CODE, (Path(tmp)/'jobs.json').read_text())
