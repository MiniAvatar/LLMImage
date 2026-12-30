import argparse
from collections import Counter
import io
import time
import numpy as np
from PIL import Image
from common import *
from process import folder
from download import stamp

VERSION=1
def location(pid):
    return ROOT/'data/enriched'/pid[1:3]/(pid+'.json')

def breaks(data):
    blank=data<.007
    n=len(blank)
    ext=np.diff(np.r_[np.int8(0),blank.astype('int8'),np.int8(0)])
    cuts=[]
    for start,end in zip(np.flatnonzero(ext==1),np.flatnonzero(ext==-1)):
        if end-start>=max(3,.018*n) and start/n>.14 and end/n<.86:
            cuts.append((end-start,int(round((start+end)*50/n))))
    chosen=[]
    for _,p in sorted(cuts,reverse=True):
        if all(abs(p-c)>15 for c in chosen):chosen.append(p)
    return sorted(chosen[:3])

def stripes(mask):
    h,w=mask.shape
    lines=mask.mean(0)
    top=mask.argmax(0)
    bottom=h-1-mask[::-1].argmax(0)
    size=bottom-top+1
    survives=(size>h*.09)&(size<h*.91)&(lines*h>=size*.76)
    if survives.sum()<w*.12:return 0
    def strength(y):
        bins=np.bincount(y[survives],minlength=h)
        profiles=np.convolve(bins,np.ones(3),'same')
        where=profiles.argmax()
        use=survives&(abs(y-where)<=1)
        changes=(np.diff(np.where(use,size,0))>h*.045).sum()
        if changes<3 or np.std(size[use])<.038*h:return 0
        return round(100*use.mean())
    return max(strength(top),strength(bottom))

def descriptors(buf,colors):
    with Image.open(io.BytesIO(buf)) as image:
        preview=image.convert('RGB')
        preview.thumbnail((245,190),Image.Resampling.BILINEAR)
        px=np.asarray(preview,dtype=np.int16)
    ink=px.min(2)<225
    hi=px.max(2)
    lo=px.min(2)
    chroma=hi-lo
    sat=chroma>48
    sy,sx=sat.shape
    layout=[breaks(ink.mean(0)),breaks(ink.mean(1)),[]]
    tiny=px[::2,::2,:]
    for i,color in enumerate(colors[:5]):
        value=np.array([int(color[j:j+2],16) for j in (1,3,5)],dtype=np.int16)
        if value.max()-value.min()<30:continue
        marks=(np.max(abs(tiny-value),axis=-1)<24)
        if marks.mean()<.007:continue
        y,x=np.nonzero(marks)
        if len(x)<18:continue
        a=0 if x.std()>.242*tiny.shape[1] else -1 if x.mean()<.35*tiny.shape[1] else 1 if x.mean()>.65*tiny.shape[1] else 0
        b=0 if y.std()>.242*tiny.shape[0] else -1 if y.mean()<.35*tiny.shape[0] else 1 if y.mean()>.65*tiny.shape[0] else 0
        if a!=0 or b!=0:layout[2].append([i,(b+1)*3+(a+1)])
        if len(layout[2])>=2:break
    if max(sy,sx)>10:
        bars=max(stripes(sat),stripes(sat.T))
        blocks=sat[:-2,:-2]&sat[2:,2:]&sat[:-2,2:]&sat[2:,:-2]
        flats=(abs(px[2:,2:]-px[:-2,:-2]).max(2)<15)
        area=(int(round(100*float(blocks.mean()))),int(round(float((flats&blocks).sum())*100/max(1,int(blocks.sum())))))
        thin=int(round(100*(1-blocks.sum()/max(1,int(sat.sum())))))
    else:bars,area,thin=0,(0,0),0
    return dict(layout=layout,bars=bars,area=area,thin=thin,sha=hashlib.sha256(buf).hexdigest())

def presentation_layouts(presentations):
    path=ROOT/'data/enriched/presentation-layouts.json'
    previous=read(path) if path.is_file() else {}
    if previous.get('version')!=VERSION:previous={}
    cached=previous.get('layouts',{})
    updated={}
    count=0
    for item in presentations:
        for page in item['pages']:
            name=page['thumb']
            if not re.fullmatch(r'media/talks/[0-9a-f]{2}/[0-9a-f]{20}t\.webp',name):raise ValueError(name)
            key=name+'|'+''.join(page['palette'])
            if key not in cached:
                cached[key]=descriptors((ROOT/name).read_bytes(),page['palette'])['layout']
            layout=updated[key]=cached[key]
            if any(layout):
                page['layout']=layout
                count+=1
    if updated and updated!=previous.get('layouts'):save(path,dict(version=VERSION,layouts=updated))
    return count

def enrich(papers=None,limit=0):
    from datetime import datetime
    n=0
    stats=Counter()
    logpath=ROOT/'logs/enrich.jsonl'
    start=time.monotonic()
    paths=sorted((ROOT/'data/records').glob('*/*.json')) if papers is None else papers
    for path in paths:
        out=location(path.stem)
        if out.is_file() and out.stat().st_mtime_ns>=path.stat().st_mtime_ns:
            stats['present']+=1
            continue
        rec=read(path)
        pid=rec['paper']['id']
        if rec['audit']['status']!='ok' or not rec['images']:continue
        work={}
        for g in rec['images']:
            key=g['id']
            src=folder(pid)/(key+'.t.webp')
            content=src.read_bytes()
            result=descriptors(content,g['palette'])
            result['src']=g['digest'][:14]
            work[key]=result
            stats['images']+=1
        save(out,dict(version=VERSION,figs=work))
        n+=1
        if n%500==0:
            print(n,dict(stats),flush=True)
            log(logpath,dict(time=stamp(),n=n,stats=dict(stats)))
        if limit and n>=limit:break
    state=dict(time=stamp(),n=n,stats=dict(stats),seconds=round(time.monotonic()-start,1))
    log(logpath,state)
    print(state,flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--limit',type=int,default=0)
    args=ap.parse_args()
    enrich(limit=args.limit)
