import argparse
from pathlib import Path
from common import *
from process import process, location
from download import acquire,stamp
import concurrent.futures as cf

def recover(row):
    pid=row['id']
    old=read(location(pid))['paper']
    base=ROOT/'cache/restore'
    meta=acquire({**row,'pdfs':[old['pdf']]},base,4.5,52)
    if 'pdf' not in meta:return dict(id=pid,status='download',detail=meta)
    if meta['sha256']!=old['sha256']:return dict(id=pid,status='version_changed',detail=meta)
    return dict(id=pid,status='fetched',detail=meta)
def run(args):
    jobs=list(rows(args.manifest))
    with cf.ThreadPoolExecutor(max_workers=3) as pool:
        for row,status in zip(jobs,pool.map(recover,jobs)):
            if status['status']=='fetched':
                status=process(row,ROOT/'cache/restore',True)
            print(status,flush=True)
            log(ROOT/'logs/restored.jsonl',status)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('manifest',type=Path)
    run(p.parse_args())
