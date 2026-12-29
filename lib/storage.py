"""Read mounted storage only. Never partition, format, mount or modify fstab."""
import json
import os
from pathlib import Path
import shutil
import subprocess
from settings import PATHS, require

LABELS = {'DLDIR':'Downloads','TVDIR':'TV shows','MOVIEDIR':'Movies','MUSICDIR':'Music','MISCDIR':'Other media'}


def drives(identities=None):
    raw = subprocess.check_output(['findmnt','--json','--list','-o','TARGET,FSTYPE,OPTIONS,SOURCE,UUID'],
                                  text=True,timeout=10)
    found={}
    for entry in json.loads(raw)['filesystems']:
        target=entry['target']
        if not target.isprintable() or not target.startswith(('/media/','/mnt/','/srv/','/run/media/','/home/')):
            continue
        path=Path(target)
        if entry['fstype'] in ('overlay','autofs','tmpfs','squashfs','proc','sysfs','nsfs'):
            continue
        if not path.is_dir() or not os.access(path,os.R_OK|os.X_OK):
            continue
        try:
            free=shutil.disk_usage(path).free
        except OSError:
            continue
        mode='read only' if 'ro' in entry['options'].split(',') or not os.access(path,os.W_OK) else 'writable'
        if identities is not None:
            identities[target]=entry['uuid'] or entry['source']
        found[target]=f"{free/(2**30):.1f} GiB free · {entry['fstype']} · {mode}"
    return found


def listing():
    mounts=drives()
    for name,detail in mounts.items():
        print(f'{name}  {detail}')
    if not mounts:
        print('No additional mounted media disks found. Local folders and manual paths are available.')
    print('Only mounted folders are listed. Mediabox does not mount or format disks.')


def choose(env, new, pick, ask, resolve):
    options={'keep':'Use the local content folder' if new else 'Keep current paths',
             'single':'One parent folder for media and downloads',
             'custom':'Set each path separately (multiple disks)'}
    identities={}
    mounts=drives(identities)
    if mounts:
        options['disk']='Choose a mounted drive by path and free space'
    layout=pick('Where is your media?', options)
    if layout=='keep':
        return
    if layout in ('single','disk'):
        if layout=='disk':
            default=pick('Choose a mounted library drive',mounts)
        else:
            default=str(Path(env['MOVIEDIR']).parent)
        base=ask('Full path to the library parent folder',default)
        try:
            paths=resolve(base)
            if layout=='disk':
                require(all(Path(path).is_relative_to(default) for path in paths.values()),
                        'Choose a folder on the selected disk or use manual paths.')
            env.update(paths)
            if layout=='disk':
                return {key:[default,identities[default]] for key in PATHS}
            return
        except ValueError as e:
            print(e)
            if pick('Choose individual paths instead?',{'edit':'Choose folders','keep':'Keep original paths'})!='edit':
                return
    selected={}
    for key in PATHS:
        default=env[key]
        if mounts:
            choice=pick(LABELS[key],{'keep':'Keep '+default,'enter':'Enter a different path',**mounts})
            if choice=='keep':
                continue
            if choice in mounts:
                try:
                    default=resolve(choice, keys=(key,))[key]
                except ValueError as exc:
                    print(exc)
                    default=''
                selected[key]=[choice,identities[choice]]
        target=Path(ask(LABELS[key]+' folder',default)).expanduser()
        require(target.is_absolute() and '..' not in target.parts and target!=Path('/'), 'Use an absolute content directory.')
        if key in selected:
            require(target.is_relative_to(selected[key][0]), 'The folder must be on the selected disk.')
        env[key]=str(target)
    return selected
