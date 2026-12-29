#!/usr/bin/env bash
set -euo pipefail
test "$(id -u)" != 0
export PYTHONPATH=lib:tests
if [[ ${1:-} == reboot ]]; then
    test "$(cat .ci-boot)" != "$(cat /proc/sys/kernel/random/boot_id)"
    echo "Verified a different boot ID"
else
    cat /proc/sys/kernel/random/boot_id > .ci-boot
fi
mountpoint -q /mnt/media-test
grep -Fx "keep media" /mnt/media-test/Movies/existing.txt
./mediabox.sh status
python3 - "${1:-}" <<'PY'
from compose_smoke import wait_for
from playback import check_playback
from settings import read_env, ROOT
import subprocess, sys
env=read_env(ROOT/'.env')
assert [env[k] for k in ('MOVIEDIR','TVDIR','MUSICDIR')] == [
    '/mnt/media-test/Movies','/mnt/media-test/TVShows','/mnt/media-test/MP3']
host=env['IP_ADDRESS']
wait_for(host,8096,'/System/Info/Public',b'Version')
cid=subprocess.check_output(['docker','ps','-q','--filter','label=com.docker.compose.service=jellyfin'],text=True).strip()
check_playback(host,cid,env['MOVIEDIR'],ROOT,after_reboot=sys.argv[1]=='reboot',save_for_reboot=True)
PY
if [[ ${1:-} != reboot ]]; then
    ./mediabox.sh drives | grep -F "/mnt/media-test"
    ./mediabox.sh gpu-test --gpu none
    ./mediabox.sh benchmark --samples 2
    ./mediabox.sh backup --yes
    ./mediabox.sh backups
fi
./mediabox.sh doctor
