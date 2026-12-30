"""Bounded snapshots of running app containers. No resident collector or outside traffic."""
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import re
import socket
import statistics
import subprocess
import time
from settings import ROOT, project_root, addresses, atomic, require


def mib(value):
    match = re.fullmatch(r'([\d.]+)\s*([kmgt]?)i?b',value.strip(),re.I)
    require(match, 'Unexpected Docker memory units.')
    return float(match[1]) * 1024 ** (' kmgt'.index(match[2].lower() or ' ') - 2)


def latency(service,host,port):
    """Measure just the local published TCP port. Never send authentication data."""
    start=time.monotonic()
    try:
        with socket.create_connection((host,port),timeout=1):
            return service,(time.monotonic()-start)*1000
    except OSError:
        return service,None


def sample(ids,ports):
    out=subprocess.check_output(['docker','stats','--no-stream','--no-trunc','--format','{{json .}}',*ids],
                                text=True,timeout=25)
    result={}
    for line in out.splitlines():
        data=json.loads(line)
        cid=data['ID']
        require(cid in ids,'Docker statistics returned a different container.')
        result[ids[cid]]={'cpu':float(data['CPUPerc'].strip('%')),
                          'memory':mib(data['MemUsage'].split('/')[0]),'tcp':None}
    require(set(result)==set(ids.values()),'Incomplete statistics. Check for restarting apps.')
    with ThreadPoolExecutor(max_workers=6) as pool:
        for name,ms in pool.map(lambda row:latency(*row),ports):
            result[name]['tcp']=ms
    return result


def collect(stack,apps,count=3,stage='manual'):
    require(1<=count<=10,'Choose 1 to 10 samples.')
    require(addresses().get(stack.env['IP_ADDRESS'])==stack.env['CIDR_ADDRESS'],'LAN changed. Review settings before benchmarking.')
    model=stack.model()
    project=stack.env['COMPOSE_PROJECT_NAME']
    lines=subprocess.check_output(['docker','ps','--no-trunc','--format',
        '{{.ID}} {{.Label "com.docker.compose.service"}}',
        '--filter','label=com.docker.compose.project='+project,
        '--filter','label=com.docker.compose.project.working_dir='+str(project_root(ROOT))],text=True,timeout=12)
    ids=dict(line.split() for line in lines.splitlines())
    require(len(ids)==len(stack.ids) and set(ids.values())==set(stack.ids),
            'Start all selected applications before benchmarking.')
    ports=[]
    moved = json.loads(stack.env.get('MB_PORTS','{}'))
    for name,svc in model.items():
        web_port = str(moved.get(name,apps[name].get('port')))
        for port in svc.get('ports',[]):
            if port.get('protocol','tcp')=='tcp' and str(port['published'])==web_port:
                host=port['host_ip']
                require(host in (stack.env['IP_ADDRESS'],'127.0.0.1'),'Expected a local service port.')
                ports.append((name,host,int(port['published'])))
                break
    values=defaultdict(list)
    for _ in range(count):
        for name,reading in sample(ids,ports).items():
            values[name].append(reading)
    result={'project':project,'sampled':datetime.now(timezone.utc).isoformat(),
            'samples':count,'stage':stage,'apps':{}}
    print(f'\nPerformance · {stage} · {count} sample(s) · average CPU and memory')
    print(f'{"Service":18} {"CPU %":>8} {"MiB":>9} {"Peak MiB":>10} {"TCP ms":>10}')
    for name in sorted(values):
        points=values[name]
        tcp=[p['tcp'] for p in points if p['tcp'] is not None]
        mem=[p['memory'] for p in points]
        stats=dict(cpu_pct=round(statistics.mean(p['cpu'] for p in points),2),
                   memory_mib=round(statistics.mean(mem),2),peak_mib=round(max(mem),2),
                   tcp_ms=round(statistics.median(tcp),2) if tcp else None,
                   tcp_samples=len(tcp))
        result['apps'][name]=stats
        probe=any(row[0]==name for row in ports)
        elapsed=str(stats['tcp_ms']) if tcp else ('pending' if probe else '—')
        print(f"{name:18} {stats['cpu_pct']:8.2f} {stats['memory_mib']:9.1f} {stats['peak_mib']:10.1f} {elapsed:>10}")
    used=sum(x['memory_mib'] for x in result['apps'].values())
    result['total_mib']=round(used,2)
    print(f'Combined container memory {used:.1f} MiB. TCP measures local connection time only.')
    path=project_root(ROOT)/'.benchmark.json'
    if path.is_file() and not path.is_symlink() and path.stat().st_size<1000000:
        try:
            prev=json.loads(path.read_text())
            if prev['project']==project and set(prev['apps'])==set(values) and prev['stage']==stage:
                print(f"Memory change vs previous {stage} sample {used-prev['total_mib']:+.1f} MiB")
        except (OSError,ValueError,KeyError,TypeError):
            pass
    atomic(path,json.dumps(result,indent=2)+'\n')
    if stage=='startup':
        print('Startup activity can be high. Run benchmark again after scans finish.')
    return result


def startup(stack,apps):
    try:
        collect(stack,apps,count=1,stage='startup')
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,subprocess.SubprocessError) as exc:
        print(f'Apps are installed. Initial benchmark unavailable ({type(exc).__name__}). Run benchmark later.')
