"""Exercise the real claim timeouts against a loopback-only Plex stand-in."""
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
from pathlib import Path
import subprocess
import sys
import threading
import time
from unittest.mock import Mock, patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'lib'))
import plex


def check(delay):
    # The user-facing claim must never be a test input. Only this fixture is used.
    code = 'claim-test_only-0123456789'
    calls = []

    class Player(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def do_GET(self):
            assert self.path=='/identity'
            calls.append('GET')
            linked = int('POST' in calls)
            self.send_response(200)
            self.end_headers()
            self.wfile.write(f'<MediaContainer claimed="{linked}" machineIdentifier="fixture"/>'.encode())

        def do_POST(self):
            assert self.path=='/myplex/claim?token='+code
            calls.append('POST')
            time.sleep(delay)
            try:
                self.send_response(200)
                self.end_headers()
            except ConnectionError:
                pass  # The 90-second client deadline elapsed before the response.

    with HTTPServer(('127.0.0.1',0),Player) as server:
        thread = threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        run = subprocess.run
        timed_out = False

        def local_curl(cmd, **options):
            nonlocal timed_out
            # Replace only the Docker transport and port. Use the actual curl arguments.
            assert cmd[:7]==['docker','exec','-i','--user','plex','fixture','/usr/bin/curl']
            assert options['input'].startswith(b'url = "http://127.0.0.1:32400/')
            options['input'] = options['input'].replace(b':32400/',f':{server.server_port}/'.encode())
            try:
                return run(['curl',*cmd[7:]],**options)
            except subprocess.CalledProcessError as exc:
                if exc.returncode==28 and 'POST' in cmd:
                    timed_out = True
                raise

        try:
            with patch.object(plex,'_container',return_value='fixture'), \
                    patch.object(plex.subprocess,'run',side_effect=local_curl), \
                    redirect_stdout(io.StringIO()) as output:
                stack=Mock(env={'PMSTAG':'beta'})
                revision=plex.status(stack)['revision']
                plex.claim(stack,dict(revision=revision,claimCode=code))
                assert 'Plex is linked' in output.getvalue() and code not in output.getvalue()
        finally:
            server.shutdown()
            thread.join()
    assert calls==['GET','GET','POST','GET'] and timed_out==(delay>90)
    print(f'PASS simulated Plex reply after {delay}s, curl timeout={timed_out}, one POST, identity confirmed')


if __name__=='__main__':
    check(24)
    check(91)
