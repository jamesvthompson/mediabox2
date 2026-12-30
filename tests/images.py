"""Registry metadata checks only. Never starts a service or downloads its layers."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import subprocess
import time


def check(item):
    path,channel = item
    image = re.search(r"^    image: (\S+)", path.read_text(), re.M)[1].replace(chr(36)+'{PMSTAG}', channel)
    for delay in (0,5):
        time.sleep(delay)
        try:
            p = subprocess.run(['docker','buildx','imagetools','inspect',image],text=True,capture_output=True,timeout=45)
            if p.returncode == 0:
                return path.stem, True, image
            error = p.stderr.splitlines()[-1][:220] if p.stderr else 'no response'
        except subprocess.TimeoutExpired:
            error = 'timeout'
    return path.stem, False, image+' '+error


if __name__ == '__main__':
    files = sorted(p for p in Path('modules').glob('*.yml') if '-gpu' not in p.name)
    files = [(p,c) for p in files for c in (('latest','public','beta') if p.stem=='plex' else ('latest',))]
    failed = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        for module, success, info in pool.map(check,files):
            print('OK' if success else 'Unavailable', module, info, flush=True)
            if not success:
                failed.append(module)
    print(len(files)-len(failed),'of',len(files),'image manifests found')
    if failed:
        raise SystemExit('Unresolved image manifests: '+', '.join(failed))
