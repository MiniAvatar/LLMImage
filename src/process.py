import argparse
import os
import time
import shutil
import traceback
import concurrent.futures
from collections import Counter
from common import *
from semantics import alias, identity_score, flat, relevant, tasks, display_title
from download import stamp,is_author

evidence_file=ROOT/'catalog/verified_text.json'
reviewed_text=read(evidence_file) if evidence_file.exists() else {}
title_file=ROOT/'catalog/verified_titles.json'
reviewed_titles=read(title_file) if title_file.exists() else {}
excluded_digests=read(ROOT/'catalog/excluded_digests.json')

def location(pid):
    return ROOT/'data/records'/pid[1:3]/(pid+'.json')

def folder(pid):
    original=ROOT/'media/papers'/pid[1:3]/pid
    return original if original.is_dir() else PAPER_STORE/pid[1:3]/pid

def paperinfo(record,proof,path):
    import pymupdf as pdf
    pdf.TOOLS.mupdf_display_errors(False)
    pdf.TOOLS.mupdf_display_warnings(False)
    pid=record['id']
    if proof['id']!=pid or hashlib.sha256(path.read_bytes()).hexdigest()!=proof['sha256']:
        raise ValueError('sha256 mismatch')
    if proof['sha256'] in excluded_digests:raise ValueError('Excluded document '+pid)
    with pdf.open(path) as doc:
        if doc.needs_pass or len(doc)<3 or len(doc)>320:raise ValueError('unsupported PDF')
        lead='\n'.join(doc[i].get_text() for i in range(min(len(doc),3)))
        first=doc[0].get_text()
        title_page=1
        alternate=is_author(proof['pdf'])
        if alternate and re.search(r'White Rose Research Online URL|deposited via the University|repository cover page|institutional repository|university research portal',first[:1200],re.I):
            page2=doc[1].get_text()
            if max(identity_score(t,page2) for t in (record['title'],record.get('preprint_title') or ''))>=.95:
                first=page2
                title_page=2
        title=display_title(flat(record['title']))
        head=normalize(first[:2600])
        score=identity_score(title,first)
        names=record['authors']
        if isinstance(names,str):names=names.split(', ')
        authors=[flat(n) for n in names if n]
        matches=[n for n in authors if len(normalize(n))>=4 and normalize(n) in head]
        partial=[n for n in authors if len(normalize(n.split(' ')[-1]))>3 and normalize(n.split(' ')[-1]) in head]
        title_match='catalog'
        author_source='first_page' if title_page==1 else 'second_page_after_cover'
        if not matches and alternate and score>=.99 and len(authors)>=4:
            evidence=normalize(doc.metadata.get('author') or '')
            team=[n for n in authors if len(normalize(n))>5 and normalize(n) in evidence]
            if len(team)>=min(4,len(authors)):
                matches=team
                author_source='pdf_metadata'
        variation=record.get('preprint_title','') if alternate else record.get('published_title','')
        reviewed=reviewed_titles.get(pid)
        if reviewed and reviewed['sha256']==proof['sha256'] and record['source']==reviewed['source']:
            variation=reviewed['pdf_title']
            if normalize(variation) not in head or len(matches)<reviewed['matches']:raise ValueError('Different title or authors '+pid)
        if variation and (score<.96 or normalize(variation) in head[:420] and normalize(title) not in head[:420]) and len(matches)>=2:
            version_score=identity_score(variation,first)
            if version_score>=.99:
                title_match='verified_variant'
                score=version_score
        accepted=score>=.96 or score>=.88 and matches
        if alternate and (not matches and (not partial or score<.989)):accepted=False
        m=re.search(r'(?is)\babstract\b\s*[:.—-]?\s*(.{60,3000}?)(?=\n\s*(?:(?:1\.?|I\.?)\s*\n?\s*introduction|introduction|keywords|index terms|1\. [A-Z]|1\s*\n))',first)
        abstract=flat(record.get('abstract')) or (flat(re.sub(r'(?<=[a-z])-\s*\n([a-z])',r'\1',m.group(1))) if m else '')
        basis,term=relevant(title,abstract,lead[:9500])
        check=reviewed_text.get(pid)
        if check and check['sha256']==proof['sha256']:
            page=check['page']
            if check['term'] not in flat(doc[page-1].get_text()):raise ValueError('Missing reviewed term '+pid)
            basis,term='full_text',f"p. {page} · {check['term']}"
        why='ok' if accepted else 'title_or_author'
        if why=='ok' and basis=='review':why='relevance'
        if why=='ok' and re.search(r'\bwithdrawn\b',first[:350],re.I):why='withdrawn'
        if why=='ok' and (re.search(r'time[- ]series|temporal forecasting',title,re.I)):why='out_of_domain'
        base={k:record[k] for k in ('venue','year','source','doi','virtual','forum','arxiv','repo','record','evidence','track','publication_year','public_version','confidence','license','kind') if record.get(k)}
        if title_match=='verified_variant':base['pdf_title']=variation
        base.update(id=pid,title=title,authors=authors,alias=alias(title),tasks=tasks(title,abstract or lead[:2000]),pages=len(doc),sha256=proof['sha256'],pdf=proof['pdf'],bytes=proof['bytes'],acquired=proof['time'],version='author' if alternate else 'proceedings' if 'openreview.net' not in proof['pdf'] else 'openreview')
        return base,dict(status=why,score=score,title_match=title_match,authors=len(matches),author_source=author_source,partial=len(partial),basis=basis,term=term,abstract=abstract[:2800],head=flat(first[:700]))

def process(record,dirname,redo=False):
    pid=record['id']
    if not re.fullmatch(r'L[a-f0-9]{10}',pid):raise ValueError(pid)
    dst=location(pid)
    if dst.is_file() and not redo:
        return dict(id=pid,status='existing')
    base=Path(dirname)
    path=base/(pid+'.pdf')
    proof=read(base/(pid+'.json'))
    t=time.monotonic()
    try:
        paper,audit=paperinfo(record,proof,path)
        images=[]
        series=[]
        from crop import extract, VERSION
        if audit['status']=='ok':
            from vision import analyze
            target=folder(pid)
            scratch=ROOT/'tmp/stage'/pid if target.is_relative_to(ROOT) else PAPER_STORE/'.stage'/pid
            scratch.mkdir(exist_ok=True,parents=True)
            images=extract(path,pid,scratch)
            series=analyze(images,scratch,paper)
            if not images:audit['status']='no_figure'
            target.mkdir(exist_ok=True,parents=True)
            for im in images:
                for ext in ['.webp','.t.webp']:
                    name=im['id']+ext
                    (scratch/name).replace(target/name)
            if not any(scratch.iterdir()):scratch.rmdir()
        result=dict(paper=paper,audit=audit,images=images,series=series,version=VERSION)
        save(dst,result)
        return dict(id=pid,status=audit['status'],count=len(images),size=sum(im['size']+im['small'] for im in images),seconds=round(time.monotonic()-t,2),main=sum(1 for im in images if im.get('main')),time=stamp())
    except Exception as exc:
        return dict(id=pid,status='error',error=repr(exc),trace=traceback.format_exc()[-1100:],time=stamp())

def present(p):
    for base in dict.fromkeys((PDF_CACHE,ROOT/'cache')):
        for label in ('pilot','supplement','bulk','crop','review','restore'):
            source=base/label
            meta=source/(p['id']+'.json')
            if meta.is_file() and meta.with_suffix('.pdf').is_file():
                if p.get('sha256') and read(meta).get('sha256')!=p['sha256']:continue
                return source

def batch(args):
    jobs=[r for r in rows(args.manifest) if args.redo or not location(r['id']).exists()]
    stats=Counter()
    cutoff=time.monotonic()+args.follow
    sent=set()
    print(f'{len(jobs)} queued',flush=True)
    with concurrent.futures.ProcessPoolExecutor(max_workers=args.workers) as pool:
        while True:
            if shutil.disk_usage(ROOT).free<10*1024**3:raise SystemExit('storage floor')
            futures=[]
            for r in jobs:
                if r['id'] in sent:continue
                if source:=present(r):
                    futures.append(pool.submit(process,r,source,args.redo))
                    sent.add(r['id'])
            for future in concurrent.futures.as_completed(futures):
                result=future.result()
                log(ROOT/'logs/processing.jsonl',result)
                stats[result['status']]+=1
                for col in ('count','size','main'):stats[col]+=result.get(col,0)
                if result['status']!='ok':print(result,flush=True)
                elif stats['ok']%10==0:print(stamp(),dict(stats),flush=True)
            if len(sent)>=len(jobs) or time.monotonic()>=cutoff:break
            time.sleep(20)
    print('finished',dict(stats),len(jobs)-len(sent),'outstanding',flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('manifest',type=Path)
    p.add_argument('--workers',type=int,default=2)
    p.add_argument('--redo',action='store_true')
    p.add_argument('--follow',type=int,default=0)
    batch(p.parse_args())
