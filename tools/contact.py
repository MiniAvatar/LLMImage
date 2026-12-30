import argparse
import sys
import math
import random
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from common import *
from process import folder

def items():
    for path in (ROOT/'data/records').glob('*/*.json'):
        d=read(path)
        if d['audit']['status']!='ok':continue
        for g in d['images']:
            yield g,d['paper'],d['series']

def make(entries,name,cols=4,rows=4,w=380,h=233,limit=10000):
    directory=ROOT/'review'/name
    directory.mkdir(exist_ok=True,parents=True)
    n=cols*rows
    try:
        font=ImageFont.truetype('arialbd.ttf',15)
        small=ImageFont.truetype('arial.ttf',14)
    except OSError:
        font=ImageFont.load_default(size=15)
        small=ImageFont.load_default(size=14)
    index=[]
    for offset in range(0,min(limit,len(entries)),n):
        part=entries[offset:offset+n]
        canvas=Image.new('RGB',(w*cols,h*math.ceil(len(part)/cols)),'#dce4ed')
        pen=ImageDraw.Draw(canvas)
        for i,(r,p,s) in enumerate(part):
            x,y=(i%cols)*w,i//cols*h
            pos=i+offset
            index.append({'pos':pos,'key':r['id'],'paper':p['title'],'label':r['kind'],'method':bool(r.get('main')),'caption':r['caption'],'flags':r['flags']})
            with Image.open(folder(p['id'])/(r['id']+'.t.webp')) as image:
                image.thumbnail((w-10,h-43),Image.Resampling.LANCZOS)
                pen.rectangle((x+3,y+21,x+w-4,y+h-19),fill='white')
                canvas.paste(image,(x+(w-image.width)//2,y+21+(h-40-image.height)//2))
            text=f"{pos:03}  {r['id']}  {p['venue']} {p['year']}  {r['kind']}"
            pen.text((x+5,y+2),text,font=font,fill='#0b5b62' if r.get('main') else '#192f52')
            pen.text((x+5,y+h-18),p['alias'][:29]+'  '+' '.join(r['flags'])[:18],font=small,fill='#a03223' if r['flags'] else '#30466b')
        canvas.save(directory/f'{offset//n:03}.jpg',quality=91,subsampling=0)
    save(directory/'index.json',index)
    print(name,len(entries),'sampled',len(index))
if __name__=='__main__':
    a=argparse.ArgumentParser()
    a.add_argument('name')
    a.add_argument('mode',choices=['all','main','chance','analysis','risk','series','random','key','best','embedding','first','curated'])
    a.add_argument('--limit',type=int,default=120)
    a.add_argument('--after',type=int,default=0)
    a.add_argument('--seed',type=int,default=202612)
    a.add_argument('--cols',type=int,default=4)
    a.add_argument('--rows',type=int,default=4)
    a.add_argument('--key',nargs='+',default=[])
    a.add_argument('--venue',default='')
    a.add_argument('--skip',nargs='*',default=[])
    a.add_argument('--w',type=int,default=385)
    a.add_argument('--h',type=int,default=242)
    args=a.parse_args()
    skip={r['key'] for name in args.skip for r in read(ROOT/'review'/name/'index.json')}
    data=[row for row in items() if row[0]['id'] not in skip and (not args.venue or args.venue==row[1]['venue'])]
    mode=args.mode
    if mode=='main':data=[t for t in data if t[0].get('main')]
    if mode=='first':data=[t for t in data if t[0]['number'] in ('1','2') and not t[0].get('main')]
    if mode=='risk':data=[t for t in data if t[0]['flags']]
    if mode=='analysis':data=[t for t in data if not t[0].get('main') and t[0]['kind'] not in ['prompt','case','generation','concept','pipeline','model'] and not t[0]['flags']]
    if mode=='chance':data=[t for t in data if not t[0].get('main') and t[0]['signal']>2 and t[0]['page']<8]
    if mode=='embedding':data=[t for t in data if t[0]['kind'] in ['embedding','attention','matrix']]
    if mode=='series':data=[t for t in data if any(t[0]['id'] in group for group in t[2])]
    if mode in ('key','curated'):
        ids=args.key if mode=='key' else [r['id'] for r in read(ROOT/'catalog/curated.json')]
        data=sorted([t for t in data if t[0]['id'] in ids],key=lambda t:ids.index(t[0]['id']))
    if mode in ('main','analysis','chance','embedding','best','first'):data.sort(key=lambda t:-t[0]['score'])
    if mode=='random':
        data.sort(key=lambda t:t[0]['id'])
        random.Random(args.seed).shuffle(data)
    if mode=='best':
        done=set()
        data=[t for t in data if not (t[1]['id'] in done or done.add(t[1]['id']))]
    make(data[args.after:],args.name,args.cols,args.rows,args.w,args.h,args.limit)
