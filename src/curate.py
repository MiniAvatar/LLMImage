import argparse
import csv
import io
import gzip
from collections import Counter, defaultdict
from common import *
from semantics import TASKS, tasks, display_title
from vision import KINDS, FORMS, MAIN
from refine import classify
from enrich import location as details_file, enrich, presentation_layouts
from dedup import apply as deduplicate
from screen import screen
import author_art

def skip_reason(g):
    flags=set(g['flags'])
    viz=g['visual']
    if not g['caption'] or len(g['caption'].strip())<12:return 'caption'
    if 'prose' in flags or 'weak' in flags and 'edge' in flags:return 'prose'
    if 'edge' in flags and 'side' in flags:return 'possible_clip'
    if g['quality']<.56:return 'boundary'
    if viz['ink']<.014 or viz['ink']>.98:return 'near_blank'
    if g['w']/g['h']>8.9:return 'shape'
    return ''

def collect(pilot=False):
    edits=read(ROOT/'catalog/edits.json')
    source_notes=read(ROOT/'catalog/figure_sources.json')
    evidence_file=ROOT/'catalog/verified_text.json'
    verified=read(evidence_file) if evidence_file.exists() else {}
    titles_file=ROOT/'catalog/verified_titles.json'
    titles=read(titles_file) if titles_file.exists() else {}
    authors_file=ROOT/'catalog/verified_authors.json'
    authors=read(authors_file) if authors_file.exists() else {}
    manual_groups=defaultdict(list)
    for group in edits.get('groups',[]):
        prefix=group[0].split('-')[0]
        if any(not key.startswith(prefix+'-') for key in group):raise ValueError('Cross-paper group')
        manual_groups[prefix].append(group)
    split=set(edits.get('split',[]))
    picks=read(ROOT/'catalog/curated.json')
    picked={r['id']:r for r in picks}
    allowed={r['id'] for r in rows(ROOT/'data/pilot.jsonl')} if pilot else None
    papers=[]
    failures=[]
    borderline=[]
    skipped=[]
    seen=defaultdict(dict)
    provenance=[]
    records=sorted((ROOT/'data/records').glob('*/*.json'))
    corrections={}
    artwork={} if pilot else author_art.projects()
    index_rows=ROOT/'data/index/candidates.jsonl'
    if index_rows.is_file():
        selected_ids={file.stem for file in records}|set(artwork)
        for row in rows(index_rows):
            if row.get('doi'):
                pid=identifier(row['title'])
                if pid in selected_ids:corrections[pid]=row
    pending=[]
    for file in records:
        if allowed is not None and file.stem not in allowed:continue
        info=details_file(file.stem)
        if not info.is_file() or info.stat().st_mtime_ns<file.stat().st_mtime_ns:pending.append(file)
    if pending:enrich(pending)
    for file in records:
        pid=file.stem
        if allowed is not None and pid not in allowed:continue
        d=read(file)
        p=d['paper']
        p['title']=display_title(p['title'])
        p['alias']=display_title(p['alias'])
        audit=d['audit']
        names=authors.get(pid)
        if names:
            if names['sha256']!=p['sha256'] or names['evidence'] not in (p.get('evidence'),p['source'],p['pdf']):raise ValueError('Check author evidence '+pid)
            if p['authors'] not in (names['authors'],names.get('source_authors')) or not names['authors']:raise ValueError('Check author list '+pid)
            p['authors']=names['authors']
            audit['author_source']=names['basis']
            if names['basis']=='repository_cover':audit['authors']=len(p['authors'])
            if names['basis']=='proceedings_pdf':
                pairs=zip(names['authors'],names['source_authors'],strict=True)
                p['author_variants']={x:y for x,y in pairs if x!=y}
        variant=titles.get(pid)
        if variant and variant['sha256']==p['sha256'] and variant['source']==p['source'] and audit['authors']>=variant['matches']:
            p['pdf_title']=variant['pdf_title']
        evidence=verified.get(pid)
        if evidence and evidence['sha256']==p['sha256']:
            audit.update(basis='full_text',term=f"p. {evidence['page']} · {evidence['term']}")
        reason=('manual_review' if pid in edits['exclude'] else '') or (audit['status'] if audit['status']!='ok' else '')
        if not reason and pid not in edits['papers'] and pid not in edits.get('keep',[]):
            reason,review=screen(d)
            if review:borderline.append(review)
        if reason:
            failures.append([pid,p['venue'],p['year'],reason,p['title']])
            continue
        updated=corrections.get(pid)
        if updated and not p.get('doi') and all(updated[k]==p[k] for k in ('source','venue','year')) and normalize(updated['title'])==normalize(p['title']):
            p['doi']=updated['doi']
        fields=[('title',normalize(p['title'])),('doi',str(p.get('doi','')).lower()),('sha',p['sha256']),('pdf',p['pdf'])]
        dup=next((seen[k][v] for k,v in fields if v and v in seen[k]),None)
        if dup:
            failures.append([pid,p['venue'],p['year'],'duplicate '+dup,p['title']])
            continue
        config=edits['papers'].get(pid,{})
        p['tasks']=config.get('tasks') or edits.get('tasks',{}).get(pid) or tasks(p['title'],audit['abstract'] or audit['head'])
        p['alias']=config.get('alias',p['alias'])
        info=details_file(pid)
        extra=read(info)['figs'] if info.exists() else {}
        images=[]
        local=set()
        for g in d['images']:
            key=g['id']
            if key in edits.get('captions',{}):g['caption']=edits['captions'][key]
            note=source_notes.get(key)
            if note:
                if note['sha256']!=p['sha256'] or note['pdf']!=p['pdf'] or note['page']!=g['page']:raise ValueError('Different source for '+key)
                g['sourceNote']=note['note']
            if key in local:raise ValueError(key)
            local.add(key)
            why=edits['skip'].get(key) or (skip_reason(g) if key not in picked and key not in edits['figures'] and g['number']!=config.get('main') else '')
            if why:
                skipped.append([key,why,g['caption'][:150]])
                continue
            hints=extra.get(key,{})
            if hints.get('src')!=g['digest'][:14]:hints={}
            if hints:
                g['thumbsha']=hints['sha']
                if any(hints['layout']):g['layout']=hints['layout']
            g['kind'],g['form'],g['main']=classify(g,p,hints)
            if key in edits['figures']:g['kind'],g['form']=edits['figures'][key]
            if key in edits.get('compose',{}):g['compose']=edits['compose'][key]
            if 'main' in config:g['main']=g['number']==config['main']
            if key in picked:
                if 'main' in picked[key]:g['main']=picked[key]['main']
                if picked[key].get('compose'):g['compose']=picked[key]['compose']
            if g.get('main') and g['kind'] not in MAIN and key not in edits['figures']:
                g['kind'],g['form']='pipeline','flow'
            if g['kind'] not in KINDS or g['form'] not in FORMS or any(k not in TASKS for k in p['tasks']):raise ValueError(key)
            images.append(g)
        if not images:
            failures.append([pid,p['venue'],p['year'],'no_accepted_frame',p['title']])
            continue
        for k,v in fields:
            if v:seen[k][v]=pid
        index={g['id']:g for g in images}
        manual=next((g for g in images if g.get('main') and g['id'] in picked),None)
        if manual:
            for g in images:g['main']=g is manual
        p['main']=next((g['id'] for g in images if g.get('main')),'')
        used=set()
        kept=[]
        for group in d['series']:
            active=[k for k in group if k in index and not index[k].get('main') and k not in picked]
            if active and active[0] not in split and group[0] not in split:kept.append(active)
        for group in manual_groups[pid]+kept:
            members=[k for k in group if k in index and k not in used and not index[k].get('main') and k not in picked]
            if len(members)<2:continue
            used.update(members)
            for k in members:index[k]['family']=members[0]
        p['count']=len(images)
        for g in images:
            for k in ('labels','visual','quality','flags','signal'):
                g.pop(k,None)
            g['score']=round(g['score'],1)
        provenance.append(dict(id=pid,version=d['version'],titleScore=audit['score'],titleMatch=audit.get('title_match','catalog'),authorHits=audit['authors'],authorSource=audit.get('author_source','first_page'),relevance=audit['basis'],match=audit['term'],pages=p['pages'],source=p['source'],pdf=p['pdf'],sha256=p['sha256'],acquired=p['acquired']))
        papers.append(dict(p=p,figs=images,talks=[]))
    csv_file(ROOT/'logs/relevance.csv',[['pid','score','venue','year','reason','title','evidence','caption_hits','label_hits'],*sorted(borderline,key=lambda x:x[1])])
    for pid,item in artwork.items():
        if pid in edits['exclude'] or any(d['p']['id']==pid for d in papers):continue
        doc,proof=author_art.document(pid,item,corrections[pid])
        papers.append(doc)
        provenance.append(proof)
        failures=[row for row in failures if row[0]!=pid]
    duplicates=deduplicate(papers)
    for entry in papers:
        p=entry['p']
        if p['id'] in duplicates:failures.append([p['id'],p['venue'],p['year'],'duplicate '+duplicates[p['id']]['keep'],p['title']])
    papers=[d for d in papers if d['p']['id'] not in duplicates]
    paperlookup={d['p']['id']:d for d in papers}
    provenance=[p for p in provenance if p['id'] in paperlookup]
    src=ROOT/'data/materials/approved.jsonl'
    shows=read(ROOT/'catalog/presentations.json')
    priority={key:(len(shows)-i,page,note) for i,(key,page,note) in enumerate(shows)}
    talkids=set()
    if src.is_file():
        for x in rows(src):
            if x['pid'] not in paperlookup or x['id'] in talkids:continue
            if x['kind'] not in ('poster','slides') or not x['pages']:continue
            if not 1<=x['cover']<=len(x['pages']):raise ValueError(x['id'])
            talkids.add(x['id'])
            view={k:x[k] for k in ('id','pid','kind','cover','pages','url','evidence','listing','sha256','alternate','alternateSha256') if x.get(k)}
            if x['id'] in priority:
                rank,n,compose=priority[x['id']]
                if not 1<=n<=len(x['pages']):raise ValueError('Invalid cover '+x['id'])
                view.update(rank=rank,cover=n)
                view['pages'][n-1]['compose']=compose
            paperlookup[x['pid']]['talks'].append(view)
    if not pilot:presentation_layouts(t for doc in papers for t in doc['talks'])
    available={g['id']:g for x in papers for g in x['figs']}
    missing=picked.keys()-available.keys()
    if missing:raise ValueError('Missing selection '+str(missing))
    papers.sort(key=lambda x:(x['p']['venue'],-int(x['p']['year']),x['p']['id']))
    return papers,picks,failures,skipped,provenance

def csv_file(path, rows):
    s=io.StringIO(newline='')
    csv.writer(s).writerows(rows)
    save(path,s.getvalue().encode('utf-8-sig'))

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--pilot',action='store_true')
    args=ap.parse_args()
    papers,picks,failures,skipped,provenance=collect(args.pilot)
    available={g['id']:g for x in papers for g in x['figs']}
    figures=list(available.values())
    talks=[t for x in papers for t in x['talks']]
    methods=[i for i in figures if i.get('main')]
    stats=dict(papers=len(papers),figures=len(figures),methods=len(methods),posters=sum(t['kind']=='poster' for t in talks),slides=sum(t['kind']=='slides' for t in talks),pages=sum(len(t['pages']) for t in talks if t['kind']=='slides'),groups=sum(g.get('family')==g['id'] for g in figures),folded=sum(bool(g.get('family')) and g['family']!=g['id'] for g in figures),venues=len({r['p']['venue'] for r in papers}),picks=len(picks))
    if not picks:
        picked=set()
        for group,count in [(methods,32),([r for r in figures if not r.get('main')],16)]:
            n=0
            for g in sorted(group,key=lambda g:-g['score']):
                pid=g['id'].split('-')[0]
                if pid in picked:continue
                picks.append({'id':g['id']})
                picked.add(pid)
                n+=1
                if n>=count:break
        stats['preview']=True
        stats['picks']=len(picks)
    print(stats,'held papers',len(failures),'held frames',len(skipped),flush=True)
    root=ROOT/'catalog'
    from PIL import Image
    from process import folder
    (root/'lead').mkdir(exist_ok=True)
    for idx,pick in enumerate(picks[:9]):
        key=pick['id']
        with Image.open(folder(key.split('-')[0])/(key+'.webp')) as im:
            im.thumbnail((532,390) if idx<3 else (420,320),Image.Resampling.LANCZOS)
            im.save(root/'lead'/(key+'.webp'),quality=81 if idx<3 else 78,method=5)
    write_rows(ROOT/'data/papers.jsonl',(r['p'] for r in papers))
    write_rows(ROOT/'data/provenance.jsonl',provenance)
    csv_file(ROOT/'logs/held.csv',[['pid','venue','year','reason','title'],*failures])
    csv_file(ROOT/'logs/frames.csv',[['key','reason','caption'],*skipped])
    save(root/'summary.json',dict(stats=stats,tasks=TASKS,kinds=KINDS,forms=FORMS,picks=[p['id'] for p in picks]))
    path=root/'catalog.jsonl.gz'
    tmp=path.with_suffix('.part')
    with gzip.GzipFile(filename=str(tmp),mode='wb',compresslevel=4,mtime=0) as gz:
        for doc in papers:gz.write((js(doc)+'\n').encode('utf8'))
    tmp.replace(path)
    counts=defaultdict(Counter)
    for d in papers:
        p=d['p']
        group=counts[(p['venue'],p['year'])]
        group['papers']+=1
        group['figures']+=p['count']
        group['methods']+=bool(p['main'])
        group['author_pdf']+=p['version']=='author'
        for t in d['talks']:
            group[t['kind']]+=1
            if t['kind']=='slides':group['pages']+=len(t['pages'])
    columns=['papers','figures','methods','poster','slides','pages','author_pdf']
    csv_file(root/'coverage.csv',[['venue','year',*columns],*[[*k,*(counts[k][c] for c in columns)] for k in sorted(counts)]])
    if args.pilot:
        save(ROOT/'logs/pilot-stats.json',stats)
        csv_file(ROOT/'logs/pilot-coverage.csv',[['venue','year',*columns],*[[*k,*(counts[k][c] for c in columns)] for k in sorted(counts)]])
if __name__=='__main__':
    main()
