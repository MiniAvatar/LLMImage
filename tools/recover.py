import argparse
import sys
from pathlib import Path
from collections import defaultdict
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from common import *
import crop
import crop_review
from process import location,folder,present
from reviewed_frames import revisit,commit

def find(pid):
    meta=read(location(pid))
    paper=meta['paper']
    src=present(paper)
    if not src:
        src=next((ROOT/'cache'/name for name in ('review','restore','crop') if (ROOT/'cache'/name/(pid+'.pdf')).is_file()),ROOT/'cache/crop')
    path=src/(pid+'.pdf')
    if not path.exists():return None
    if hashlib.sha256(path.read_bytes()).hexdigest()!=paper['sha256']:raise ValueError('PDF changed '+pid)
    return path,meta

def project(item):
    w,h=item['w'],item['h']
    left,top,right,bottom=item['bbox']
    x,y,a,b=item['crop']
    if not (0<=x<a<=w and 0<=y<b<=h):raise ValueError(item['crop'])
    pad=max(9,round(.011*max(w,h)/1.022))
    sx=(right-left)/(w-2*pad)
    sy=(bottom-top)/(h-2*pad)
    return [round(max(left,left+(x-pad)*sx),2),round(max(top,top+(y-pad)*sy),2),
            round(min(right,left+(a-pad)*sx),2),round(min(bottom,top+(b-pad)*sy),2)]

def trim_exterior(pid,entries,apply):
    from PIL import Image,ImageOps
    from vision import tag
    before=read(location(pid))
    index={g['id']:g for g in before['images']}
    work=ROOT/'review/frames'/pid
    work.mkdir(exist_ok=True,parents=True)
    windows=[]
    changes=[]
    for key,item in entries:
        rec=dict(index[key])
        if item['mode'] not in ('trim','cosmetic') or item['pdf_sha256']!=before['paper']['sha256']:raise ValueError(key)
        source=folder(pid)/(key+'.webp')
        digest=hashlib.sha256(source.read_bytes()).hexdigest()
        if digest!=item['sha256'] or digest!=rec['digest'] or rec['bbox']!=item['bbox']:raise ValueError('Stale review '+key)
        window=project(item)
        with Image.open(source) as im:
            if im.size!=(item['w'],item['h']):raise ValueError(key)
            data=im.convert('RGB').crop(tuple(item['crop']))
            frame=ImageOps.expand(data,border=max(9,round(.011*max(data.size))),fill='white')
            frame.save(work/(key+'.webp'),format='WEBP',lossless=True,method=4)
            rec['w'],rec['h']=frame.size
            frame.thumbnail((560,560),Image.Resampling.LANCZOS)
            frame.save(work/(key+'.t.webp'),format='WEBP',quality=83,method=4)
            rec['tw'],rec['th']=frame.size
        rec.update(bbox=window,reviewed=True,quality=.99,flags=[],labels='')
        tag(rec,work,before['paper']['alias'])
        index[key]=rec
        windows.append([rec['page'],rec['number'],window])
        changes.append([key,'exterior',window,digest])
    if apply:commit(pid,before,index,changes)
    return [before['paper']['sha256'][:20],windows]

def capture(args):
    os.environ['LLMIMAGE_COMPACT']='1'
    tasks=read(args.manifest)
    base=args.out.resolve()
    base.mkdir(parents=True,exist_ok=True)
    manual=read(base/'windows.json') if (base/'windows.json').exists() else {}
    windows=defaultdict(list)
    for key,item in tasks.items():
        if not re.fullmatch(r'L[a-f0-9]{10}-F[A-Z0-9_]+',key):raise ValueError(key)
        pid=key.split('-')[0]
        if args.ids and pid not in args.ids:continue
        windows[pid].append((key,item))
    layout={}
    missing=[]
    for pid,entries in windows.items():
        source=find(pid)
        if not source:
            if args.from_webp:
                layout[pid]=trim_exterior(pid,entries,args.apply)
                continue
            missing.append(pid)
            continue
        file,d=source
        sha=d['paper']['sha256']
        rec={g['id']:g for g in d['images']}
        corrected=[]
        with crop.pdf.open(file) as doc:
            for key,item in entries:
                if item['mode']=='add' and key not in rec:
                    if item['pdf_sha256']!=sha or key not in manual:raise ValueError(key)
                    corrected.append([item['page'],key.split('-F',1)[1].replace('_','.'),manual[key]])
                    continue
                g=rec[key]
                if item['mode']=='add' and g.get('reviewed'):continue
                if item['pdf_sha256']!=sha or g['page']!=item['page']:raise ValueError(key)
                if item['sha256']!=g['digest'] or g['bbox']!=item['bbox']:
                    if g.get('reviewed'):continue
                    raise ValueError('Stale review '+key)
                if g['digest']!=hashlib.sha256((folder(pid)/(key+'.webp')).read_bytes()).hexdigest():raise ValueError('Source image '+key)
                n=g['page']
                if item['mode']=='pdf' and key not in manual:
                    page=doc[n-1]
                    page.get_pixmap(matrix=crop.pdf.Matrix(1.4,1.4),colorspace=crop.pdf.csRGB,annots=False).save(base/(key+'.png'))
                    print(key,'page',n,tuple(page.rect),g['caption'][:120])
                    continue
                if not (key in manual or item.get('crop')):continue
                bounds=manual[key] if key in manual else project(item)
                corrected.append([n,g['number'],bounds])
        if not corrected:continue
        group=[sha[:20],corrected]
        layout[pid]=group
        crop_review.REVIEWED[pid]=group
        if args.render or args.apply:
            revisit(pid,file.parent,args.apply,False)
    before=read(base/'proposed.json') if (base/'proposed.json').is_file() else {}
    save(base/'proposed.json',{**before,**layout})
    if args.apply:
        reviewed=ROOT/'catalog/frames.json'
        merged=read(reviewed) if reviewed.is_file() else {}
        for pid,(sha,entries) in layout.items():
            if pid in merged and merged[pid][0]!=sha:raise ValueError(pid)
            rec=read(location(pid))
            finals={g['number'] for g in rec['images'] if g.get('reviewed')}
            keep={r[1]:r for r in merged.get(pid,[None,[]])[1]}
            for x in entries:
                if x[1] in finals:keep[x[1]]=x
            if keep:merged[pid]=[sha,list(keep.values())]
        save(reviewed,json.dumps(merged,ensure_ascii=False,indent=2)+'\n')
    print('proposals',len(layout),sum(len(v[1]) for v in layout.values()),'pending',len(missing),flush=True)

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('manifest',type=Path)
    ap.add_argument('out',type=Path)
    ap.add_argument('--render',action='store_true')
    ap.add_argument('--apply',action='store_true')
    ap.add_argument('--from-webp',action='store_true')
    ap.add_argument('--ids',nargs='*')
    capture(ap.parse_args())
