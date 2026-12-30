import argparse
import concurrent.futures as futures
from concurrent.futures.process import BrokenProcessPool
import datetime
import shutil
import time
from collections import Counter,defaultdict,deque
from contextlib import contextmanager
from common import *
import download
from process import process,location

WORK=PDF_CACHE/'bulk'
CONTROL=ROOT/'data/bulk_control.json'
NET=ROOT/'logs/bulk_download.jsonl'
CPU=ROOT/'logs/bulk_process.jsonl'
MON=ROOT/'logs/bulk_progress.jsonl'
STATE=ROOT/'logs/bulk_status.json'
GIB=1024**3

@contextmanager
def exclusive():
    WORK.mkdir(exist_ok=True,parents=True)
    with (WORK/'collector.lock').open('a+b') as stream:
        if not stream.tell():
            stream.write(b'\0')
            stream.flush()
        stream.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(stream.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(stream.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as exc:
            raise SystemExit('Cannot lock the collector. Check whether another batch is running.') from exc
        yield

def commands():
    cfg={'max_tier':2,'disk_floor':10,'limit':30000,'halt':False,'until':'','gap':2,'sources':8,'avoid':[]}
    if CONTROL.exists():cfg.update(read(CONTROL))
    return cfg

def run(args):
    WORK.mkdir(exist_ok=True,parents=True)
    PAPER_STORE.mkdir(exist_ok=True,parents=True)
    for k in ['OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS']:os.environ[k]='1'
    os.environ.setdefault('LLMIMAGE_COMPACT','1')
    attempts=defaultdict(set)
    if NET.exists() and not args.retry:
        for item in rows(NET):
            for e in item.get('errors',[]):
                if e.get('error')!='host cooling down':attempts[item['id']].add(e['url'])
    if (ROOT/'logs/pilot.jsonl').exists():
        for item in rows(ROOT/'logs/pilot.jsonl'):
            for e in item.get('errors',[]):
                if e.get('error')=='size limit':attempts[item['id']].add(e['url'])
    done={p.stem for p in (ROOT/'data/records').glob('*/*.json')}
    redo={item['id']:item for item in rows(args.repairs)} if args.repairs else {}
    backlog=deque()
    lanes=defaultdict(deque)
    counts=Counter()
    review=PDF_CACHE/'review'
    review.mkdir(exist_ok=True,parents=True)
    reserved=sum(p.stat().st_size for p in review.glob('*.pdf'))
    net_jobs={}
    cpu_jobs={}
    hosts=Counter()
    denied=set(commands().get('disabled',[]))
    failures=Counter()
    download.MAX_BYTES=args.max_mb*1024**2
    def enqueue(row,front=False):
        for url in row['pdfs']:
            if url in attempts[row['id']]:continue
            host=download.domain(url)
            if host in denied:continue
            lane=lanes[host]
            if front:lane.appendleft((row,url))
            else:lane.append((row,url))
            return
        counts['no_more_routes']+=1
    for pid,item in redo.items():
        prior=read(location(pid))['paper']
        enqueue({**item,'pdfs':[prior['pdf']],'tier':0})
    for r in rows(args.manifest):
        if r['id'] in done:
            counts['existing']+=1
        elif (WORK/(r['id']+'.pdf')).is_file() and (WORK/(r['id']+'.json')).is_file():
            backlog.append(r)
        else:enqueue(r)
    print(download.stamp(),'ready',dict(counts),len(backlog),{k:len(v) for k,v in lanes.items()},flush=True)
    t0=time.monotonic()
    last=0
    lastctl=0
    low_since=None
    reason=''
    pool=futures.ProcessPoolExecutor(max_workers=args.workers)
    with futures.ThreadPoolExecutor(max_workers=10) as network:
        while True:
            now=time.monotonic()
            if now-lastctl>5:
                cfg=commands()
                room=min(shutil.disk_usage(PAPER_STORE).free,shutil.disk_usage(WORK).free)/GIB
                if shutil.disk_usage(ROOT).free<2*GIB:reason='metadata_storage'
                if cfg['halt']:reason='halt'
                if cfg.get('until') and download.stamp()>=cfg['until']:reason='time'
                if counts['ok']>=(args.limit or cfg['limit']):reason='quota'
                if room<cfg['disk_floor']:
                    if low_since is None:low_since=now
                    if room<6 or now-low_since>=cfg.get('storage_grace',600):reason='storage'
                else:low_since=None
                lastctl=now
            if now-last>90 or reason and not backlog and not net_jobs and not cpu_jobs:
                state=dict(at=download.stamp(),elapsed=round(now-t0),counts=dict(counts),sources=dict(hosts),deferred=sorted(denied),queue={k:len(v) for k,v in lanes.items() if v},free=round(room,2),backlog=len(backlog),reason=reason or ('low_space_pause' if low_since is not None else ''))
                save(STATE,state)
                log(MON,state)
                if last==0 or reason or int(now-t0)//600>int(last-t0)//600:
                    print(state['at'],dict(counts),state['free'],reason,flush=True)
                last=now
            if not reason and low_since is None and len(backlog)<15:
                busy={a[0] for a in net_jobs.values()}
                for host in sorted(list(lanes),key=lambda x:(hosts[x],x)):
                    if len(net_jobs)>=min(10,cfg['sources']):break
                    if host in busy or host in cfg.get('avoid',[]) or host in denied:continue
                    if room<cfg.get('priority_floor',0) and host in cfg.get('intervals',{}):continue
                    if download.NEXT[host]>now+0.02:continue
                    lane=lanes[host]
                    if not lane or lane[0][0]['tier']>cfg['max_tier']:continue
                    row,url=lane.popleft()
                    interval=max(cfg['gap'],cfg.get('intervals',{}).get(host,0))
                    job=network.submit(download.acquire,{**row,'pdfs':[url]},WORK,interval,args.timeout)
                    net_jobs[job]=(host,row,url)
            while backlog and len(cpu_jobs)<args.workers+2:
                row=backlog.popleft()
                try:
                    job=pool.submit(process,row,WORK,row['id'] in redo)
                    cpu_jobs[job]=row
                except BrokenProcessPool:
                    backlog.appendleft(row)
                    pool.shutdown(wait=True,cancel_futures=True)
                    pool=futures.ProcessPoolExecutor(max_workers=args.workers)
            jobs=list(net_jobs)+list(cpu_jobs)
            if not jobs:
                if reason:break
                if low_since is not None:
                    time.sleep(5)
                    continue
                waiting=[h for h,v in lanes.items() if v and h not in denied and h not in cfg.get('avoid',[]) and v[0][0]['tier']<=cfg['max_tier']]
                if not waiting:
                    reason='depleted'
                    continue
                if room<cfg.get('priority_floor',0) and all(h in cfg.get('intervals',{}) for h in waiting):
                    time.sleep(5)
                    continue
                time.sleep(.45)
                continue
            finished,_=futures.wait(jobs,timeout=.6,return_when=futures.FIRST_COMPLETED)
            for job in finished:
                if job in net_jobs:
                    host,row,url=net_jobs.pop(job)
                    pid=row['id']
                    try:result=job.result()
                    except Exception as exc:
                        result=dict(id=pid,errors=[dict(url=url,error=repr(exc)[:300])],time=download.stamp())
                    log(NET,result)
                    hosts[host]+=1
                    if pid in redo and 'pdf' in result and read(location(pid))['paper']['sha256']!=result['sha256']:
                        counts['different_version']+=1
                        log(CPU,dict(id=pid,status='different_version',time=download.stamp()))
                    elif 'pdf' in result:
                        counts['fetched']+=1
                        counts['bytes']+=result['bytes']
                        backlog.append(row)
                    else:
                        counts['failed_urls']+=1
                        attempts[pid].add(url)
                        if download.FAILS[host]>=4 or sum(1 for e in result['errors'] if '403' in e['error']) and download.FAILS[host]>=2:
                            denied.add(host)
                            while lanes[host]:
                                other,_=lanes[host].popleft()
                                enqueue(other)
                        enqueue(row,front=row['tier']==0)
                else:
                    row=cpu_jobs.pop(job)
                    pid=row['id']
                    try:result=job.result()
                    except Exception as exc:
                        failures[pid]+=1
                        if failures[pid]<2:
                            backlog.appendleft(row)
                            continue
                        result=dict(id=pid,status='error',error=repr(exc),time=download.stamp())
                    log(CPU,result)
                    status=result['status']
                    counts[status]+=1
                    for k in ['count','main','size']:counts[k]+=result.get(k,0)
                    if not args.keep_pdfs and status!='error' and location(pid).is_file() and re.fullmatch(r'L[a-f0-9]{10}',pid):
                        doc=read(location(pid))
                        pdf=WORK/(pid+'.pdf')
                        if doc['paper']['sha256']==read(WORK/(pid+'.json'))['sha256'] and len(doc['images'])==result.get('count',len(doc['images'])) and pdf.resolve().parent==WORK.resolve():
                            try:
                                if status in ('no_figure','title_or_author') and pdf.exists() and reserved+pdf.stat().st_size<=args.review_mib*1024**2:
                                    count=pdf.stat().st_size
                                    save(review/(pid+'.json'),read(WORK/(pid+'.json')))
                                    pdf.replace(review/pdf.name)
                                    counts['for_review']+=1
                                    reserved+=count
                                else:pdf.unlink(missing_ok=True)
                            except OSError:counts['cache_locked']+=1
    pool.shutdown(wait=True)
    print(download.stamp(),'finished',reason,dict(counts),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--manifest',type=Path,default=next((ROOT/'data'/k for k in ('work_v7.jsonl','work_v6.jsonl') if (ROOT/'data'/k).is_file()),ROOT/'data/work.jsonl'))
    p.add_argument('--workers',type=int,default=2)
    p.add_argument('--timeout',type=int,default=54)
    p.add_argument('--max-mb',type=int,default=60)
    p.add_argument('--review-mib',type=int,default=70)
    p.add_argument('--keep-pdfs',action='store_true')
    p.add_argument('--retry',action='store_true')
    p.add_argument('--repairs',type=Path)
    p.add_argument('--limit',type=int)
    p.add_argument('--until',type=datetime.datetime.fromisoformat)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--status',action='store_true')
    mode.add_argument('--pause',action='store_true')
    mode.add_argument('--resume',action='store_true')
    args=p.parse_args()
    if args.status:
        print(js(dict(latest=read(STATE) if STATE.exists() else None,control=commands(),freeGiB=round(shutil.disk_usage(ROOT).free/GIB,2))))
    elif args.pause:
        save(CONTROL,{**commands(),'halt':True})
        print('Pause requested. Current downloads and rendering will finish.')
    else:
        if not args.manifest.is_file():p.error('Provide a local queue with --manifest')
        if args.limit is not None and args.limit<1:p.error('--limit must be positive')
        if args.until and not args.until.tzinfo:p.error('--until needs a UTC offset')
        with exclusive():
            if args.resume or args.until:
                cfg=commands()
                if args.resume:cfg['halt']=False
                if args.until:cfg['until']=args.until.astimezone(datetime.timezone.utc).isoformat(timespec='seconds')
                save(CONTROL,cfg)
            run(args)
