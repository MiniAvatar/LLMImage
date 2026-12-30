import argparse
import base64
import gzip
import hashlib
import json
import os
import re
import shutil
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.parse import quote
from tools.gallery import browse_groups,encode_cards,search_masks

ROOT=Path(__file__).resolve().parent
SRC=ROOT/'web'
DATA=ROOT/'catalog'
PARTS=512
BLOCK=24

def encode(data):
    return json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False).replace('<','\\u003c').replace('\u2028','\\u2028').replace('\u2029','\\u2029')

def digest(data):
    return hashlib.sha256(data).hexdigest()[:14]

def file(path,blob,compress=False):
    if isinstance(blob,str):blob=blob.encode('utf8')
    path.parent.mkdir(exist_ok=True,parents=True)
    temp=path.with_suffix(path.suffix+'.part')
    if not path.exists() or path.stat().st_size!=len(blob) or path.read_bytes()!=blob:
        temp.write_bytes(blob)
        temp.replace(path)
    if compress or path.suffix in ('.html','.js') and path.with_suffix(path.suffix+'.gz').exists():
        file(path.with_suffix(path.suffix+'.gz'),gzip.compress(blob,compresslevel=6,mtime=0))

def fold(s):
    return re.sub('[^a-z0-9\u3400-\u9fff]','',unicodedata.normalize('NFKD',str(s)).casefold())

def lexicon(summary):
    terms=json.loads((DATA/'aliases.json').read_bytes())
    phrases=defaultdict(set)
    aliases=[]
    han=set()
    for group in terms:
        aliases.append(list(dict.fromkeys(map(fold,group))))
        for term in group:
            if re.search(r'[\u3400-\u9fff]',term):
                han.add(fold(term))
                continue
            parts=tuple(re.findall(r'[a-z0-9]+',term.casefold()))
            if len(parts)>1:phrases[parts[0]].add(parts)
    summary['terms']=[sorted(han),sorted({''.join(p) for g in phrases.values() for p in g})]
    return aliases,phrases

def posting_tokens(s,phrases):
    s=unicodedata.normalize('NFKD',s)
    embedded={w.casefold() for w in re.findall(r'RAG|CoT|ICL(?!R)|RLHF|RLVR|DPO|GRPO|MoE|LLM|VLM|LoRA|GPT|SFT',s)}
    s=s.casefold()
    toks=set(re.findall(r'[a-z0-9]{2,42}|[\u3400-\u9fff]{1,25}',s))
    toks.update(fold(x) for x in re.findall(r'[a-z0-9]+(?:[-._/][a-z0-9]+)+',s))
    words=tuple(re.findall(r'[a-z0-9]+',s))
    for i,word in enumerate(words):
        for parts in phrases.get(word,()):
            if words[i:i+len(parts)]==parts:toks.add(''.join(parts))
    return toks|embedded

def partial_terms(post,papers,figures):
    known=set(post)
    roots={}
    for word,(p,f) in list(post.items()):
        if len(p)+len(f)<3 or not re.fullmatch(r'[a-z][a-z0-9]{4,31}',word):continue
        node=roots.setdefault(word[:4],{})
        for i in range(4,min(17,len(word))):
            if word[:i] not in known:node[None]=word[:i]
            node=node.setdefault(word[i],{})
    for slot,rows in enumerate((papers,figures)):
        for idx,text in enumerate(rows):
            matches=set()
            for i in range(4,len(text)+1):
                node=roots.get(text[i-4:i])
                j=i
                while node:
                    if None in node:matches.add(node[None])
                    if j==len(text):break
                    node=node.get(text[j])
                    j+=1
            for word in matches:post[word][slot].append(idx)

def bucket(k):
    r=0
    for c in k[:8]:r=(r*131+ord(c))%PARTS
    return r

def cleanname(k):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,98}',k) or '..' in k:raise ValueError('Invalid key '+k)
    return k

def stage(src,dest,style):
    if style=='none':return
    if not src.is_file() or src.stat().st_size<50:raise FileNotFoundError(src)
    if dest.exists():
        if os.path.samefile(src,dest):return
        if dest.stat().st_size==src.stat().st_size and dest.read_bytes()==src.read_bytes():return
        raise ValueError(f'Conflicting asset at {dest}')
    dest.parent.mkdir(exist_ok=True,parents=True)
    if style in ('link','require-link'):
        try:
            dest.hardlink_to(src)
            return
        except OSError:
            if style=='require-link':raise
    tmp=dest.with_suffix('.part')
    shutil.copyfile(src,tmp)
    tmp.replace(dest)

def build(args):
    dest=args.dest.resolve()
    storage=ROOT/'sample' if args.demo else ROOT
    data=storage/'catalog'
    cat=data/'catalog.jsonl.gz'
    if args.demo and args.from_site:raise SystemExit('The sample already contains its own media.')
    if not args.from_site and not (storage/'media/papers').is_dir():
        raise SystemExit('The large media directory is separate. Run python build.py --demo to build the selected examples.')
    if args.demo and args.media in ('pack','plan'):raise SystemExit('Use direct images for the demo.')
    if args.reselect_singles and args.media!='plan':raise SystemExit('Use --reselect-singles with --media plan.')
    if args.emit_plan and args.media!='pack':raise SystemExit('Use --emit-plan with --media pack.')
    summary=json.loads((data/'summary.json').read_bytes())
    opening=data/'browse.json'
    starts=json.loads(opening.read_bytes()) if opening.is_file() else {}
    if starts:summary['browse']=starts
    direct=[*summary['picks'],*starts.get('methods',[]),*starts.get('gallery',[])]
    if len(direct)!=len({key.split('-')[0] for key in direct}):raise ValueError('Repeated opening paper')
    direct=set(direct)
    packed=args.media in ('pack','plan')
    source_site=None
    if args.from_site:
        from tools import bundles
        if args.from_site.resolve()==dest:raise ValueError('Choose a separate build directory')
        source_site=bundles.mapped(args.from_site)
    assets={}
    bundle_count=0
    bundle_hash=b''
    if packed:
        from tools import bundles
        plan=(dest.parent/(dest.name+'-plan.json.gz')) if args.media=='plan' or args.emit_plan else None
        assets,bundle_count=bundles.assemble(cat,direct,dest,plan,args.floor,source_site,args.previous_plan,args.singles,args.browse_packs,args.keep_gallery_packs,args.reselect_singles,args.emit_plan)
        bundle_hash=hashlib.sha256(Path(bundles.__file__).read_bytes()+encode(assets).encode()).digest()
    aliases,phrases=lexicon(summary)
    if min(args.inline,args.wide)<0:raise ValueError('Negative preview count')
    shots={}
    wide={}
    for i,key in enumerate(summary['picks'][:max(args.inline,args.wide)]):
        source=DATA/'lead'/(key+'.webp')
        if source.is_file():
            target=shots if i<args.inline else wide
            target[key]=base64.b64encode(source.read_bytes()).decode('ascii')
    if wide:summary['wide']=list(wide)
    inputs=[Path(__file__),ROOT/'tools/gallery.py',*(SRC/name for name in ('app.js','style.css','logo.svg','index.html'))]
    if packed:inputs.extend((SRC/'asset.js',SRC/'image.html'))
    rev=digest(cat.read_bytes()+encode(aliases).encode()+encode(summary).encode()+encode(wide).encode()+b''.join(f.read_bytes() for f in inputs)+bundle_hash)
    ui=(SRC/'app.js').read_bytes()
    if packed:
        helper=(SRC/'asset.js').read_bytes()
        ui=helper+b'\n'+ui
        viewer='v/'+digest(helper)+'/asset.js'
        file(dest/viewer,helper,args.compress)
        image=(SRC/'image.html').read_text(encoding='utf8').replace('@@ASSET@@',viewer)
        file(dest/'image.html',image,args.compress)
    app='v/'+digest(ui)+'/app.js'
    base='v/'+rev+'/'
    file(dest/app,ui,args.compress)
    def shard(key,data):
        file(dest/(base+key+'.js'),'window.llmIndex('+encode(key)+','+encode(data)+')\n',args.compress)
    if wide:shard('wide',wide)
    pp=[]
    ff=[]
    methods=[]
    talks=[]
    picks={}
    names=summary['picks']
    first=set(names)
    ptext=[]
    ftext=[]
    post=defaultdict(lambda:[[],[]])
    chunk={}
    media_seen=set()
    def index(text,slot,idx,more):
        words=posting_tokens(text,phrases)
        words.update(fold(x) for x in more if x)
        for word in words:
            if 2<=len(word)<=80:post[word][slot].append(idx)
    def stage_talk(path):
        if not re.fullmatch(r'media/talks/[A-Za-z0-9_-]+/[A-Za-z0-9._-]+\.webp',path):raise ValueError(path)
        if path not in media_seen:stage((source_site[0] if source_site else storage)/path,dest/path,args.media)
        media_seen.add(path)
    with gzip.open(cat,'rt',encoding='utf8') as f:
        for idx,line in enumerate(f):
            doc=json.loads(line)
            p=doc['p']
            pid=cleanname(p['id'])
            if idx and idx%BLOCK==0:
                shard('d/'+str(idx//BLOCK-1),chunk)
                chunk={}
            name=p['alias']
            if p.get('credit'):summary.setdefault('credits',{})[pid]=p['credit']
            pi=[pid,name,p['venue'],p['year'],p['tasks'],p['count'],idx//BLOCK]
            pp.append(pi)
            fields=' '.join([p['title'],p.get('pdf_title',''),name,p['venue'],str(p['year']),*p['authors'],p.get('doi',''),p.get('arxiv',''),pid,*p['tasks'],*(summary['tasks'][k] for k in p['tasks'])])
            if p.get('author_variants'):fields+=' '+' '.join(p['author_variants'].values())
            for version in p.get('versions',[]):
                fields+=' '+' '.join([version['title'],version['venue'],str(version['year']),version.get('doi','')])
            index(fields,0,idx,[pid,name,p.get('doi'),p.get('arxiv'),*(v.get('doi') for v in p.get('versions',[]))])
            ptext.append(fold(fields))
            local=storage/'media/papers'/pid[1:3]/pid
            if not (source_site or args.demo) and os.environ.get('LLMIMAGE_PAPER_STORE') and not local.exists():
                local=Path(os.environ['LLMIMAGE_PAPER_STORE'])/pid[1:3]/pid
            for g in doc['figs']:
                key=cleanname(g['id'])
                if not key.startswith(pid+'-'):raise ValueError(key)
                code=cleanname(digest((g['digest']+g.get('thumbsha',str(g['small']))).encode())[:12])
                if packed and key not in direct:
                    code=[assets['media/papers/'+pid[1:3]+'/'+pid+'/'+key+ext] for ext in ('.webp','.t.webp')]
                else:
                    for ext in ('.webp','.t.webp'):
                        target=Path('media')/pid[1:3]/(key+'.'+code+ext)
                        src=source_site[0]/target if source_site else local/(key+ext)
                        stage(src,dest/target,'link' if packed else args.media)
                gi=[key,pid,g['number'],g['kind'],g['form'],int(g.get('main',False)),g['score'],g.get('family',''),g['w'],g['h'],code]
                if gi[5]:methods.append([len(ff),gi])
                if key in first:picks[key]=[pi,gi]
                labels=' '.join([key,g['caption'],summary['kinds'][gi[3]],summary['forms'][gi[4]],'方法主图' if gi[5] else ''])
                index(labels,1,len(ff),[key,'架构图' if gi[3]=='model' else ''])
                ftext.append(fold(labels))
                ff.append(gi)
                g['card']=gi
                for attr in ('kind','form','main','score','w','h','digest','thumbsha','tw','th','size','small','family','number'):
                    g.pop(attr,None)
            for t in doc['talks']:
                for page in t['pages']:
                    for field in ('src','thumb'):
                        if packed:page[field]=assets[page[field]]
                        else:stage_talk(page[field])
                cover=t['pages'][t['cover']-1]
                card=[cleanname(t['id']),pid,t['kind'],t['kind'],'',0,t.get('rank',0),'',cover['w'],cover['h'],cover['thumb'],t['cover'],len(t['pages'])]
                t['card']=card
                talks.append(card)
            chunk[pid]=doc
    if chunk:shard('d/'+str((len(pp)-1)//BLOCK),chunk)
    if len(set(r[0] for r in ff))!=len(ff):raise ValueError('Duplicate IDs')
    if len(picks)!=len(names):raise ValueError('Unknown highlights')
    if not all(picks[n][1][5]>=picks[m][1][5] for n,m in zip(names,names[1:])):raise ValueError('Methods must be first')
    lookup={r[0]:i for i,r in enumerate(pp)}
    years={r[0]:int(r[3]) for r in pp}
    chunks={}
    frequencies=defaultdict(dict)
    for g in ff:
        pid=g[1]
        p=pp[lookup[pid]]
        for axis,values in (('task',p[4]),('venue',[p[2]]),('year',[str(p[3])]),('kind',[g[3]]),('form',[g[4]])):
            for v in values:
                entry=frequencies[axis].setdefault(v,[0,0,None])
                entry[0]+=int(pid!=entry[2])
                entry[1]+=1
                entry[2]=pid
    shard('frequency',{axis:[[k,a,b] for k,(a,b,_) in groups.items()] for axis,groups in frequencies.items()})
    def browse(key,items):
        groups=browse_groups(items,years,key,starts.get(key,[]),names)
        num=0
        for a in range(0,len(groups),320):
            subset=[pair for group in groups[a:a+320] for pair in group]
            ids=sorted({lookup[g[1]] for _,g in subset})
            shard(key+'/'+str(num),[[[idx,pp[idx]] for idx in ids],subset])
            num+=1
        chunks[key]=[num,len(groups)]
    browse('gallery',enumerate(ff))
    browse('methods',methods)
    shard('p',pp)
    shard('methods',methods)
    shard('talks',talks)
    if talks:
        owners=sorted({lookup[t[1]] for t in talks})
        shard('presenters',[[i,pp[i]] for i in owners])
        summary['presenters']=len(owners)
    if len(ff)>3200:
        by_filter=defaultdict(list)
        start=0
        for i,p in enumerate(pp):
            for axis,values in (('venue',[p[2]]),('year',[str(p[3])]),('task',p[4])):
                for value in values:by_filter[axis,value].append([i,start,p])
            start+=p[5]
        quick={}
        for idx,((axis,value),titles) in enumerate(sorted(by_filter.items())):
            images=[g for _,start,p in titles for g in ff[start:start+p[5]]]
            quick.setdefault(axis,{})[value]=[idx,len(images)]
            shard('s/'+str(idx),[titles,encode_cards(images,lookup,list(summary['kinds']),list(summary['forms']))])
        summary['subsets']=quick
    block=3200
    parts=(len(ff)+block-1)//block
    for i in range(parts):
        shard(f'g/{i}',encode_cards(ff[i*block:(i+1)*block],lookup,list(summary['kinds']),list(summary['forms'])))
        shard(f't/{i}',ftext[i*block:(i+1)*block])
    shard('text',ptext)
    if len(ff)>3200:
        scheme,filters=search_masks([ptext]+[ftext[j:j+block] for j in range(0,len(ff),block)])
        summary['masks']=scheme
        for i,section in enumerate(filters):shard('m/'+str(i),section)
    if len(ff)>3200:partial_terms(post,ptext,ftext)
    for group in aliases:
        hit=[set(),set()]
        for key in group:
            if key in post:
                for n in (0,1):hit[n].update(post[key][n])
        if not any(hit):continue
        for key in group:post[key]=[sorted(h) for h in hit]
    buckets=[{} for _ in range(PARTS)]
    for word,occ in sorted(post.items()):
        lists=[[n-(seq[j-1] if j else 0) for j,n in enumerate(seq)] for seq in occ]
        buckets[bucket(word)]['-'+word]=lists
    for i,b in enumerate(buckets):
        shard('q/'+str(i),b)
    summary.update(lead=[picks[k] for k in names],base=base,rev=rev,parts=parts,block=block,buckets=PARTS,chunks=chunks,venues=sorted({i[2] for i in pp}),years=sorted({i[3] for i in pp},reverse=True))
    if packed:summary['packs']=bundle_count
    logo=(SRC/'logo.svg').read_text(encoding='utf8').strip()
    css=(SRC/'style.css').read_text(encoding='utf8')
    entry=(SRC/'index.html').read_text(encoding='utf8')
    preload='<link rel="preload" href="'+base+'wide.js" as="script" media="(min-width:701px)" fetchpriority="high">' if wide else ''
    entry=entry.replace('@@WIDE@@',preload)
    markers={'LOGO':logo,'FAVICON':'data:image/svg+xml,'+quote(logo,safe='/:-.,'),'STYLE':css,'CONFIG':encode(summary),'WEBP':encode(shots),'APP':app,'COUNT':f"{len(ff):,}"}
    for label,value in markers.items():entry=entry.replace('@@'+label+'@@',value)
    if re.search('@@[A-Z]+@@',entry):raise ValueError('Unresolved placeholder')
    for name in ('_headers','404.html'):
        if (SRC/name).is_file():file(dest/name,(SRC/name).read_bytes())
    file(dest/'index.html',entry,args.compress)
    if packed:
        paths=[p for p in dest.rglob('*') if p.is_file()]
        expected=len(paths)
        if args.media=='plan':
            planned={ref.split('@',1)[0] for ref in assets.values()}
            if len(planned)!=bundle_count:raise ValueError('Missing bundle references')
            existing={p.relative_to(dest).as_posix() for p in paths if p.suffix=='.bin'}
            if existing-planned:raise ValueError('Stale bundles. Build into a clean directory.')
            expected+=len(planned-existing)
        if expected>20000 or any(p.stat().st_size>25*1024**2 for p in paths):raise ValueError('Pages upload limits exceeded')
        print('static files',expected,flush=True)
    print(f"{len(pp):,} papers, {len(ff):,} figures, {len(methods):,} methods, {len(talks):,} presentations, {len(names)} picks, {rev} into {dest}",flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--dest',type=Path)
    p.add_argument('--demo',action='store_true')
    p.add_argument('--from-site',type=Path)
    p.add_argument('--previous-plan',type=Path)
    p.add_argument('--singles',type=int,default=0)
    p.add_argument('--reselect-singles',action='store_true')
    p.add_argument('--browse-packs',action='store_true')
    p.add_argument('--emit-plan',action='store_true')
    p.add_argument('--keep-gallery-packs',action='store_true')
    p.add_argument('--media',choices=['copy','link','require-link','none','pack','plan'],default='link')
    p.add_argument('--floor',type=float,default=9)
    p.add_argument('--compress',action='store_true')
    p.add_argument('--inline',type=int,default=3)
    p.add_argument('--wide',type=int,default=9)
    args=p.parse_args()
    if not args.dest:args.dest=ROOT/('dist-demo' if args.demo else 'dist')
    build(args)
