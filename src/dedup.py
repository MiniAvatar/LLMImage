from collections import defaultdict
from difflib import SequenceMatcher
from common import *

def reviewed_versions():
    path=ROOT/'catalog/versions.json'
    return read(path) if path.is_file() else []

def shared_authors(left,right):
    return len({normalize(a) for a in left['authors']} & {normalize(a) for a in right['authors']})

def keys(title):
    return set(re.findall('[a-z0-9]{3,}',unicodedata.normalize('NFKD',title.lower())))-set('the for and from with via this large language models model llm llms learning using based towards efficient'.split())
def compare(records):
    byname=defaultdict(list)
    byauthor=defaultdict(list)
    byurl=defaultdict(list)
    papers={p['id']:p for p in records}
    for p in records:byurl[p['source']].append(p)
    exact={}
    decided={}
    reviews=[]
    for pair in reviewed_versions():
        a=papers.get(pair['primary'])
        other=pair['alternate']
        if not a:continue
        if a['source']!=pair['source'] or identifier(other['title'])!=other['id']:raise ValueError(pair)
        b=papers.get(other['id'])
        if b:
            if b['source']!=other['source'] or shared_authors(a,b)<pair['shared_authors']:raise ValueError(other)
            decided[b['id']]=dict(keep=a['id'],reason='reviewed conference and journal versions')
        a.setdefault('versions',[]).append(other)
    if (ROOT/'data/sources/duplicates.jsonl').is_file():
        for item in rows(ROOT/'data/sources/duplicates.jsonl'):
            for y in byurl.get(item['omitted'],[]):
                if y['id'] in decided or y['id']!=identifier(item['title']):continue
                matches=[x for x in byurl.get(item['keep'],[]) if x['id']!=y['id'] and x['id'] not in decided and shared_authors(x,y)>=max(1,min(2,len(x['authors']),len(y['authors'])))]
                if len(matches)==1:decided[y['id']]=dict(keep=matches[0]['id'],reason=item['reason'])
    seen={}
    for p in sorted(records,key=lambda p:(p['version']=='project',p['version']=='author',-p['year'],p['id'])):
        pid=p['id']
        if pid in decided:continue
        title=normalize(p['title'])
        words=keys(p['title'])
        auth={normalize(x) for x in p['authors'] if len(normalize(x))>=5}
        acr=normalize(p['title'].split(':')[0]) if ':' in p['title'] else ''
        ids=[('title',title),('DOI',p.get('doi','').lower()),('pdf',p['pdf']),('sha256',p['sha256'])]
        same=next(((exact[k,v],k) for k,v in ids if v and (k,v) in exact),None)
        if same:
            decided[pid]=dict(keep=same[0],reason=same[1])
            continue
        pool=set(byname[title[:22]])
        for name in auth:pool.update(byauthor[name])
        for other in sorted(pool):
            if other in decided:continue
            ot,ow,oa,oc,orig=seen[other]
            common=len(auth&oa)
            symmetric=2*common/max(1,len(auth)+len(oa))
            jac=len(words&ow)/max(1,len(words|ow))
            short=acr and acr==oc and 4<=len(acr)<=24
            if not (jac>.43 and common or title[:22]==ot[:22] or short and common>=2):continue
            ratio=round(SequenceMatcher(None,title,ot,autojunk=False).ratio(),3)
            if (ratio>.93 and symmetric>.67 and common>=2) or jac>.89 and common>2 and symmetric>.8:
                decided[pid]=dict(keep=other,reason='similar titles and overlapping authors',title_similarity=ratio,authors=common)
                break
            if (ratio>.79 and common or short and symmetric>.44 or jac>.62 and symmetric>.5):
                reviews.append(dict(a=other,b=pid,title_a=orig['title'],title_b=p['title'],venues=[orig['venue'],p['venue']],shared_authors=common,author_dice=round(symmetric,3),title_match=ratio,tokens=round(jac,3)))
        if pid in decided:continue
        seen[pid]=title,words,auth,acr,p
        byname[title[:22]].append(pid)
        for name in auth:byauthor[name].append(pid)
        for k,v in ids:
            if v:exact[k,v]=pid
    return decided,reviews

def apply(documents):
    pool=[d['p'] for d in documents]
    decided,review=compare(pool)
    keep={x['id']:x for x in read(ROOT/'catalog/curated.json')}
    owner={i.split('-')[0] for i in keep}
    for pid,decision in list(decided.items()):
        if pid in owner:
            other=decision['keep']
            if other in owner:raise ValueError('Duplicate highlights '+str([pid,other]))
            decided[other]=dict(keep=pid,reason=decision['reason'])
            del decided[pid]
    save(ROOT/'logs/duplicates.json',decided)
    write_rows(ROOT/'logs/possible_versions.jsonl',review)
    return decided
