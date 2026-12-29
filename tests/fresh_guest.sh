#!/usr/bin/env bash
set -euo pipefail
test "$(id -u)" != 0
export PYTHONPATH=lib:tests
if [[ ${1:-} == reboot ]]; then
    python3 - <<'PY'
from compose_smoke import wait_for
from settings import read_env, ROOT
env=read_env(ROOT/'.env')
wait_for(env['IP_ADDRESS'],8096,'/System/Info/Public',b'"StartupWizardCompleted":true')
print('Server and wizard state survived a guest reboot')
PY
    ./mediabox.sh doctor
    exit
fi
./mediabox.sh status
python3 - <<'PY'
from compose_smoke import wait_for
from playback import check_playback
from settings import read_env, ROOT
import subprocess
env=read_env(ROOT/'.env')
host=env['IP_ADDRESS']
wait_for(host,8096,'/System/Info/Public',b'Version')
cid=subprocess.check_output(['docker','ps','-q','--filter','label=com.docker.compose.service=jellyfin'],text=True).strip()
check_playback(host,cid,env['MOVIEDIR'])
PY
./mediabox.sh backup --yes
./mediabox.sh doctor
