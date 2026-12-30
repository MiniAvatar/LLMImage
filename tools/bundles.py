import gzip
import hashlib
import json
import math
import os
import re
import shutil
from pathlib import Path
if __package__:
    from .gallery import decode_cards
else:
    from gallery import decode_cards

ROOT=Path(__file__).resolve().parents[1]
LIMIT=25*1024*1024
def checked(value,site=None):
    if not re.fullmatch(r'media/(?:talks/[\da-f]{2}/[\da-f]{20,64}t?|papers/[\da-f]{2}/L[\da-f]{10}/L[\da-f]{10}-[a-zA-Z0-9_]+)(?:\.t)?\.webp',value):raise ValueError(value)
    root=ROOT if not site else site[0]
    p=root/(site[1][value] if site and value.startswith('media/papers/') else value)
    boundary=root/'media'
    if not site and value.startswith('media/papers/') and os.environ.get('LLMIMAGE_PAPER_STORE') and not p.parent.exists():
        boundary=Path(os.environ['LLMIMAGE_PAPER_STORE']).expanduser().resolve()
        p=boundary/value.removeprefix('media/papers/')
    if not p.resolve().is_relative_to(boundary):raise ValueError(value)
    return p

def mapped(folder):
    folder=folder.resolve()
    content=(folder/'index.html').read_text('utf8')
    cfg=json.loads(re.search(r'<script id="config" type="application/json">(.*?)</script>',content,re.S)[1])
    if cfg.get('packs') or not re.fullmatch(r'v/[a-f0-9]{14}/',cfg['base']):raise ValueError('Select an unpacked release')
    lookup={}
    paperfile=(folder/cfg['base']/'p.js').read_text('utf8').strip()
    papers=json.loads(paperfile.split(',',1)[1][:-1])
    for i in range(cfg['parts']):
        prefix='window.llmIndex("g/'+str(i)+'",'
        raw=(folder/cfg['base']/('g/'+str(i)+'.js')).read_text('utf8').strip()
        if not raw.startswith(prefix) or not raw.endswith(')'):raise ValueError('Invalid gallery')
        for row in decode_cards(json.loads(raw[len(prefix):-1]),papers,cfg):
            key,pid,code=row[0],row[1],row[10]
            if not re.fullmatch(r'L[0-9a-f]{10}-F[A-Za-z0-9_]+',key) or not key.startswith(pid+'-') or not re.fullmatch(r'[0-9a-f]{12}',code):raise ValueError(key)
            for ext in ('.webp','.t.webp'):
                lookup['media/papers/'+pid[1:3]+'/'+pid+'/'+key+ext]='media/'+pid[1:3]+'/'+key+'.'+code+ext
    if len(lookup)!=2*cfg['stats']['figures']:raise ValueError('Media mapping failed')
    return folder,lookup

def items(catalog,keep,site=None):
    found=set()
    with gzip.open(catalog,'rt',encoding='utf8') as gz:
        for line in gz:
            doc=json.loads(line)
            pid=doc['p']['id']
            for g in doc['figs']:
                key=g['id']
                if key in keep:continue
                path='media/papers/'+pid[1:3]+'/'+pid+'/'+key
                yield path+'.webp',g['size'],0,g['digest']
                yield path+'.t.webp',g['small'],1,g.get('thumbsha')
            for t in doc['talks']:
                for p in t['pages']:
                    for b,k in enumerate(('src','thumb')):
                        value=p[k]
                        if value in found:continue
                        found.add(value)
                        yield value,checked(value,site).stat().st_size,b,None

def content(entries,site=None):
    h=hashlib.sha256()
    output=bytearray()
    for path,size,digest in entries:
        data=checked(path,site).read_bytes()
        if len(data)!=size or not data.startswith(b'RIFF') or data[8:12]!=b'WEBP':raise ValueError(path)
        if digest and hashlib.sha256(data).hexdigest()!=digest:raise ValueError('Checksum mismatch '+path)
        output.extend(data)
        h.update(data)
    name='b/'+h.hexdigest()[:22]+'.bin'
    if len(output)>LIMIT:raise ValueError(name)
    return name,output

def write(dest,name,raw):
    dest=dest/name
    dest.parent.mkdir(exist_ok=True,parents=True)
    if dest.exists():
        if dest.stat().st_size!=len(raw) or hashlib.sha256(dest.read_bytes()).digest()!=hashlib.sha256(raw).digest():raise ValueError(name)
        return
    tmp=dest.with_suffix('.bin.part')
    tmp.write_bytes(raw)
    tmp.replace(dest)

def readplan(path):
    plans=json.loads(gzip.decompress(path.read_bytes()))
    if any(not re.fullmatch(r'b/[0-9a-f]{22}\.bin',k) for k in plans):raise ValueError('Bad bundle name')
    return plans

def preview_sets(catalog,entries):
    paths={v[0]:v for v in entries}
    rows={}
    with gzip.open(catalog,'rt',encoding='utf8') as gz:
        for line in gz:
            doc=json.loads(line)
            p=doc['p']
            pid=p['id']
            for f in doc['figs']:
                key=f['id']
                file='media/papers/'+pid[1:3]+'/'+pid+'/'+key+'.t.webp'
                if file not in paths:continue
                rank=(-f['score'],-int(p['year']),key)
                if f.get('main'):rows[file]=('method',rank)
                else:
                    category=f['kind'] if not f.get('family') else 'series'
                    rows[file]=('gallery',(-int(p['year']),p['venue'],category,f.get('family',''),*rank))
            for t in doc['talks']:
                for i,page in enumerate(t['pages'],1):
                    file=page['thumb']
                    if file not in paths:continue
                    if i==t['cover']:
                        rows[file]=(t['kind'],(-t.get('rank',0),-int(p['year']),t['id']))
                    elif file not in rows:
                        rows[file]=('inside',(t['id'],i))
    if paths.keys()!=rows.keys():raise ValueError('Unknown thumbnail')
    result={name:[] for name in ('poster','slides','method','inside','gallery')}
    for name in sorted(rows,key=rows.get):
        category,_=rows[name]
        result[category].append(paths[name])
    return result

def portions(items,target,limit=None):
    group=[]
    total=0
    for path,n,_,sha in items:
        if group and (total>=target or total+n>min(LIMIT,target*1.28) or limit and len(group)>=limit):
            yield group
            group=[]
            total=0
        group.append((path,n,sha))
        total+=n
    if group:yield group

def browse_packs(catalog,paths,budget):
    if budget<300:raise ValueError('Allow more room for thumbnail groups')
    details=[v for v in paths if not v[2]]
    previews=preview_sets(catalog,[v for v in paths if v[2]])
    amount=sum(v[1] for v in details)
    size=max(512000,math.ceil(amount/(budget*.49)))
    if 1.3*size>LIMIT:raise ValueError('Reduce the single-image budget')
    groups=list(portions(details,size))
    targets=[('poster',108000,3),('slides',96000,3),('method',104000,3),('inside',330000,18)]
    leftover=budget-len(groups)
    for factor in (1,1.25,1.6,2,2.5,3.2,4,6,8,12,16,24):
        featured=[]
        for key,limit,count in targets:
            featured.extend(portions(previews[key],int(limit*factor),max(1,round(count*factor))))
        room=leftover-len(featured)
        if room<max(1,len(previews['gallery'])//20):continue
        normal=previews['gallery']
        target=max(76000,math.ceil(sum(v[1] for v in normal)/(.94*room)))
        if target*1.3>LIMIT:continue
        rest=list(portions(normal,target))
        if len(rest)<=room or not rest:
            print('detail, priority previews, gallery previews',len(groups),len(featured),len(rest),flush=True)
            return groups+featured+rest
    raise ValueError('No room left for grouped previews. Reduce the number of single images.')

def assemble(catalog,keep,dest,plan=None,floor=9,site=None,previous=None,singles=0,browse=False,retain=False,rebalance=False,emit=False):
    if singles<0 or singles>15000:raise ValueError('Invalid single-image budget')
    if not plan and (previous or singles):raise ValueError('Use --media plan for incremental publishing')
    if retain and not (browse and previous):raise ValueError('Use --keep-gallery-packs with --browse-packs and --previous-plan')
    if rebalance and not (previous and singles):raise ValueError('Use --reselect-singles with --previous-plan and a positive --singles budget')
    paths=list(items(catalog,keep,site))
    sums=[sum(e[1] for e in paths if e[2]==k) for k in (0,1)]
    total=sum(sums)
    need=total if not plan or emit else 0
    dest.mkdir(exist_ok=True,parents=True)
    if shutil.disk_usage(dest).free<need+floor*1024**3:raise ValueError('Insufficient free space for a second image store. Use --media plan to generate a portable manifest.')
    refs={}
    plans={}
    def flush(entries,prior=None,omit=()):
        if not entries:return
        name,data=content(entries,site)
        if prior and prior!=name:raise ValueError('Previous content no longer matches '+prior)
        if plan:plans[name]=entries
        if not plan or emit:write(dest,name,data)
        if plan and not len(plans)%2000:print('indexed',len(plans),'packs',flush=True)
        pos=0
        for path,n,_ in entries:
            if path not in omit:refs[path]=name+'@'+str(pos)+'+'+str(n)
            pos+=n
    if previous:
        current={path:(n,sha) for path,n,_,sha in paths}
        previews={path for path,_,role,_ in paths if role}
        if retain:
            by_view=preview_sets(catalog,[x for x in paths if x[2]])
            priority={e[0] for view in ('poster','slides','method') for e in by_view[view]}
        for name,entries in readplan(previous).items():
            if rebalance and len(entries)==1:continue
            if not entries or any(current.get(path)!=(n,sha) for path,n,sha in entries):continue
            omit=()
            if browse and entries[0][0] in previews and sum(e[1] for e in entries)>320000:
                if not retain:continue
                omit=priority
            live=[path for path,n,sha in entries if path not in omit]
            if live and not any(path in refs for path in live):flush(entries,name,omit)
        print('reusable packs',len(plans),flush=True)
    if singles:
        large=sorted((r for r in paths if r[0] not in refs and r[2]==0),key=lambda r:-r[1])
        for path,n,_,sha in large[:singles]:
            flush([(path,n,sha)])
    paths_left=[r for r in paths if r[0] not in refs]
    capacity=18100 if browse else 16300
    free_slots=capacity-len(plans)
    if free_slots<300:raise ValueError('Too many single or retained files')
    expected=len(plans)
    if browse:
        portions_to_write=browse_packs(catalog,paths_left,free_slots)
    else:
        weight=sum(n*(2.6 if role else 1) for _,n,role,_ in paths_left)
        normal=max(1180000,math.ceil(weight/(free_slots*.90)))
        sizes=[normal,int(normal/2.6)]
        if sizes[0]*1.25>LIMIT:raise ValueError('Decrease the single-image budget')
        portions_to_write=(g for i in (1,0) for g in portions((p for p in paths_left if p[2]==i),sizes[i]))
    for entries in portions_to_write:
        flush(entries)
        expected+=1
    if plan:expected=len(plans)
    if len(refs)!=len(paths) or expected>capacity+400:raise ValueError('Check upload limits')
    if plan:
        plan.parent.mkdir(exist_ok=True,parents=True)
        part=plan.with_suffix('.part')
        part.write_bytes(gzip.compress(json.dumps(plans,separators=(',',':')).encode(),mtime=0))
        part.replace(plan)
    print('media',len(paths),'entries',expected,'packs',round(total/1024**2,1),'MiB',flush=True)
    return refs,expected

def materialize(plan,dest,site=None,verify=False,floor=1,reuse=None,links=False):
    plans=readplan(plan)
    dest.mkdir(exist_ok=True,parents=True)
    sources=mapped(site) if site else None
    retained={}
    amount=0
    for key,entries in plans.items():
        if (dest/key).exists():continue
        if links and len(entries)==1:retained[key]=checked(entries[0][0],sources)
        elif reuse and (reuse/key).is_file() and not (reuse/key).is_symlink():retained[key]=reuse/key
        else:amount+=sum(n for _,n,_ in entries)
    if not verify and shutil.disk_usage(dest).free<amount+floor*1024**3:raise ValueError('Insufficient free space')
    linked=0
    saved=0
    for key,entries in plans.items():
        name,data=content(entries,sources)
        if key!=name:raise ValueError(name)
        if verify:continue
        if key in retained:
            src=retained[key]
            if src.stat().st_size!=len(data) or src.read_bytes()!=data:raise ValueError('Link source mismatch '+name)
            target=dest/name
            target.parent.mkdir(exist_ok=True,parents=True)
            target.hardlink_to(src)
            saved+=len(data)
            linked+=1
        else:
            if shutil.disk_usage(dest).free<floor*1024**3+len(data):raise ValueError('Paused at free-space floor')
            write(dest,name,data)
    if linked:print('linked',linked,'saved',round(saved/1024**2,1),'MiB',flush=True)
    print(len(plans),'packs verified' if verify else 'packs ready',flush=True)

if __name__=='__main__':
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument('plan',type=Path)
    p.add_argument('dest',type=Path)
    p.add_argument('--site',type=Path)
    p.add_argument('--verify',action='store_true')
    p.add_argument('--reuse',type=Path)
    p.add_argument('--link-singles',action='store_true')
    p.add_argument('--floor',type=float,default=1)
    args=p.parse_args()
    materialize(args.plan,args.dest,args.site,args.verify,args.floor,args.reuse,args.link_singles)
