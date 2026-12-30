from pathlib import Path
import sys
import collections
import hashlib
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from common import read,rows,save,log
from download import stamp

def freeze():
    base=ROOT/'data/materials'
    reports=ROOT/'logs/materials'
    audit=read(reports/'audit.json')
    if audit['issues']:raise ValueError('Resolve audit issues')
    excluded={r['id'] for r in rows(base/'manual.jsonl') if r.get('exclude')}
    content=(base/'talks.jsonl').read_bytes()
    digest=hashlib.sha256(content).hexdigest()
    if audit.get('manifestSHA256')!=digest:raise ValueError('Inventory has changed since review')
    unavailable=set(audit.get('notForPublication',[]))
    entries=list(rows(base/'talks.jsonl'))
    discovered=collections.Counter()
    for r in entries:
        if r['id'] in excluded or r.get('notices') or r['cover']<1 or r['cover']>len(r['pages']):raise ValueError(r['id'])
        if any(p[k] in unavailable for p in r['pages'] for k in ('src','thumb')):raise ValueError('Unapproved file in '+r['id'])
        discovered[r['kind']]+=1
    for k,n in discovered.items():
        if audit['metrics'][k]['records']!=n:raise ValueError('Different snapshot')
    if (base/'talks.jsonl').read_bytes()!=content:raise ValueError('Conference inventory changed')
    save(base/'approved.jsonl',content)
    note=dict(time=stamp(),count=discovered,by_paper=audit['papers'],sha256=digest)
    log(reports/'frozen.jsonl',note)
    print(note,flush=True)

if __name__=='__main__':freeze()
