import argparse
import csv
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from collections import Counter,defaultdict
from pathlib import Path
from urllib.parse import urlsplit
from lxml import html
from index_sources import cache,clean,convert,emit,names,norm,obj,out,rows,root,write_csv,classify,page_count,acl_records
from sources_extra import sigir_index,tree
from sources_fetch import feeds
from sources_reconcile import similarity
from sources_routes03 import overlap,people,public_link
from sources_scope05_fetch import base,parts,prepare,manifests

index=root/"data"/"index"/"candidates.jsonl"
tracks=("Full","Short","Resource","Perspective","Reproducibility")

def local(path):
    return html.fromstring(path.read_bytes(),parser=html.HTMLParser(encoding="utf8"))

def acl(year,volume="short"):
    path=cache/f"acl{year}.xml"
    root_xml=ET.parse(path)
    v=root_xml.find(f"./volume[@id='{volume}']")
    if v is None:
        return
    volume_title=clean("".join(v.find("meta/booktitle").itertext()))
    if volume=="short" and "Volume 2: Short Papers"not in volume_title:
        raise ValueError(volume_title)
    for item in v.findall("paper"):
        if item.get("id")=="0"or item.get("type")in ("frontmatter","withdrawn") or item.find("withdrawn")is not None:
            continue
        def text(tag):
            node=item.find(tag)
            return clean("".join(node.itertext()))if node is not None else ""
        authors=[" ".join(a.findtext(k,"")for k in ("first","last"))for a in item.findall("author")]
        ident=f"{year}.acl-{volume}.{item.get('id')}"
        url="https://aclanthology.org/"+ident
        if not authors or text("doi").lower()!="10.18653/v1/"+ident.lower():
            raise ValueError(ident)
        x=dict(title=text("title"),authors=authors,venue="ACL",year=year,doi=text("doi"),track="Short Papers" if volume=="short"else volume.title()+" Papers",book=volume_title,abstract=text("abstract"),url=url+"/",source=f"https://aclanthology.org/volumes/{year}.acl-{volume}/",pdf=url+".pdf")
        yield convert(x)

def db_data(folder):
    for venue in ("sigir","www","kdd"):
        for x in rows(folder/"dblp"/("conf_"+venue+".jsonl")):
            if x["book"]!=venue.upper()and x["book"]not in ("KDD (1)","KDD (2)")or x["year"]not in (2024,2025,2026):
                continue
            doi=next((u.split("doi.org/")[-1]for u in x["ee"]if "doi.org/"in u),"")
            if doi.startswith("10.1145/"):
                yield dict(title=x["title"],authors=names(x["authors"]),venue=venue.upper(),year=x["year"],doi=doi,dblp="https://dblp.org/rec/"+x["key"],pages=x["pages"])

def official_lists(folder):
    for y in (2024,2025,2026):
        yield from acl(y)
    known=sigir_index()
    db=list(db_data(folder))
    by_doi={x["doi"]:x for x in db}
    by_title=defaultdict(list)
    author_idx=defaultdict(set)
    for x in db:
        by_title[norm(x["title"])].append(x)
        for a in people(x["authors"]):
            author_idx[a].add(x["doi"])
    seen=set()
    missed=[]
    def resolve(v,y,t,title,authors,proof,doi="",abstract=""):
        group=names(authors)
        if doi and doi in by_doi:
            options=[by_doi[doi]]
        else:
            options=by_title[norm(title)]
        scores=[]
        if not options:
            counts=Counter(d for a in people(group)for d in author_idx[a])
            options=[by_doi[d]for d,n in counts.items()if n>=2]
        for x in options:
            if x["venue"]!=v or x["year"]!=y or doi and x["doi"]!=doi:
                continue
            n,f,g=overlap(group,x["authors"])
            score=1 if norm(title)==norm(x["title"])else similarity(title,x["title"])
            reviewed={"10.1145/3726302.3730159":"A Human-AI Comparative Analysis","10.1145/3726302.3730201":"Generate-Distill","10.1145/3726302.3730225":"LLMs for Sparse and Dense Retrieval","10.1145/3774904.3792873":"Hierarchical Layer Attention"}
            if x["doi"]in reviewed and title.startswith(reviewed[x["doi"]]):
                scores.append(x)
            elif score>=.9 and (n>=min(2,len(group))and min(f,g)>=.55 or doi and score==1):
                scores.append(x)
            elif doi and n>=2 and min(f,g)>=.6 and score>=.64:
                scores.append(x)
        if not scores and doi=="10.1145/3805712.3808630" and title.startswith("rerankers:")and len(group)==1:
            return convert(dict(title=title,authors=group,venue=v,year=y,track=t,source=proof,url="https://doi.org/"+doi,doi=doi,abstract=known.get(doi,("","",""))[0]))
        if len(scores)!=1:
            missed.append(dict(venue=v,year=y,track=t,title=title,authors=group,doi=doi,proof=proof,options=[x for x in options if x["year"]==y and x["venue"]==v][:5]))
            return None
        dbrec=scores[0]
        doi=dbrec["doi"]
        if doi in seen:
            return None
        seen.add(doi)
        abstract=abstract or known.get(doi,("","",""))[0]
        return convert(dict(**dbrec,source=proof,track=t,abstract=abstract,url="https://doi.org/"+doi))
    for tag in ("sigir24","sigir25"):
        for a in tree(tag).xpath('//a[@class="DLtitleLink"]'):
            d=re.search(r"10\.1145/\d+\.\d+",a.get("href",""))
            if not d or d[0]not in by_doi or d[0]not in known:
                continue
            abstract,track,proof=known[d[0]]
            dbrec=by_doi[d[0]]
            if track not in ("Short Research Papers","Resource Papers","Reproducibility Papers"):
                continue
            p=resolve("SIGIR",dbrec["year"],track,clean(a.text_content()),dbrec["authors"],proof,d[0],abstract)
            if p:
                yield p
    category={"short-papers":"Short Research Papers","resource-and-repro-papers":"Resource and Reproducibility Papers","full-papers":"Full Papers","perspectives":"Perspectives"}
    doc=local(parts/"sigir25.html")
    for h in doc.xpath("//h2[@id]"):
        t=category.get(h.get("id"))
        if not t:
            continue
        for li in h.getnext().xpath('.//li[@class="accepted-paper-item"]'):
            title=clean(li.xpath('string(./span[@class="accepted-paper-title"])'))
            group=clean(li.xpath('string(./span[@class="accepted-paper-author"])'))
            p=resolve("SIGIR",2025,t,title,group,manifests["sigir25"]+"#"+h.get("id"))
            if p:
                yield p
    for block in tree("sigir26").xpath('//div[@class="paper"]'):
        a=block.xpath('.//a[@class="ptitle"]')
        t=clean(block.xpath('string(.//span[starts-with(@class,"badge")])'))
        if t not in tracks or not a or not a[0].get("href","").startswith("https://doi.org/10.1145/3805712."):
            continue
        title=clean(a[0].text_content())
        authors=[clean(n.text_content())for n in block.xpath('.//a[@class="au"]')]
        doi=a[0].get("href").split("doi.org/")[-1]
        p=resolve("SIGIR",2026,t,title,authors,feeds["sigir26.html"],doi)
        if p:
            yield p
    abstracts={x["doi"]:x.get("abstract","")for x in obj(folder/"dm/WW_listing.json")if x["year"]==2026 and x.get("doi")}
    for item in tree("www26short").xpath('//div[@class="papers-list"]//li'):
        title=clean(item.xpath('./span[@class="paper-id"]')[0].tail).split(" —")[0]
        writers=item.xpath('string(./span[@class="paper-authors"])')
        authors=[a.split(":")[0].strip()for a in writers.split(";")]
        p=resolve("WWW",2026,"Short Papers",title,authors,feeds["www26short.html"])
        if p and p["doi"].startswith("10.1145/3774904."):
            p["abstract"]=clean(abstracts.get(p["doi"])or"")
            yield p
    source=(folder/"dm/kd2026.html").read_text(encoding="utf8")
    marker="const cycle2Papers = "
    records,_=json.JSONDecoder().raw_decode(source[source.index(marker)+len(marker):])
    dataset={x["doi"]:x for x in obj(folder/"dm/KD_listing.json")if x.get("doi") and x.get("track","").startswith("Blue Sky")}
    for row in records:
        if row["track"]!="bsi":
            continue
        doi=row["url"].split("doi.org/")[-1]
        group=[clean(a.split(" (")[0])for a in row["authors"].split(";")]
        meta=dataset.get(doi,{})
        p=resolve("KDD",2026,"Blue Sky Ideas",row["title"],group,"https://kdd2026.kdd.org/papers/",doi,meta.get("abstract",""))
        if p:
            yield p
    emit(parts/"unmatched.jsonl",missed)

def populate(folder):
    candidates=list(official_lists(folder))
    emit(parts/"program.jsonl",candidates)
    print("Verified scopes",Counter((p["venue"],p["year"],p["track"])for p in candidates),flush=True)
    print("Unmatched",Counter((p["venue"],p["year"],p["track"])for p in rows(parts/"unmatched.jsonl")),flush=True)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("metadata",type=Path)
    args=parser.parse_args()
    prepare()
    populate(args.metadata)

