import gzip
import json
import os
import shutil
import sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from common import read,save,js

def stage(path):
    src=ROOT/path
    dest=ROOT/'sample'/path
    if not dest.resolve().is_relative_to(ROOT/'sample/media'):raise ValueError(path)
    if dest.exists() and (dest.samefile(src) or dest.read_bytes()==src.read_bytes()):return
    dest.parent.mkdir(exist_ok=True,parents=True)
    tmp=dest.with_suffix('.part')
    try:tmp.hardlink_to(src)
    except OSError:shutil.copyfile(src,tmp)
    tmp.replace(dest)

def demo():
    summary=read(ROOT/'catalog/summary.json')
    summary['demo']=True
    selected=set(summary['picks'])
    full={'L09a78ba68d','L1f404d1d82','L2a87d49418','L00e58836cf','L0695226e5d','L9512013190'}
    include=full|{x.split('-')[0] for x in selected}
    entries=[]
    with gzip.open(ROOT/'catalog/catalog.jsonl.gz','rt',encoding='utf8') as src:
        for line in src:
            doc=json.loads(line)
            p=doc['p']
            pid=p['id']
            if pid not in include:continue
            if pid not in full:
                doc['figs']=[g for g in doc['figs'] if g['id'] in selected]
                for g in doc['figs']:g.pop('family',None)
            p['count']=len(doc['figs'])
            p['main']=next((g['id'] for g in doc['figs'] if g.get('main')),'')
            doc['talks']=[t for t in doc['talks'] if t.get('rank') and (t['kind']=='poster' or t['pid'] in ('L00e58836cf','L03ef90e3f9'))]
            for g in doc['figs']:
                for ext in ('.webp','.t.webp'):stage(Path('media/papers')/pid[1:3]/pid/(g['id']+ext))
            for t in doc['talks']:
                for page in t['pages']:
                    for k in ('src','thumb'):stage(page[k])
            entries.append(doc)
    figures=[g for r in entries for g in r['figs']]
    shows=[t for r in entries for t in r['talks']]
    stats=dict(papers=len(entries),figures=len(figures),methods=sum(bool(r['p']['main']) for r in entries),posters=sum(t['kind']=='poster' for t in shows),slides=sum(t['kind']=='slides' for t in shows),pages=sum(len(t['pages']) for t in shows if t['kind']=='slides'),groups=sum(g.get('family')==g['id'] for g in figures),folded=sum(bool(g.get('family')) and g['family']!=g['id'] for g in figures),venues=len({r['p']['venue'] for r in entries}),picks=len(selected))
    if selected-{r['id'] for r in figures}:raise ValueError('Missing selection')
    summary['stats']=stats
    site=ROOT/'sample/catalog'
    save(site/'catalog.jsonl.gz',gzip.compress(''.join(js(x)+'\n' for x in entries).encode('utf8'),mtime=0))
    save(site/'summary.json',summary)
    print('Bundled sample',stats,flush=True)

if __name__=='__main__':demo()
