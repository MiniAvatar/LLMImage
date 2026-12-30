import argparse
import shutil
import os
from common import *
from process import folder,location
from crop_review import reviewed, REVIEWED
from crop import pdf, line_data,caption_at,VERSION
from vision import tag
from download import stamp

def revisit(pid,src,apply,captions):
    if not re.fullmatch(r'L[0-9a-f]{10}',pid):raise ValueError(pid)
    paper=read(location(pid))
    work=ROOT/'review/frames'/pid
    work.mkdir(exist_ok=True,parents=True)
    path=src/(pid+'.pdf')
    if hashlib.sha256(path.read_bytes()).hexdigest()!=paper['paper']['sha256']:raise ValueError(pid)
    index={g['id']:g for g in paper['images']}
    before=read(location(pid))
    out=[]
    if pid in REVIEWED:
        for rec in reviewed(path,pid,work):
            key=rec['id']
            previous=index.get(key,{})
            tag(rec,work,paper['paper']['alias'])
            if previous.get('main'):rec['main']=True
            if rec['digest']==previous.get('digest'):continue
            index[key]=rec
            out.append((key,'replace' if previous else 'add',rec['bbox'],rec['caption'][:110]))
    if captions:
        with pdf.open(path) as doc:
            for key,g in index.items():
                ls=line_data(doc[g['page']-1])
                anchor=next((a for i in range(len(ls)) if (a:=caption_at(ls,i)) and a.number==g['number']),None)
                if anchor and g['caption']!=anchor.caption:
                    out.append((key,'caption',anchor.caption[:260]))
                    g['caption']=anchor.caption
    if apply and out:
        commit(pid,before,index,out)
    print(pid,out,flush=True)

def commit(pid,before,index,out):
    original=folder(pid)
    work=ROOT/'review/frames'/pid
    backup=work/'previous'
    if not backup.exists():
        backup.mkdir(parents=True)
        save(backup/(pid+'.json'),before)
    for row in out:
        if row[1]=='caption':continue
        if not re.fullmatch(pid+r'-F[A-Za-z0-9_]+',row[0]):raise ValueError(row[0])
        for suffix in ['.webp','.t.webp']:
            name=row[0]+suffix
            if (original/name).exists() and not (backup/name).exists():
                shutil.copyfile(original/name,backup/name)
            if original.is_relative_to(ROOT):
                (work/name).replace(original/name)
            else:
                save(original/name,(work/name).read_bytes())
    paper=dict(before)
    paper['images']=sorted(index.values(),key=lambda x:(x['page'],x['bbox'][1],x['bbox'][0]))
    if paper['images'] and paper['audit']['status']=='no_figure':
        paper['audit']={**paper['audit'],'status':'ok'}
    paper['version']=paper['version'].split('+')[0]+'+reviewed'+VERSION
    save(location(pid),paper)
    log(ROOT/'logs/reviewed_frames.jsonl',dict(time=stamp(),pid=pid,changes=out))

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('ids',nargs='+')
    p.add_argument('--src',type=Path,default=ROOT/'cache/crop')
    p.add_argument('--apply',action='store_true')
    p.add_argument('--captions',action='store_true')
    args=p.parse_args()
    os.environ['LLMIMAGE_COMPACT']='1'
    for pid in args.ids:revisit(pid,args.src,args.apply,args.captions)
