import argparse
import shutil
import time
from collections import Counter
from common import *
import download
from process import location,present

DIR=PDF_CACHE/'crop'
def load(items,hosts,gap,reserve):
    DIR.mkdir(parents=True,exist_ok=True)
    pending={}
    cfg=read(ROOT/'data/bulk_control.json')
    for key in items:
        pid=key.split('-')[0]
        if not re.fullmatch('L[0-9a-f]{10}',pid):raise ValueError(pid)
        if pid in pending:continue
        p=read(location(pid))['paper']
        host=download.domain(p['pdf'])
        if host not in hosts or present(p):continue
        cached=DIR/(pid+'.pdf')
        if cached.is_file() and hashlib.sha256(cached.read_bytes()).hexdigest()==p['sha256']:continue
        if host in cfg['disabled']:raise ValueError('Disabled '+host)
        pending[pid]=p
    counts=Counter()
    download.MAX_BYTES=60*1024**2
    for pid,p in pending.items():
        if shutil.disk_usage(DIR).free<reserve*1024**3:break
        host=download.domain(p['pdf'])
        if download.FAILS[host]>=2:continue
        pause=download.NEXT[host]-time.monotonic()
        if pause>max(gap,60):
            counts['deferred']+=1
            continue
        if pause>0:time.sleep(pause)
        if shutil.disk_usage(DIR).free<reserve*1024**3:break
        r=download.acquire(dict(id=pid,pdfs=[p['pdf']]),DIR,gap,55)
        valid=r.get('sha256')==p['sha256']
        if valid:valid=hashlib.sha256((DIR/(pid+'.pdf')).read_bytes()).hexdigest()==p['sha256']
        log(ROOT/'logs/recapture.jsonl',dict(time=download.stamp(),id=pid,verified=valid,origin=r))
        counts['verified' if valid else 'failed']+=1
        print(download.stamp(),pid,host,valid,r.get('bytes'),flush=True)
    print(dict(counts),flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('manifest',type=Path)
    ap.add_argument('hosts',nargs='+')
    ap.add_argument('--gap',type=float,default=6)
    ap.add_argument('--reserve',type=float,default=11)
    args=ap.parse_args()
    load(read(args.manifest),args.hosts,args.gap,args.reserve)
