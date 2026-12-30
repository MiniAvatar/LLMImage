import argparse
import concurrent.futures
import datetime
import shutil
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter, defaultdict
from common import *

HOSTS = set('openreview.net proceedings.iclr.cc raw.githubusercontent.com aclanthology.org proceedings.neurips.cc papers.nips.cc ojs.aaai.org www.ijcai.org ijcai.org openaccess.thecvf.com proceedings.mlr.press arxiv.org www.arxiv.org www.jmlr.org jmlr.org www.vldb.org vldb.org www.usenix.org dl.acm.org www.aclweb.org aclweb.org www.aaai.org papers.neurips.cc'.split())
LOCKS = defaultdict(threading.Lock)
HOSTS.add('www.ndss-symposium.org')
REPOSITORIES=set('pmc.ncbi.nlm.nih.gov dr.ntu.edu.sg ink.library.smu.edu.sg scholars.cityu.edu.hk opus.lib.uts.edu.au eprints.gla.ac.uk ora.ox.ac.uk researchportal.bath.ac.uk researchers.mq.edu.au orbilu.uni.lu eprints.whiterose.ac.uk orca.cardiff.ac.uk hal.science chenxy99.github.io iris.uniroma1.it dspace.mit.edu'.split())
REPOSITORIES.update('fi.ee.tsinghua.edu.cn pure.uva.nl opanhw.github.io zenodo.org vtechworks.lib.vt.edu hss-opus.ub.ruhr-uni-bochum.de edepot.wur.nl'.split())
REPOSITORIES.add('xianweiz.github.io')
REPOSITORIES.add('dropbox.com')
AUTHOR_SITES={'mn.cs.tsinghua.edu.cn','mael-zys.github.io'}
AUTHOR_SITES.update('cs.emory.edu downloads.webis.de dei.unipd.it cdn.amazon.science zubiaga.org johannetrippas.com oro.open.ac.uk cs.cmu.edu'.split())
AUTHOR_SITES.update('chauff.github.io wsp-lab.github.io strathprints.strath.ac.uk mdds.net.technion.ac.il hexiangnan.github.io home.cse.ust.hk'.split())
AUTHOR_SITES.add('cs.stanford.edu')
REPOSITORIES.update(AUTHOR_SITES)
HOSTS.update(REPOSITORIES)
HOSTS.update('www.'+host for host in AUTHOR_SITES)
HOSTS.add('www.dropbox.com')
HOSTS.add('ieeexplore.ieee.org')
NEXT = defaultdict(float)
FAILS = Counter()
MAX_BYTES = 45*1024*1024
def domain(url):
    parsed=urllib.parse.urlsplit(url)
    if parsed.scheme!='https' or parsed.hostname not in HOSTS or parsed.port or parsed.username:
        raise ValueError('outside approved source list')
    if parsed.hostname=='raw.githubusercontent.com' and not parsed.path.startswith('/mlresearch/'):
        raise ValueError('not a proceedings file')
    if parsed.hostname.removeprefix('www.')=='dropbox.com':
        if not re.fullmatch(r'/scl/fi/[a-zA-Z0-9_-]+/[A-Za-z0-9_.-]+\.pdf',parsed.path):raise ValueError('not a public paper link')
    if parsed.hostname.removeprefix('www.') in {'dropbox.com',*AUTHOR_SITES}:
        links=ROOT/'catalog/author_copies.jsonl'
        if not any(url in r.get('added_pdfs',[]) for r in rows(links)):raise ValueError('paper link not verified')
    return parsed.hostname.removeprefix('www.')

class SourceRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        target=urllib.parse.urlsplit(newurl)
        previous=urllib.parse.urlsplit(req.full_url)
        if target.scheme=='https' and target.port is None and not target.username and (target.hostname or '').endswith('.dropboxusercontent.com'):
            if (previous.hostname or '').endswith('.dropboxusercontent.com') or domain(req.full_url)=='dropbox.com':
                return super().redirect_request(req,fp,code,msg,headers,newurl)
        if domain(newurl)!=domain(req.full_url):raise ValueError('different source on redirect')
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def is_author(url):
    host=domain(url)
    return host=='arxiv.org' or host in REPOSITORIES

def stamp():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')

def fetch(url, interval, timeout):
    host=domain(url)
    gap=max(interval,3.3 if host=='arxiv.org' else 1.5 if host=='openreview.net' else 0.9)
    with LOCKS[host]:
        wait=NEXT[host]-time.monotonic()
        if wait>15:
            raise ValueError('host cooling down')
        if wait>0:time.sleep(wait)
        NEXT[host]=time.monotonic()+gap
        req=urllib.request.Request(url,headers={'User-Agent':'LLMImage/1.0 (academic figure catalogue; public papers)','Accept':'application/pdf, */*;q=0.2'})
        try:
            with urllib.request.build_opener(SourceRedirect).open(req,timeout=timeout) as response:
                size=int(response.headers.get('Content-Length') or '0')
                if size>MAX_BYTES: raise ValueError('size limit')
                data=response.read(MAX_BYTES+1)
                if len(data)>MAX_BYTES or b'%PDF-' not in data[:600] or b'%%EOF' not in data[-30000:]:
                    raise ValueError(f'incomplete or non-PDF response ({len(data)})')
                if size and size!=len(data):raise ValueError('truncated download')
                FAILS[host]=0
                return data
        except urllib.error.HTTPError as e:
            if e.code in (403,429,503,502,500):
                FAILS[host]+=1
                retry=e.headers.get('Retry-After','')
                delay=int(retry) if retry.isdecimal() else 90 if e.code==429 else 3*FAILS[host]
                if FAILS[host]>=4:delay=max(delay,1800)
                NEXT[host]=time.monotonic()+delay
            raise

def acquire(row, folder, interval=1.6, timeout=30, prev=None):
    pid=row['id']
    if not re.fullmatch(r'L[a-f0-9]{10}',pid): raise ValueError(pid)
    path=folder/(pid+'.pdf')
    meta=path.with_suffix('.json')
    if path.is_file() and meta.is_file() and read(meta)['bytes']==path.stat().st_size:
        return read(meta)
    errors=[]
    for url in row['pdfs']:
        if not url or (prev and url in prev):continue
        t0=time.monotonic()
        try:
            data=fetch(url,interval,timeout)
            sha=hashlib.sha256(data).hexdigest()
            result=dict(id=pid,pdf=url,sha256=sha,bytes=len(data),time=stamp(),elapsed=round(time.monotonic()-t0,2),errors=errors)
            save(path,data)
            save(meta,result)
            return result
        except Exception as exc:
            errors.append(dict(url=url,error=str(exc)[:240],elapsed=round(time.monotonic()-t0,2)))
    return dict(id=pid,time=stamp(),errors=errors)

def batch(args):
    files=list(rows(args.manifest))
    folder=ROOT/'cache'/args.label
    folder.mkdir(exist_ok=True,parents=True)
    out=ROOT/'logs'/(args.label+'.jsonl')
    pending=[r for r in files if not (folder/(r['id']+'.json')).is_file()]
    status=Counter()
    print(f'{len(files)} records, pending {len(pending)}',flush=True)
    t0=time.monotonic()
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        step=min(32,max(1,args.workers*2))
        for lo in range(0,len(pending),step):
            part=pending[lo:lo+step]
            if shutil.disk_usage(ROOT).free<args.reserve*1024**3+MAX_BYTES*len(part):raise SystemExit('storage floor')
            futures=[pool.submit(acquire,r,folder,args.gap,args.timeout) for r in part]
            for f in concurrent.futures.as_completed(futures):
                result=f.result()
                log(out,result)
                if 'pdf' in result:
                    status['ok']+=1
                    status['bytes']+=result['bytes']
                else:
                    status['failed']+=1
                    print('failed',result['id'],[e['error'] for e in result['errors']],flush=True)
                if (status['ok']+status['failed'])%10==0:
                    print(stamp(),dict(status),round(time.monotonic()-t0),flush=True)
    print(stamp(),'finished',dict(status),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('manifest',type=Path)
    p.add_argument('--label',default='pilot',choices=['pilot','supplement'])
    p.add_argument('--workers',type=int,default=4)
    p.add_argument('--gap',type=float,default=1.6)
    p.add_argument('--reserve',type=float,default=12)
    p.add_argument('--timeout',type=int,default=32)
    batch(p.parse_args())
