import argparse
import base64
import datetime
import gzip
import hashlib
import io
import json
import re
import sys
from collections import Counter,defaultdict,deque
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit
from PIL import Image
if __package__:
    from .gallery import decode_cards,search_masks
else:
    from gallery import decode_cards,search_masks
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from common import read,save,js

def digest(data):
    return hashlib.sha256(data).hexdigest()

def entry(path,name):
    html=(path/'index.html').read_text(encoding='utf8')
    return json.loads(re.search('<script id="'+name+'" type="application/json">(.*?)</script>',html,re.S)[1])

def verify(args):
    workers=getattr(args,'decode_workers',1)
    if not 1<=workers<=8:raise ValueError('Select between one and eight decoding workers')
    if args.decode and workers>1:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            return inspect_site(args,pool,workers*3)
    return inspect_site(args,None,0)

def inspect_site(args,pool,limit):
    root=args.site.resolve()
    config=entry(root,'config')
    version=config['rev']
    stats=config['stats']
    observed=Counter()
    measures=Counter()
    full={}
    positions={}
    seen=set()
    names=set()
    urls=set()
    talks=set()
    hashes=set()
    domains=Counter()
    freq=defaultdict(dict)
    anomalies=[]
    walked={}
    latest={}
    external=[]
    def path(name):
        if not re.fullmatch(r'[a-zA-Z0-9./_-]+',name) or '..' in name or name.startswith('/'):raise ValueError(name)
        return root/name
    def shard(key):
        data=path(config['base']+key+'.js').read_text(encoding='utf8')
        prefix='window.llmIndex('+js(key)+','
        if not data.startswith(prefix):raise ValueError(key)
        return json.loads(data[len(prefix):].rstrip()[:-1])
    @lru_cache(12)
    def binary(name):
        raw=path(name).read_bytes()
        if name!='b/'+digest(raw)[:22]+'.bin':raise ValueError(name)
        return raw
    waiting=deque()
    def decode(buf,size,name):
        with Image.open(io.BytesIO(buf)) as im:
            if size and im.size!=tuple(size):raise ValueError('Dimensions '+name)
            if args.decode:im.load()
    def image(name,size,small=False,sha=None):
        if '@' in name:
            data,off=name.split('@')
            pos,length=map(int,off.split('+'))
            buf=binary(data)[pos:pos+length]
            if len(buf)!=length:raise ValueError('Bad image range '+name)
            seen.add(data)
        else:
            buf=path(name).read_bytes()
            seen.add(name)
        if not buf.startswith(b'RIFF') or buf[8:12]!=b'WEBP' or len(buf)!=int.from_bytes(buf[4:8],'little')+8:raise ValueError('Image header '+name)
        if sha and digest(buf)!=sha:raise ValueError('SHA256 '+name)
        if pool:
            if len(waiting)>=limit:waiting.popleft().result()
            waiting.append(pool.submit(decode,buf,size,name))
        elif args.decode or not small or not sha:decode(buf,size,name)
        measures['thumbnails' if small else 'originals']+=1
        measures['thumb_bytes' if small else 'original_bytes']+=len(buf)
        if sha:measures['matched_sha256']+=1
    def link(url):
        t=urlsplit(url)
        if t.scheme not in ('http','https') or not t.hostname or t.username or t.password:raise ValueError(url)
        domains[t.hostname]+=1
    def figpaths(g):
        k,pid,token=g[0],g[1],g[10]
        if isinstance(token,list):return token
        return ['media/'+pid[1:3]+'/'+k+'.'+token+ext for ext in ('.webp','.t.webp')]
    roots=shard('p')
    if len(roots)!=stats['papers'] or len({r[0] for r in roots})!=len(roots):raise ValueError('Paper total')
    selected=config['picks']
    embedded=entry(root,'shots')
    widescreen=shard('wide') if config.get('wide') else {}
    if list(widescreen)!=config.get('wide',[]) or set(widescreen)&set(embedded):raise ValueError('Preview split')
    if not (set(widescreen)|set(embedded))<=set(selected):raise ValueError('Unknown opening thumbnail')
    for key,encoded in {**embedded,**widescreen}.items():
        buf=base64.b64decode(encoded,validate=True)
        if not args.detached and buf!=(ROOT/'catalog/lead'/(key+'.webp')).read_bytes():raise ValueError('Opening preview mismatch '+key)
        with Image.open(io.BytesIO(buf)) as preview:
            if preview.format!='WEBP':raise ValueError('Opening preview format '+key)
            if args.decode:preview.load()
    if widescreen:
        html=(root/'index.html').read_text(encoding='utf8')
        if html.find('<script defer') not in range(512) or (config['base']+'wide.js') not in html[:1024]:raise ValueError('Late opening scripts')
        if not (root/'404.html').is_file():raise ValueError('Missing static 404')
    codes=[]
    owners=set()
    groups=defaultdict(list)
    serial=[]
    methods=[]
    kinds=Counter()
    data=ROOT/'sample/catalog' if config.get('demo') else ROOT/'catalog'
    catalog=gzip.open(data/'catalog.jsonl.gz','rt',encoding='utf8') if not args.detached else None
    if not args.detached and read(data/'summary.json')['stats']!=stats:raise ValueError('Different snapshot')
    group=-1
    for counter,card in enumerate(roots):
        pid,alias,venue,year,tasks,count,part=card
        if part!=group:
            group=part
            content=shard('d/'+str(part))
        doc=content[pid]
        p=doc['p']
        if p['id']!=pid or p['alias']!=alias or p['venue']!=venue or p['count']!=len(doc['figs']) or count!=p['count']:raise ValueError('Card mismatch '+pid)
        if not p['authors'] or not p['title'] or not tasks or any(k not in config['tasks'] for k in tasks):raise ValueError('Paper field '+pid)
        if year not in (2024,2025,2026,2027) or (year==2027 and (p.get('publication_year',9999)>2026 or not p.get('evidence'))):raise ValueError('Year '+pid)
        project=p['version']=='project'
        medium=p['artwork'] if project else p['pdf']
        if project:
            if p['pdf'] or p['pages'] is not None or not p.get('doi') or p['count']!=1:raise ValueError('Author figure metadata '+pid)
            link(p['author_page'])
            link(p['repo'])
            if p.get('credit'):
                link(p['credit'][1])
                if config.get('credits',{}).get(pid)!=p['credit']:raise ValueError('Missing attribution '+pid)
        if medium in urls or p['sha256'] in hashes:raise ValueError('Repeat source '+pid)
        urls.add(medium)
        hashes.add(p['sha256'])
        link(p['source'])
        link(medium)
        if p.get('evidence') and str(p['evidence']).startswith(('http:','https:')):link(p['evidence'])
        observed['papers']+=1
        names.add(venue)
        if catalog:
            data=json.loads(next(catalog))
            if data['p']!=p:raise ValueError('Metadata divergence '+pid)
            index={g['id']:g for g in data['figs']}
        else:index={}
        mains=[]
        for rec in doc['figs']:
            g=rec['card']
            fid,_,number,kind,form,method,score,family,w,h=g[:10]
            if fid in full or fid!=rec['id'] or pid!=g[1] or kind not in config['kinds'] or form not in config['forms']:raise ValueError(fid)
            serial.append(fid)
            if method:
                mains.append(fid)
                methods.append(fid)
                observed['methods']+=1
            for ax,fields in (('kind',[kind]),('form',[form]),('task',tasks),('venue',[venue]),('year',[str(year)])):
                for field in fields:
                    stat=freq[ax].setdefault(field,[set(),0])
                    stat[0].add(pid)
                    stat[1]+=1
            kinds[kind]+=1
            full[fid]=g
            observed['figures']+=1
            if family:groups[family].append(fid)
            if fid in selected:
                if not rec.get('compose'):raise ValueError('No manual directions '+fid)
                owners.add(pid)
            if not rec.get('caption'):raise ValueError('Missing caption '+fid)
            if project:
                if number!='Project' or rec['page'] is not None or rec['bbox'] is not None or len(rec['sourcePixels'])!=2 or min(rec['sourcePixels'])<1:raise ValueError('Project image '+fid)
            elif not 1<=rec['page']<=p['pages'] or len(rec['bbox'])!=4:raise ValueError('Provenance '+fid)
            if not rec.get('palette'):anomalies.append([fid,'no_palette'])
            asset,tiny=figpaths(g)
            more=index.get(fid,{})
            image(asset,[w,h],False,more.get('digest'))
            image(tiny,[more['tw'],more['th']] if more else None,True,more.get('thumbsha'))
        if mains!=([p['main']] if p['main'] else []):raise ValueError('Main figure '+pid)
        for t in doc['talks']:
            if t['id'] in talks or t['pid']!=pid:raise ValueError(t['id'])
            talks.add(t['id'])
            if not 1<=t['cover']<=len(t['pages']):raise ValueError(t['id'])
            link(t['url'])
            link(t['evidence'])
            if t['kind']=='poster':observed['posters']+=1
            else:
                observed['slides']+=1
                observed['pages']+=len(t['pages'])
            for page in t['pages']:
                image(page['src'],[page['w'],page['h']])
                image(page['thumb'],None,True)
        if observed['papers']%1000==0:print('checked',observed['papers'],observed['figures'],flush=True)
    while waiting:waiting.popleft().result()
    if catalog:
        if next(catalog,None) is not None:raise ValueError('Unlisted paper')
        catalog.close()
    for fid,ids in groups.items():
        if len(ids)<2 or fid not in ids or len({full[key][1] for key in ids})!=1:raise ValueError('Dangling family '+fid)
        observed['groups']+=1
        observed['folded']+=len(ids)-1
        if full[fid][6]<max(full[key][6] for key in ids):anomalies.append([fid,'manual representative'])
    observed['picks']=len(selected)
    observed['venues']=len(names)
    for k,n in observed.items():
        if stats.get(k)!=n:raise ValueError([k,n,stats.get(k)])
    if len(owners)!=len(selected) or len(set(selected))!=len(selected) or not 40<=len(selected)<=50:raise ValueError('Highlights mismatch')
    m=[full[k][5] for k in selected]
    if sorted(m,reverse=True)!=m:raise ValueError('Method order')
    if [t[1][0] for t in shard('methods')]!=methods:raise ValueError('Method list')
    cards=shard('talks')
    if {t[0] for t in cards}!=talks:raise ValueError('Media list')
    if config.get('presenters'):
        wanted={t[1] for t in cards}
        if len(wanted)!=config['presenters'] or shard('presenters')!=[[i,p] for i,p in enumerate(roots) if p[0] in wanted]:raise ValueError('Presentation index')
    if config.get('subsets'):
        expected=defaultdict(list)
        start=0
        for i,p in enumerate(roots):
            for axis,values in (('venue',[p[2]]),('year',[str(p[3])]),('task',p[4])):
                for value in values:expected[axis,value].append([i,start,p])
            start+=p[5]
        paths=config['subsets']
        if set(expected)!={(k,v)for k,values in paths.items() for v in values}:raise ValueError('Filter dimensions')
        for (axis,value),titles in expected.items():
            idx,number=paths[axis][value]
            actual,encoded=shard('s/'+str(idx))
            if actual!=titles:raise ValueError('Filter titles '+value)
            wanted=[full[key] for _,start,p in titles for key in serial[start:start+p[5]]]
            if number!=len(wanted) or decode_cards(encoded,roots,config)!=wanted:raise ValueError('Filter results '+value)
    lookup=shard('frequency')
    for axis,series in freq.items():
        if {k:(a,b) for k,a,b in lookup[axis]}!={k:(len(a),b) for k,(a,b) in series.items()}:raise ValueError('Frequency mismatch '+axis)
    cursor=0
    for n in range(config['parts']):
        group=decode_cards(shard('g/'+str(n)),roots,config)
        if any(g!=full[serial[cursor+i]] for i,g in enumerate(group)):raise ValueError('Listing card mismatch')
        if len(shard('t/'+str(n)))!=len(group):raise ValueError('Caption index mismatch')
        cursor+=len(group)
    if cursor!=len(full):raise ValueError('Card count')
    if config.get('masks'):
        text=[shard('text')]+[shard('t/'+str(i)) for i in range(config['parts'])]
        scheme,parts=search_masks(text,config['masks'][0])
        if js(scheme)!=js(config['masks']) or any(shard('m/'+str(i))!=p for i,p in enumerate(parts)):raise ValueError('Text filter mismatch')
    used_papers=set(owners)
    for view,(parts,expected) in config['chunks'].items():
        listed=set()
        leaders=[]
        front=config.get('browse',{}).get(view,[])
        if len(front)>expected:raise ValueError('Invalid opening size')
        for n in range(parts):
            titles,units=shard(view+'/'+str(n))
            if any(roots[idx]!=r for idx,r in titles):raise ValueError('Index pointer')
            for i,g in units:
                if g!=full[serial[i]] or g[0] in listed:raise ValueError('Listing duplicate')
                listed.add(g[0])
                if not g[7] or g[7]==g[0]:leaders.append(g[0])
        if listed!=set(methods if view=='methods' else full):raise ValueError(view)
        if len(leaders)!=expected or leaders[:len(front)]!=front:raise ValueError('Opening order '+view)
        for key in front:
            pid=full[key][1]
            if pid in used_papers:raise ValueError('Repeated opening paper '+pid)
            used_papers.add(pid)
    for n in range(config['buckets']):
        group=shard('q/'+str(n))
        for word,(p,f) in group.items():
            if not word.startswith('-') or (p and sum(p)>=len(roots)) or (f and sum(f)>=len(serial)):raise ValueError('Search posting '+word)
    site=dict(at=datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds'),rev=version,stats=stats,assets=measures,decode='full' if args.decode else 'metadata',unique_asset_paths=len(seen),packed=bool(config.get('packs')),selected_methods=sum(m),index_sha256=digest((root/'index.html').read_bytes()),domains=domains,checks={'paper_figure_map':True,'source_ids':True,'frequency':True,'series':True,'search_references':True,'gallery':True},notices=anomalies)
    out=ROOT/'logs'/('check-'+version+'.json')
    save(out,json.dumps(site,ensure_ascii=False,indent=2)+'\n')
    print(version,dict(observed),dict(measures),len(anomalies),'notices',flush=True)
    return site

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('site',type=Path,nargs='?',default=ROOT/'dist')
    p.add_argument('--decode',action='store_true')
    p.add_argument('--decode-workers',type=int,default=1)
    p.add_argument('--detached',action='store_true')
    verify(p.parse_args())
