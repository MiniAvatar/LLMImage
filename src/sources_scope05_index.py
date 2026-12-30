import argparse
import hashlib
import json
import re
import time
from pathlib import Path
from urllib.parse import urlencode,urlsplit
from collections import Counter
from sources_scope05 import index,base,parts,rows,obj,root,norm,cache,out,emit,classify,prepare
from sources_scope05_fetch import load
from sources_supplement import oa_papers,doi_key
from sources_routes03 import public_link

def stored(folder):
    yield from oa_papers(folder)
    for path in sorted((out/"routes04"/"metadata").glob("publication_*.json")):
        yield from obj(path)["results"]

def freeze(folder):
    prepare()
    snapshot=parts/"initial.json"
    if snapshot.exists():
        return
    papers=list(rows(index))
    figures=Counter(p["venue"]for p in rows(root/"data/papers.jsonl"))
    existing={norm(p["title"])for p in papers}
    dois={doi_key(p["doi"])for p in papers if p["doi"]}
    known={doi_key(p.get("doi"))for p in stored(folder)}
    for path in sorted((cache/"routes03").glob("published_*.json")):
        known.update(doi_key(p.get("doi"))for p in obj(path)["results"])
    query=set()
    blank=[]
    status={}
    for p in papers:
        if figures[p["venue"]]:
            continue
        blank.append(p)
        if p["confidence"]=="high"and p["doi"]and not any(public_link.fullmatch(u)for u in p["pdfs"]):
            query.add(doi_key(p["doi"]))
    emit(parts/"no_gallery.jsonl",blank)
    for p in rows(parts/"program.jsonl"):
        if p["venue"]=="ACL"or norm(p["title"])in existing or doi_key(p["doi"])in dois:
            continue
        if classify(p["title"],p["abstract"])or not p["abstract"]and p["track"]in ("Short Research Papers","Short","Short Papers","Resource","Blue Sky Ideas"):
            query.add(doi_key(p["doi"]))
    want=sorted(d for d in query-known if re.fullmatch(r"10\.[0-9]+/[a-z0-9._/-]+",d))
    for p in papers:
        v=p["venue"]
        if v not in status:
            status[v]={"papers":figures[v],"candidates":0}
        status[v]["candidates"]+=1
    info=dict(index_sha256=hashlib.sha256(index.read_bytes()).hexdigest(),catalogued=sum(figures.values()),venues=status,openalex=want,known_used=len(query&known))
    snapshot.write_text(json.dumps(info,indent=2)+"\n",encoding="utf8")

def lookup():
    ids=obj(parts/"initial.json")["openalex"]
    if len(ids)>440:
        raise ValueError("Too many records")
    print("OpenAlex records",len(ids),flush=True)
    for i in range(0,len(ids),50):
        key=f"oa_{i:03d}.json"
        if (parts/key).exists():
            continue
        batch=ids[i:i+50]
        params={"filter":"doi:"+"|".join(batch),"per_page":len(batch),"select":"id,doi,title,locations,authorships,is_retracted,abstract_inverted_index"}
        url="https://api.openalex.org/works?"+urlencode(params,safe=":/,")
        if not load(url,key,"application/json",3*1024**2):
            break
        if i+50<len(ids):
            time.sleep(18)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("metadata",type=Path)
    parser.add_argument("--lookup",action="store_true")
    args=parser.parse_args()
    freeze(args.metadata)
    if args.lookup:
        lookup()

