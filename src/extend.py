from common import *
from collections import Counter,defaultdict
from urllib.parse import urlsplit
import csv
import io
import sys
from plan import plan
from download import domain

BASE=ROOT/'data/sources'
OUTPUT=ROOT/'data/index'

def csvwrite(path,columns,items):
    text=io.StringIO(newline='')
    writer=csv.DictWriter(text,fieldnames=columns)
    writer.writeheader()
    writer.writerows(items)
    save(path,text.getvalue().encode('utf-8-sig'))

def update():
    old=read(BASE/'summary.json')
    source=BASE/'candidates.jsonl'
    if hashlib.sha256(source.read_bytes()).hexdigest()!=old['index_sha256']:raise ValueError(source)
    works=list(rows(source))
    seen={identifier(x['title']):x for x in works}
    dois={x['doi'].lower():x for x in works if x.get('doi')}
    if len(works)!=len(seen):raise ValueError('Duplicate identity')
    output=OUTPUT/'candidates.jsonl'
    with (BASE/'coverage.csv').open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f)
        columns=reader.fieldnames
        groups={(r['venue'],int(r['year'])):r for r in reader}
    changes=Counter()
    evidence=[]
    for r in rows(BASE/'supplement/candidates.jsonl'):
        pid=identifier(r['title'])
        key=(r['venue'],r['year'])
        for url in r['added_pdfs']:domain(url)
        if r.get('doi'):
            a=dois[r['doi'].lower()]
            if pid!=identifier(a['title']) or (a['venue'],a['year'])!=key or a['authors']!=r['authors'] or a['source']!=r['source']:
                raise ValueError(pid)
            if not set(a['pdfs'] or []).issubset(r['pdfs']):raise ValueError(pid)
            for k in ('pdfs','arxiv','preprint_title','preprint_match','added_pdfs','supplement_evidence'):
                if r.get(k):a[k]=r[k]
            changes['updated']+=1
        else:
            if pid in seen or r['year']!=2027 or r['publication_year'] not in (2024,2025,2026) or not r.get('evidence'):
                raise ValueError(pid)
            if key not in groups:
                ref=groups[(key[0],2026)]
                groups[key]=dict.fromkeys(columns,'0')
                groups[key].update(venue=key[0],year=key[1],kind=ref['kind'],directory=ref['directory'],scope='early public records with dated evidence',source_hosts='arxiv.org')
            c=groups[key]
            c['scanned']=int(c['scanned'])+1
            if r.get('abstract'):c['with_abstract']=int(c['with_abstract'])+1
            if r['arxiv']=='2610.12304':
                r['evidence']='https://sites.google.com/umich.edu/yujunyan/publications'
            works.append(r)
            seen[pid]=r
            changes['added']+=1
        evidence.append(dict(id=pid,source=r['source'],evidence=r.get('evidence',''),pdfs=r['added_pdfs'],verified_by=r['supplement_evidence']))
    extra=BASE/'routes03'
    if (extra/'candidates.jsonl').is_file():
        for filename in ['candidates.jsonl','reserve.jsonl']:
            for r in rows(extra/filename):
                pid=identifier(r['title'])
                old_item=seen[pid]
                if any(old_item[k]!=r[k] for k in ('title','authors','year','venue','source')):raise ValueError(pid)
                additions=r['added_pdfs']
                if not all(domain(url)=='arxiv.org' for url in additions):raise ValueError(pid)
                if old_item.get('arxiv') and old_item['arxiv']!=r['arxiv']:raise ValueError('Different manuscript '+pid)
                old_item['pdfs']=list(dict.fromkeys(additions+old_item['pdfs']))
                for k in ('arxiv','preprint_title','preprint_match'):
                    if k in r:old_item[k]=r[k]
                old_item.setdefault('supplement_evidence',[]).extend(r['supplement_evidence'])
                changes['routes']+=1
                evidence.append(dict(id=pid,source=r['source'],pdfs=additions,verified_by=r['supplement_evidence']))
        excluded=set()
        with (extra/'exclude.csv').open(encoding='utf-8-sig',newline='') as stream:
            for x in csv.DictReader(stream):
                v=dois[x['doi'].lower()]
                if v['venue']!='KDD' or x['source']!=v['source'] or x['type']!='Lecture-style tutorial survey':raise ValueError(x['title'])
                k=(v['venue'],v['year'])
                groups[k]['out_of_scope']=int(groups[k]['out_of_scope'])+1
                groups[k]['with_abstract']=int(groups[k]['with_abstract'])-int(bool(v.get('abstract')))
                excluded.add(identifier(v['title']))
        works=[item for item in works if identifier(item['title']) not in excluded]
        changes['tutorials']=len(excluded)
    def merge_routes(supplement,label):
        if not supplement.is_file():return
        mismatches=read(ROOT/'catalog/route_rejections.json')
        retained={identifier(w['title']):w for w in works}
        for r in rows(supplement):
            pid=identifier(r['title'])
            item=retained[pid]
            if any(item.get(k)!=r.get(k) for k in ('title','authors','year','venue','source','doi')):raise ValueError(pid)
            additions=[url for url in r['added_pdfs'] if url not in item['pdfs'] and url not in mismatches.get(pid,{})]
            if not additions:continue
            verified={e['pdf'] for e in r['supplement_evidence']}
            for url in additions:
                if url not in verified or not domain(url):raise ValueError(pid)
            if item.get('arxiv') and r.get('arxiv') and item['arxiv']!=r['arxiv']:raise ValueError('Different manuscript '+pid)
            item['pdfs']=additions+item['pdfs']
            for k in ('arxiv','preprint_title','preprint_match'):
                if r.get(k):item[k]=r[k]
            item.setdefault('supplement_evidence',[]).extend(r['supplement_evidence'])
            changes[label]+=len(additions)
            evidence.append(dict(id=pid,source=r['source'],pdfs=additions,verified_by=r['supplement_evidence']))
    merge_routes(BASE/'routes04/candidates.jsonl','routes04')
    scope=BASE/'scope05'
    if (scope/'audit_summary.json').is_file():
        audit=read(scope/'audit_summary.json')
        digest=hashlib.sha256()
        for item in works:digest.update((js(item)+'\r\n').encode())
        if digest.hexdigest()!=audit['baseline_sha256']:raise ValueError('Scope audit snapshot differs')
        merge_routes(scope/'existing_routes.jsonl','scope05_routes')
        rejects=read(ROOT/'catalog/route_rejections.json')
        removed=set()
        with (scope/'corrections.csv').open(encoding='utf-8-sig',newline='') as stream:
            for r in csv.DictReader(stream):
                item=dois[r['doi'].lower()]
                pid=identifier(r['title'])
                key=r['venue'],int(r['year'])
                if pid!=identifier(item['title']) or (item['venue'],item['year'])!=key:raise ValueError(pid)
                if r['action']=='block_url':
                    if r['url'] not in rejects.get(pid,{}) or r['url'] in item['pdfs']:raise ValueError(pid)
                elif r['action']=='exclude':
                    removed.add(pid)
                    c=groups[key]
                    c['out_of_scope']=int(c['out_of_scope'])+1
                    c['with_abstract']=int(c['with_abstract'])-int(bool(item.get('abstract')))
                else:raise ValueError(r['action'])
        works=[item for item in works if identifier(item['title']) not in removed]
        changes['other_topics']=len(removed)
        for r in rows(scope/'candidates.jsonl'):
            pid=identifier(r['title'])
            key=r['venue'],r['year']
            if pid in seen or (r.get('doi') or '').lower() in dois or key not in groups:raise ValueError(pid)
            if r['year']==2027 and (r.get('publication_year') not in (2024,2025,2026) or not r.get('evidence')):raise ValueError(pid)
            for url in r['pdfs']:domain(url)
            works.append(r)
            seen[pid]=r
            if r.get('doi'):dois[r['doi'].lower()]=r
            evidence.append(dict(id=pid,source=r['source'],evidence=r.get('evidence',''),pdfs=r['pdfs'],verified_by=r.get('supplement_evidence',[])))
            changes['new_candidates']+=1
        if changes['new_candidates']!=audit['new'] or changes['scope05_routes']!=audit['new_routes']:raise ValueError('Scope reconciliation')
        with (scope/'overlay.csv').open(encoding='utf-8-sig',newline='') as stream:
            for r in csv.DictReader(stream):
                key=r['venue'],int(r['year'])
                c=groups[key]
                for field in ('scanned','out_of_scope','with_abstract'):
                    c[field]=int(c[field])+int(r[field+'_delta'])
                    if not 0<=c[field]<=c['scanned']:raise ValueError((key,field))
                changes['new_scans']+=int(r['scanned_delta'])
                changes['track_additions']+=int(r['new_candidates'])
                if key[0]=='ACL':c['scope']='ACL Anthology main long and short papers'
                if key[1]<=2026 and key[0] in ('IEEE VIS','SIGIR','WWW','KDD'):c['scope']='partial coverage with additional program track review'
        if changes['new_candidates']!=changes['track_additions']:raise ValueError('Track audit does not balance')
    additions=ROOT/'catalog/reviewed_sources.json'
    if additions.is_file():
        extra=read(additions)
        text=read(BASE/'checked17/abstracts.json')
        restore=extra['reopened']
        group=groups['SIGIR',2026]
        for pid,record in restore.items():
            if pid!=identifier(record['title']) or not record['programme'].startswith('https://sigir2026.org/program.html#') or pid in seen:raise ValueError(pid)
            group['out_of_scope']=int(group['out_of_scope'])-1
            group['with_abstract']=int(group['with_abstract'])+1
            changes['reopened']+=1
        for r in extra['candidates']:
            pid=identifier(r['title'])
            key=(r['venue'],r['year'])
            if key not in groups or pid in seen or r['doi'].lower() in dois:raise ValueError(pid)
            if pid in restore:
                record=restore[pid]
                if key!=('SIGIR',2026) or r['doi']!=record['doi'] or r['abstract_sha256']!=record['abstract_sha256']:raise ValueError(pid)
            r['abstract']=text.get(pid,'')
            if r.get('abstract_sha256') and hashlib.sha256(r['abstract'].encode()).hexdigest()!=r['abstract_sha256']:raise ValueError(pid)
            for url in r['pdfs']:domain(url)
            works.append(r)
            seen[pid]=r
            dois[r['doi'].lower()]=r
            evidence.append(dict(id=pid,source=r['source'],evidence=r['evidence'],pdfs=r['pdfs'],verified_by=r.get('supplement_evidence',[])))
            changes['reviewed_sources']+=1
    merge_routes(ROOT/'catalog/author_copies.jsonl','author_copies')
    batch_file=ROOT/'catalog/early_lists.json'
    programmes={}
    for listing in read(batch_file) if batch_file.is_file() else []:
        key=listing['venue'],listing['year']
        earlier=groups[(key[0],2026)]
        if key in groups or key[1]!=2027 or not re.fullmatch(r'[0-9a-f]{64}',listing['sha256']):raise ValueError(key)
        count=listing['scanned']
        picked=listing['verified']
        if count<len(picked)+listing['unconfirmed'] or not all(1<=int(n)<=count for n in picked):raise ValueError('Programme count')
        groups[key]=dict.fromkeys(columns,'0')
        groups[key].update(venue=key[0],year=key[1],kind=earlier['kind'],directory=listing['directory'],scope='research papers with dated public versions and conference evidence',source_hosts='arxiv.org',scanned=count)
        changes['new_scans']+=count
        programmes[key]=dict(picked)
    releases=ROOT/'catalog/early_papers.jsonl'
    if releases.is_file():
        manuscripts={r['arxiv'] for r in works if r.get('arxiv')}
        for r in rows(releases):
            key=r['venue'],r['year']
            pid=identifier(r['title'])
            ref=r['arxiv']
            if pid in seen or ref in manuscripts or key not in groups or key[1]!=2027:raise ValueError(pid)
            if r['publication_year'] not in (2024,2025,2026) or r['pdfs']!=['https://arxiv.org/pdf/'+ref]:raise ValueError(pid)
            proof=r['supplement_evidence']
            dated=any(d['url']==r['evidence'] and d.get('statement') and '2024-01-01'<=d.get('date','')<='2026-12-31' for d in proof)
            c=groups[key]
            if key in programmes:
                number=next((str(e['number']) for e in proof if e['url']==c['directory'] and 'number' in e),'')
                if programmes[key].pop(number,None)!=pid:raise ValueError('Programme entry '+pid)
                observed=any(d['url']==r['evidence'] and d.get('statement') and '2024-01-01'<=d.get('observed','')<='2026-12-31' for d in proof)
                if not r['first_public'].startswith(str(r['publication_year'])+'-') or not (dated or observed):raise ValueError('First public version '+pid)
            else:
                if not dated:raise ValueError('Missing dated evidence '+pid)
                c['scanned']=int(c['scanned'])+1
                changes['added']+=1
            if not r['authors']:raise ValueError(pid)
            c['with_abstract']=int(c['with_abstract'])+bool(r.get('abstract'))
            works.append(r)
            manuscripts.add(ref)
            seen[pid]=r
            evidence.append(dict(id=pid,source=r['source'],evidence=r['evidence'],pdfs=r['pdfs'],verified_by=r['supplement_evidence']))
            changes['early_updates']+=1
    if any(programmes.values()):raise ValueError('Unmatched early publication')
    counts=defaultdict(Counter)
    hosts=defaultdict(set)
    for a in works:
        key=(a['venue'],a['year'])
        v=counts[key]
        hosts[key].add(urlsplit(a['source']).hostname)
        v[a['confidence']]+=1
        v['with_link' if a['pdfs'] else 'absent_pdf']+=1
        if any('arxiv.org/pdf/' in u for u in a['pdfs']):v['with_arxiv']+=1
        if a.get('abstract'):v['candidate_abstracts']+=1
        if a.get('abstract') and (a.get('match_index') or a.get('abstract_source')):v['supplemental_abstracts']+=1
        if a.get('doi'):v['with_doi']+=1
        if a.get('pdfs') and all('arxiv.org/pdf/' in u for u in a['pdfs']):v['preprint_only']+=1
    if not counts.keys()<=groups.keys():raise ValueError('Missing venue')
    for k in groups:
        v=counts[k]
        if not 0<=int(groups[k]['with_abstract'])<=int(groups[k]['scanned'])-int(groups[k]['out_of_scope']):raise ValueError(('Abstract count outside scope',k))
        groups[k]['source_hosts']=' '.join(sorted(hosts[k]))
        for field in ('high','medium','review','with_link','with_arxiv','candidate_abstracts','with_doi','preprint_only','absent_pdf','supplemental_abstracts'):
            groups[k][field]=v[field]
    write_rows(output,works)
    write_rows(OUTPUT/'merge.jsonl',evidence)
    csvwrite(OUTPUT/'coverage.csv',columns,[groups[k] for k in sorted(groups)])
    linked=sum(bool(x['pdfs']) for x in works)
    summary=dict(scanned=old['scanned']+changes['added']+changes['new_scans'],candidates=len(works),confidence=Counter(x['confidence'] for x in works),with_pdf_link=linked,with_abstract=sum(bool(x['abstract']) for x in works),without_pdf_link=len(works)-linked,duplicate_decisions=old['duplicate_decisions'],index_sha256=hashlib.sha256(output.read_bytes()).hexdigest(),public_by_2026_conference_2027=sum(x['year']==2027 for x in works))
    if sum(int(g['scanned']) for g in groups.values())!=summary['scanned']:raise ValueError('Scanned total differs')
    save(OUTPUT/'summary.json',summary)
    print(changes,summary,flush=True)
    if '--coverage-only' not in sys.argv[1:]:
        plan(output,ROOT/'data/work_v7.jsonl')

if __name__=='__main__':update()
