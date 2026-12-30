import argparse
import datetime
import gzip
import hashlib
import json
import os
import re
import sys
import zipfile
from pathlib import Path
from collections import Counter
from verify import entry
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from common import save,read,js
from download import stamp

def sha(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()

def sources():
    names=['README.md','README.en.md','LICENSE','.gitignore','.gitattributes','requirements.txt','build.py','catalog/author_copies.jsonl','catalog/early_papers.jsonl']
    for name in names:yield ROOT/name
    for name,globs in [('src',['*.py']),('tools',['*.py','*.cjs']),('web',['*.js','*.svg','*.css','*.html','_headers']),('docs',['*.md','previews/*.webp']),('catalog',['*.json','*.gz','*.md','*.csv']),('sample/catalog',['*.gz','*.json'])]:
        for glob in globs:
            yield from (ROOT/name).glob(glob)
    for fid in read(ROOT/'catalog/summary.json')['picks'][:9]:
        image=ROOT/'catalog/lead'/(fid+'.webp')
        if image.is_file():yield image
    with gzip.open(ROOT/'sample/catalog/catalog.jsonl.gz','rt',encoding='utf8') as f:
        emitted=set()
        for line in f:
            doc=json.loads(line)
            pid=doc['p']['id']
            for g in doc['figs']:
                for ext in ('.webp','.t.webp'):
                    yield ROOT/'sample/media/papers'/pid[1:3]/pid/(g['id']+ext)
            for t in doc['talks']:
                for page in t['pages']:
                    for key in ('src','thumb'):
                        file=ROOT/'sample'/page[key]
                        if file in emitted:continue
                        emitted.add(file)
                        yield file

def archive(dest):
    tmp=dest.with_suffix('.part')
    entries=sorted(set(sources()))
    with zipfile.ZipFile(tmp,'w',compression=zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in entries:
            if not p.resolve().is_relative_to(ROOT) or p.is_symlink():raise ValueError(p)
            name=p.relative_to(ROOT).as_posix()
            if p.stat().st_size>=99*2**20:raise ValueError('Split before release '+name)
            content=p.read_bytes()
            if p.suffix not in ('.webp','.gz') and re.search(rb'(?i)(?:[A-Z]:[\\/]Users[\\/]|[/]Users[/][^/]+/|PRIVATE KEY-{5}|ghp_[A-Za-z0-9]{30,}|\.codex[\\/]|(?:192\.168\.|10\.214\.)\d{1,3}\.)',content):raise ValueError('Check source '+name)
            info=zipfile.ZipInfo('source/'+name,(2026,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_STORED if p.suffix in ('.webp','.gz') else zipfile.ZIP_DEFLATED
            z.writestr(info,content)
    with zipfile.ZipFile(tmp) as z:
        if (bad:=z.testzip()) is not None:raise ValueError(bad)
        if len(z.namelist())!=len(entries):raise ValueError('Source archive')
    tmp.replace(dest)
    return dict(files=len(entries),bytes=dest.stat().st_size,sha256=sha(dest))

def summary(folder,require,offline=None):
    cfg=entry(folder,'config')
    receipt=ROOT/'logs'/('check-'+cfg['rev']+'.json')
    status=read(receipt)
    if cfg['stats']!=status['stats'] or (require and status['decode']!='full') or status['index_sha256']!=sha(folder/'index.html'):
        raise ValueError('Verify this build before packaging')
    save(folder.parent/(folder.name+'-checks.json'),json.dumps(status,ensure_ascii=False,indent=2)+'\n')
    out=folder.parent/(folder.name+'-sha256.txt')
    tmp=out.with_suffix('.part')
    n=0
    total=0
    largest=0
    with tmp.open('w',encoding='utf8',newline='\n') as stream:
        for file in sorted(folder.rglob('*')):
            if not file.is_file():continue
            if file.is_symlink() or not file.resolve().is_relative_to(folder) or file.suffix=='.part':raise ValueError(file)
            name=file.relative_to(folder).as_posix()
            size=file.stat().st_size
            if name.startswith('v/') and not name.startswith(cfg['base']) and not name.endswith(('/app.js','/app.js.gz','/asset.js','/asset.js.gz')):raise ValueError('Remove stale files '+name)
            if not (name.startswith(('v/','media/','b/')) or name in ('index.html','index.html.gz','_headers','404.html','image.html','image.html.gz')):raise ValueError(name)
            if name.endswith('.gz') and gzip.decompress(file.read_bytes())!=file.with_suffix('').read_bytes():raise ValueError(name)
            if offline is not None:
                payload=file.read_bytes()
                digest=hashlib.sha256(payload).hexdigest()
                entry_name='LLMImage-'+folder.parent.name+'/'+name
                info=zipfile.ZipInfo(entry_name,(2026,1,1,0,0,0))
                info.compress_type=zipfile.ZIP_STORED if file.suffix in ('.webp','.gz') else zipfile.ZIP_DEFLATED
                offline.writestr(info,payload)
            else:
                digest=sha(file)
            stream.write(digest+'  '+name+'\n')
            n+=1
            total+=size
            largest=max(largest,size)
            if n%20000==0:print('manifest',n,flush=True)
    tmp.replace(out)
    if cfg.get('packs') and (largest>25*2**20 or n>20000):raise ValueError('Free tier limits')
    return dict(revision=cfg['rev'],files=n,bytes=total,largest=largest,digest=sha(out),media_checks=status['decode'],packed=bool(cfg.get('packs')))

def offline_archive(path):
    file=path/('LLMImage-'+path.name+'-offline.zip')
    tmp=file.with_suffix('.zip.part')
    with zipfile.ZipFile(tmp,'w',allowZip64=True) as z:
        site=summary(path/'site',True,z)
    expected={row[66:]:row[:64] for row in (path/'site-sha256.txt').read_text(encoding='utf8').splitlines()}
    with zipfile.ZipFile(tmp) as z:
        prefix='LLMImage-'+path.name+'/'
        if len(z.infolist())!=site['files'] or len(expected)!=site['files']:raise ValueError('Archive file count')
        for info in z.infolist():
            if not info.filename.startswith(prefix):raise ValueError(info.filename)
            if hashlib.sha256(z.read(info)).hexdigest()!=expected.pop(info.filename[len(prefix):]):raise ValueError(info.filename)
        if expected:raise ValueError('Archive incomplete')
    tmp.replace(file)
    return site,dict(name=file.name,files=site['files'],bytes=file.stat().st_size,sha256=sha(file))

def publish(label,plan_only=False,existing_source=False,release_root=None,offline=False):
    if not re.fullmatch('[a-zA-Z0-9_-]{1,65}',label):raise ValueError(label)
    base=(release_root or ROOT/'release').resolve(strict=True)
    path=(base/label).resolve(strict=True)
    if path.parent!=base or path.name!=label:raise ValueError(path)
    for folder in (path/'site',path/'pages'):
        if folder.resolve(strict=True)!=folder or not (folder/'404.html').is_file():raise ValueError('Missing release or custom 404 page '+str(folder))
    audit=read(ROOT/'catalog/audit.json')
    a=entry(path/'site','config')
    b=entry(path/'pages','config')
    if not a['stats']==b['stats']==audit['stats']:raise ValueError('Different snapshots')
    if a.get('packs') or not b.get('packs'):raise ValueError('Release types')
    plan=path/'pages-plan.json.gz'
    if len(json.loads(gzip.decompress(plan.read_bytes())))!=b['packs']:raise ValueError('Bundle manifest')
    if existing_source:
        data=path/'source.zip'
        with zipfile.ZipFile(data) as z:
            if z.testzip() or json.loads(z.read('source/catalog/audit.json'))!=audit:raise ValueError('Source version')
            package=dict(files=len(z.namelist()),bytes=data.stat().st_size,sha256=sha(data))
    else:package=archive(path/'source.zip')
    print('source',package,flush=True)
    if offline:
        site,bundle=offline_archive(path)
        print('offline',bundle,flush=True)
    else:
        site=summary(path/'site',True)
    print('site',site,flush=True)
    if not plan_only:
        pages=summary(path/'pages',True)
        print('pages',pages,flush=True)
    else:pages=dict(revision=b['rev'],packed=True,requires_assembly=True)
    release=dict(label=label,at=stamp(),stats=a['stats'],years=audit['years'],source=package,site=site,pages=pages,packs=b['packs'],plan_sha256=sha(plan),coverage=audit['outcomes'])
    if offline:release['offline']=bundle
    save(path/'release.json',json.dumps(release,ensure_ascii=False,indent=2)+'\n')
    names=['source.zip','release.json','site-sha256.txt','site-checks.json','pages-plan.json.gz']
    if not plan_only:names+=['pages-sha256.txt','pages-checks.json']
    checks=''.join(sha(path/k)+'  '+k+'\n' for k in names)
    if offline:checks+=bundle['sha256']+'  '+bundle['name']+'\n'
    save(path/'SHA256SUMS.txt',checks)
    save(base/'LATEST.json',json.dumps(release,ensure_ascii=False,indent=2)+'\n')
    print('Ready',label,flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('label')
    ap.add_argument('--plan-only',action='store_true')
    ap.add_argument('--existing-source',action='store_true')
    ap.add_argument('--offline',action='store_true')
    ap.add_argument('--release-root',type=Path)
    args=ap.parse_args()
    publish(args.label,args.plan_only,args.existing_source,args.release_root,args.offline)
