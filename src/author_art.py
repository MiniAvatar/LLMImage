import argparse
import io
import hashlib
from pathlib import Path
from urllib.parse import urlsplit
from PIL import Image
from common import ROOT,identifier,read,save,rows
from process import folder
from color import sample
from enrich import descriptors
from vision import MAIN,KINDS,FORMS
from semantics import TASKS

MANIFEST=ROOT/'catalog/project_figures.json'

def projects():
    return read(MANIFEST) if MANIFEST.exists() else {}

def files(pid):
    name=pid+'-FProject'
    return folder(pid)/(name+'.webp'),folder(pid)/(name+'.t.webp')

def digest(data):
    return hashlib.sha256(data).hexdigest()

def check(pid,info,record):
    if identifier(record['title'])!=pid or info['doi']!=record.get('doi') or not info['doi']:raise ValueError(pid)
    if info['title']!=record['title'] or info['authors']!=record['authors'] or info['author'] not in record['authors']:raise ValueError(pid)
    if (info['venue'],info['year'])!=(record['venue'],record['year']):raise ValueError(pid)
    for field in ('author_page','artwork','repo'):
        url=urlsplit(info[field])
        if url.scheme!='https' or not url.hostname or url.username or url.password:raise ValueError(field)
    if info['kind'] not in KINDS or info['form'] not in FORMS or not info['tasks'] or set(info['tasks'])-set(TASKS):raise ValueError(pid)
    if info['main'] and info['kind'] not in MAIN:raise ValueError(pid)
    if info['term'].casefold() not in record.get('abstract','').casefold():raise ValueError(pid)

def render(pid,original):
    info=projects()[pid]
    record=next(r for r in rows(ROOT/'data/index/candidates.jsonl') if identifier(r['title'])==pid)
    check(pid,info,record)
    raw=original.read_bytes()
    if digest(raw)!=info['sha256']:raise ValueError('Different author artwork')
    with Image.open(io.BytesIO(raw)) as source:
        if source.format not in ('PNG','JPEG','WEBP') or list(source.size)!=info['pixels']:raise ValueError(pid)
        rgba=source.convert('RGBA')
        image=Image.new('RGB',rgba.size,'white')
        image.paste(rgba,mask=rgba.getchannel('A'))
    for dest,bound,quality in zip(files(pid),(2400,560),(89,83)):
        image.thumbnail((bound,bound),Image.Resampling.LANCZOS)
        buf=io.BytesIO()
        image.save(buf,format='WEBP',method=5,quality=quality)
        if not dest.is_file() or dest.read_bytes()!=buf.getvalue():save(dest,buf.getvalue())
        print(dest.name,image.size,digest(buf.getvalue()),len(buf.getvalue()),flush=True)

def document(pid,info,record):
    check(pid,info,record)
    img,tiny=files(pid)
    data,thumb=img.read_bytes(),tiny.read_bytes()
    if digest(data)!=info['webp'] or digest(thumb)!=info['thumbnail']:raise ValueError('Review derived images '+pid)
    with Image.open(io.BytesIO(data)) as im:w,h=im.size
    with Image.open(io.BytesIO(thumb)) as im:tw,th=im.size
    palette=sample(tiny)
    layouts=descriptors(thumb,palette)
    key=pid+'-FProject'
    source={k:record[k] for k in ('title','authors','doi','source','year','venue','evidence','publication_year','public_version','track') if record.get(k)}
    p=dict(**source,id=pid,count=1,pages=None,pdf='',version='project',main=key if info['main'] else '')
    for k in ('alias','author_page','artwork','repo','acquired','sha256','tasks','credit'):
        if k in info:p[k]=info[k]
    g=dict(id=key,number='Project',page=None,bbox=None,sourcePixels=info['pixels'],w=w,h=h,tw=tw,th=th,reviewed=True,
           palette=palette,digest=digest(data),thumbsha=digest(thumb),size=len(data),small=len(thumb),score=info['score'])
    if any(layouts['layout']):g['layout']=layouts['layout']
    for k in ('kind','form','main','caption','compose'):g[k]=info[k]
    audit=dict(id=pid,version='project',titleMatch='author_figure',authorHits=len(info['authors']),authorSource='author_page',
               relevance='abstract',match=info['term'],sha256=info['sha256'],acquired=info['acquired'],source=p['source'])
    return dict(p=p,figs=[g],talks=[]),audit

if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('pid',choices=list(projects()))
    ap.add_argument('original',type=Path)
    args=ap.parse_args()
    render(args.pid,args.original)
