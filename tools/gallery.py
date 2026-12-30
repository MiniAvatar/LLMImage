import base64
import re
import zlib
from collections import deque
from struct import Struct

COLUMNS=Struct('<HHBBhHHH')
LINK=Struct('<HII')
RANGE=re.compile(r'^(b/[0-9a-f]{22}\.bin)@(\d+)\+(\d+)$')

def browse_groups(items,years,view,starts,picks):
    families={}
    for i,g in items:
        families.setdefault(g[7] or g[0],[]).append([i,g])
    for group in families.values():
        group.sort(key=lambda x:(x[1][0]!=x[1][7],x[0]))
    selected=[families.pop(key) for key in starts]
    def style(g):
        if g[5]:return 'method'
        if g[3] in ('prompt','case','trace'):return 'case'
        if g[3] in ('attention','matrix','embedding'):return 'map'
        if g[3] in ('pipeline','model','interaction','training','concept'):return 'diagram'
        return g[4]
    def score(group):
        g=group[0][1]
        ratio=g[8]/max(1,g[9])
        extra=2*g[5]+min(0,ratio-.88,2.65-ratio)*12
        return (-g[6]-extra,-years[g[1]],g[0])
    led=deque(families.pop(key) for key in picks if key in families)
    pending=deque(sorted(families.values(),key=score))
    candidates=[]
    recent=deque((r[0][1][1] for r in selected),maxlen=16)
    shapes=deque((style(r[0][1]) for r in selected),maxlen=2)
    emitted=0
    while pending or candidates or led:
        while pending and len(candidates)<32:candidates.append(pending.popleft())
        if led and (not candidates or emitted%7==4):
            group=led.popleft()
        else:
            for i,item in enumerate(candidates):
                g=item[0][1]
                if g[1] not in recent and (view=='methods' or style(g) not in shapes):break
            else:i=next((j for j,r in enumerate(candidates) if r[0][1][1] not in recent),0)
            group=candidates.pop(i)
        recent.append(group[0][1][1])
        shapes.append(style(group[0][1]))
        selected.append(group)
        emitted+=1
    return selected

def search_masks(texts,parts=128):
    sizes=[(4,1<<18),(8,1<<21)]
    stride=sum(width for _,width in sizes)//8
    if stride%parts:raise ValueError('Invalid shard count')
    slices=[bytearray() for _ in range(parts)]
    for group in texts:
        bits=bytearray(stride)
        start=0
        for length,width in sizes:
            for text in group:
                for i in range(len(text)-length+1):
                    h=zlib.crc32(text[i:i+length].encode())&(width-1)
                    bits[start+(h>>3)]|=1<<(h&7)
            start+=width//8
        for i,section in enumerate(slices):section.extend(bits[i::parts])
    return [parts,stride//parts,sizes],[base64.b64encode(s).decode('ascii') for s in slices]

def encode_cards(cards,positions,kinds,forms):
    if len(positions)>65535 or len(kinds)>64 or len(forms)>255:return cards
    names={}
    packs={}
    data=bytearray()
    for key,pid,no,kind,form,method,score,family,w,h,token in cards:
        prefix=pid+'-F'
        if key!=prefix+no.replace('.','_') or (family and not family.startswith(prefix)):return cards
        number=names.setdefault(no,len(names))
        ident=names.setdefault(family[len(prefix):].replace('_','.'),len(names))+1 if family else 0
        packed=isinstance(token,list)
        flags=kinds.index(kind)+64*int(packed)+128*method
        data.extend(COLUMNS.pack(positions[pid],number,flags,forms.index(form),round(score*10),ident,w,h))
        if packed:
            if len(token)!=2:raise ValueError(key)
            for item in token:
                name,start,length=RANGE.fullmatch(item).groups()
                data.extend(LINK.pack(packs.setdefault(name,len(packs)),int(start),int(length)))
        else:
            if len(token)!=12:raise ValueError(key)
            data.extend(bytes.fromhex(token))
    return [2,list(names),list(packs),base64.b64encode(data).decode('ascii')]

def decode_cards(group,papers,config):
    if not group or group[0]!=2:return group
    _,names,packs,payload=group
    data=base64.b64decode(payload,validate=True)
    kinds=list(config['kinds'])
    forms=list(config['forms'])
    result=[]
    pos=0
    while pos<len(data):
        idx,no,flags,form,score,family,w,h=COLUMNS.unpack_from(data,pos)
        pos+=COLUMNS.size
        pid=papers[idx][0]
        prefix=pid+'-F'
        key=prefix+names[no].replace('.','_')
        leader=prefix+names[family-1].replace('.','_') if family else ''
        if flags&64:
            token=[]
            for i in range(2):
                file,start,n=LINK.unpack_from(data,pos)
                pos+=LINK.size
                token.append(f'{packs[file]}@{start}+{n}')
        else:
            token=data[pos:pos+6].hex()
            pos+=6
        result.append([key,pid,names[no],kinds[flags&63],forms[form],flags>>7,score/10,leader,w,h,token])
    if pos!=len(data):raise ValueError('Gallery column length')
    return result
