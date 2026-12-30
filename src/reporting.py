import argparse
from collections import Counter,defaultdict
import csv
import gzip
import io
import itertools
from urllib.parse import urlsplit
from common import *
from download import stamp
from dedup import reviewed_versions,shared_authors

def write_csv(path,rows):
    data=io.StringIO(newline='')
    csv.writer(data).writerows(rows)
    save(path,data.getvalue().encode('utf-8-sig'))

def table(path):
    with Path(path).open(encoding='utf-8-sig',newline='') as f:yield from csv.DictReader(f)

def group(row):
    return row['venue'],int(row['year'])

def report():
    directory=ROOT/'catalog'
    primary=ROOT/'data/sources'
    metadata=ROOT/'data/index' if (ROOT/'data/index/summary.json').exists() else primary
    summary=read(directory/'summary.json')['stats']
    sources=read(metadata/'summary.json')
    works=metadata/'candidates.jsonl'
    if hashlib.sha256(works.read_bytes()).hexdigest()!=sources['index_sha256']:raise ValueError('Source index changed')
    census={group(row):row for row in table(metadata/'coverage.csv')}
    live={group(row):row for row in table(directory/'coverage.csv')}
    failures={row['pid']:row['reason'].split(' ')[0] for row in table(ROOT/'logs/held.csv')}
    published={row['id']:row for row in rows(ROOT/'data/papers.jsonl')}
    if len(published)!=summary['papers']:raise ValueError('Snapshot differs from summary')
    indexed={identifier(row['title']) for row in rows(works)}
    extras_by_id=published.keys()-indexed
    alternates={pair['alternate']['id']:pair for pair in reviewed_versions() if pair['primary'] in extras_by_id}
    replacements={}
    all_candidates=set()
    index=defaultdict(Counter)
    attempts=defaultdict(set)
    failed=set()
    resolved=set()
    excluded_digests=read(directory/'excluded_digests.json')
    media=dict(bytes=0,thumb_bytes=0,known_hashes=0,form=Counter(),kind=Counter(),tasks=Counter(),terms=Counter())
    for fn in ('pilot','supplement','bulk_download'):
        logpath=ROOT/'logs'/(fn+'.jsonl')
        if not logpath.exists():continue
        for entry in rows(logpath):
            for er in entry.get('errors',[]):
                if er['error']!='host cooling down':
                    attempts[entry['id']].add(er['url'])
                    failed.add(entry['id'])
            if 'pdf' in entry and entry.get('sha256') not in excluded_digests:resolved.add(entry['id'])
    current={r['id']:r for r in rows(ROOT/'data/provenance.jsonl')}
    if set(published)!=set(current):raise ValueError('Provenance mismatch')
    urls=set()
    shas=set()
    with gzip.open(directory/'catalog.jsonl.gz','rt',encoding='utf-8') as gz:
        for line in gz:
            doc=json.loads(line)
            paper=doc['p']
            pid=paper['id']
            medium=paper['artwork'] if paper['version']=='project' else paper['pdf']
            if paper['sha256'] in excluded_digests:raise ValueError('Excluded source '+pid)
            if not medium or medium in urls or paper['sha256'] in shas:raise ValueError('Duplicate paper '+pid)
            urls.add(medium)
            shas.add(paper['sha256'])
            if paper['year']==2027 and (not paper.get('publication_year') or paper['publication_year']>2026 or not paper.get('evidence')):raise ValueError('Year evidence '+pid)
            media['tasks'].update(paper['tasks'])
            media['terms'][current[pid]['relevance']]+=1
            for g in doc['figs']:
                media['bytes']+=g['size']
                media['thumb_bytes']+=g['small']
                media['known_hashes']+=bool(g.get('thumbsha'))
                media['form'][g['form']]+=1
                media['kind'][g['kind']]+=1
    if sum(media['form'].values())!=summary['figures']:raise ValueError('Figure mismatch')
    unverified={'openreview.net','openaccess.thecvf.com','dl.acm.org','cdn.jsdelivr.net'}
    gapfile=ROOT/'data/gaps.jsonl'
    staging=gapfile.with_suffix('.part')
    routecounts=Counter()
    extras=[]
    with staging.open('w',encoding='utf8') as gaps:
        for row in rows(works):
            k=group(row)
            pid=identifier(row['title'])
            if pid in all_candidates:raise ValueError('Duplicate candidate '+pid)
            all_candidates.add(pid)
            d=index[k]
            d['candidates']+=1
            if row['year']==2027 and not row.get('publication_year'):raise ValueError(pid)
            routes=row.get('pdfs') or []
            if pid in published:
                why='included'
                d['included_'+row['confidence']]+=1
            elif pid in alternates:
                pair=alternates[pid]
                original=published[pair['primary']]
                if row['source']!=pair['alternate']['source'] or original['source']!=pair['source'] or shared_authors(original,row)<pair['shared_authors']:raise ValueError(pid)
                if pair['primary'] in replacements:raise ValueError('Multiple entries for one published version')
                replacements[pair['primary']]=row['source']
                why='alternate_included'
            elif pid in failures:
                why=failures[pid]
                if why=='incidental':why='relevance'
                if why not in ['title_or_author','relevance','no_figure','no_accepted_frame','duplicate','out_of_domain','withdrawn']:why='manual_review'
            elif re.search(r'\btime[- ]series|temporal forecasting',row['title'],re.I):
                why='out_of_domain'
            elif not routes:
                why='no_pdf_link'
            elif pid in resolved:
                why='awaiting_review'
            elif pid in failed:
                why='failed_download'
            elif all(urlsplit(url).hostname in unverified for url in routes):
                why='restricted_route'
            else:
                why='queued'
            d[why]+=1
            routecounts[why]+=1
            if why not in ('included','alternate_included'):
                gaps.write(js(dict(id=pid,venue=row['venue'],year=row['year'],priority=row['confidence'],reason=why,title=row['title'],source=row['source']))+'\n')
    staging.replace(gapfile)
    save(directory/'gaps.jsonl.gz',gzip.compress(gapfile.read_bytes(),compresslevel=6,mtime=0))
    for pid,item in published.items():
        if pid not in all_candidates:
            extras.append(dict(id=pid,venue=item['venue'],year=item['year'],title=item['title'],source=item['source'],alternative_for=replacements.get(pid,'')))
    if sum(routecounts.values())!=sources['candidates']:raise ValueError('Unbalanced totals')
    if len(extras)+routecounts['included']!=summary['papers']:raise ValueError('Unbalanced accepted count')
    columns=['venue','year','kind','directory','scanned','out_of_scope','retracted','duplicate','with_abstract','high','medium','review','with_link','with_arxiv','scope']
    coverage=['candidates','included','alternate_included','included_high','included_medium','included_review','queued','no_pdf_link','restricted_route','failed_download','awaiting_review','relevance','title_or_author','no_figure','no_accepted_frame','out_of_domain','manual_review','duplicate','withdrawn']
    visible=['papers','figures','methods','poster','slides','pages','author_pdf']
    lines=[[*(x if x!='duplicate' else 'source_duplicate' for x in columns),*coverage,*visible]]
    for k in sorted(set(census)|set(live)|set(index)):
        rec=census.get(k,dict(venue=k[0],year=k[1]))
        d=index[k]
        if sum(d[n] for n in ('included','alternate_included',*coverage[6:]))!=d['candidates']:raise ValueError('Imbalance '+str(k))
        lines.append([*[rec.get(col,'') for col in columns],*[d[c] for c in coverage],*[live.get(k,{}).get(c,0) for c in visible]])
    write_csv(directory/'scope.csv',lines)
    save(ROOT/'logs/supplemental_versions.json',extras)
    fields=['id','venue','year','publication_year','title','pdf_title','source','evidence','doi','pdf','version','sha256','acquired','pages','count','main','titleScore','titleMatch','authorHits','authorSource','relevance','match','authors','author_page','artwork']
    out=[fields]
    for pid,row in sorted(published.items()):
        rec={**current[pid],**row}
        rec['authors']=' | '.join(row['authors'])
        out.append([rec.get(c,'') for c in fields])
    write_csv(directory/'papers.csv',out)
    versions=Counter(row['version'] for row in published.values())
    years=Counter(row['year'] for row in published.values())
    combined=dict(stats=summary,years=years,versions=versions,source={k:sources[k] for k in ('scanned','candidates','confidence','with_pdf_link','with_abstract','without_pdf_link','duplicate_decisions','index_sha256','public_by_2026_conference_2027')},outcomes=routecounts,other_published_versions=len(extras),media=media)
    save(directory/'audit.json',json.dumps(combined,ensure_ascii=False,indent=2)+'\n')
    log(ROOT/'logs/snapshot.jsonl',dict(time=stamp(),**combined))
    print('live',summary,years,flush=True)
    print('sources',dict(routecounts),'extra',len(extras),flush=True)
    print('MiB',round(media['bytes']/1048576,1),'+',round(media['thumb_bytes']/1048576,1),'thumbs',flush=True)

if __name__=='__main__':
    report()
