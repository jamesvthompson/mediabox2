"""Local Plex sign-in. Only the selected stack's running, locked Plex can receive a code."""
import hashlib
import json
import re
import secrets
import subprocess
from xml.etree import ElementTree as ET

import engine
from settings import require


_KEY = secrets.token_bytes(32)
_UNAVAILABLE = 'Plex is not ready. Start Plex, wait for it to finish starting and try again.'
_FAILED = 'Plex could not confirm sign-in. Check your server in Plex and get a fresh claim code if needed.'


def _container(stack):
    require(stack and 'plex' in stack.ids, 'Select a stack with Plex installed.')
    engine.check_project(stack.env)
    cid = stack.call('ps','--status','running','-q','plex',capture=True).strip()
    require(re.fullmatch(r'[0-9a-f]{12,64}', cid), _UNAVAILABLE)
    locked = json.loads(stack.lock.read_text())['services']['plex']['image']
    current = engine.run(['docker','inspect','--format','{{.Config.Image}}',cid],capture=True).strip()
    require(re.fullmatch(r'(?:docker\.io/)?plexinc/pms-docker@sha256:[a-f0-9]{64}', locked)
            and current.removeprefix('docker.io/') == locked.removeprefix('docker.io/'),
            'The running Plex image differs from this stack. Review the installation before claiming.')
    return cid


def _request(cid, code=None):
    # Use stdin, never the command, Compose environment, a host port or a remote URL.
    # Disable user curl config, proxies and redirects. Discard the entire claim response.
    args = ['docker','exec','-i','--user','plex',cid,'/usr/bin/curl','-q','--silent',
            '--noproxy','*','--max-time','20','--max-filesize','16384','--fail']
    path = '/identity'
    if code is not None:
        args.extend(['--request','POST','--output','/dev/null','--write-out','%{http_code}'])
        path = '/myplex/claim?token=' + code
    try:
        result = subprocess.run([*args,'--config','-'],timeout=25,stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL,check=True,
                                input=f'url = "http://127.0.0.1:32400{path}"\n'.encode())
    except (OSError,subprocess.SubprocessError):
        raise ValueError(_UNAVAILABLE if code is None else _FAILED) from None
    return result.stdout


def _identity(cid):
    raw = _request(cid)
    require(len(raw)<=16384 and b'<!' not in raw, _UNAVAILABLE)
    try:
        root = ET.fromstring(raw)
    except (ET.ParseError,ValueError,LookupError):
        raise ValueError(_UNAVAILABLE) from None
    claimed, machine = root.get('claimed'), root.get('machineIdentifier')
    require(root.tag=='MediaContainer' and claimed in ('0','1') and machine, _UNAVAILABLE)
    version = root.get('version','')
    revision = hashlib.blake2s((cid+':'+machine).encode(),key=_KEY).hexdigest()
    return dict(claimed=claimed=='1',revision=revision,
                version=version if re.fullmatch(r'[0-9][0-9A-Za-z._-]{0,80}',version) else '')


def status(stack):
    return _identity(_container(stack))


def claim(stack, body):
    code = body.get('claimCode')
    require(isinstance(code,str) and re.fullmatch(r'claim-[A-Za-z0-9_-]{12,128}',code),
            'Paste a fresh claim code from plex.tv/claim.')
    cid = _container(stack)
    before = _identity(cid)
    require(not before['claimed'], 'Plex already belongs to an account. Manage it in Plex.')
    require(before['revision']==body.get('revision'), 'Plex changed. Reopen the Plex account screen.')
    require(_request(cid, code)==b'200', _FAILED)
    after = _identity(cid)
    require(after['claimed'] and after['revision']==before['revision'], _FAILED)
    print('Plex is linked. Open Plex to finish choosing your libraries.')
    if stack.env['PMSTAG']=='beta':
        print('Restart Plex when convenient to check for Plex Pass releases.')
