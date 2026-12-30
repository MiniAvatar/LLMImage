import argparse
import csv
import json
import re
from collections import Counter,defaultdict
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from index_sources import cache,out,root,names,clean,emit,norm,rows,obj,convert,classify,write_csv,nonpaper
from sources_scope05 import base,parts,index,local,tree,feeds
from sources_scope05_index import stored
from sources_routes03 import public_link,people,overlap,key
from sources_reconcile import similarity
from sources_supplement import doi_key
from sources_extra import unparen
from sources_routes04_pages import pages

arxiv="https://arxiv.org/pdf/"
sites={"eprints.gla.ac.uk","eprints.whiterose.ac.uk","hal.science","ieeexplore.ieee.org","zenodo.org","orbilu.uni.lu"}
data=root/"data"

def vis_records(folder):
    for row in rows(folder/"ccf_addconf/db_cached.jsonl"):
        if row["venue"]=="conf/visualization"and row["book"]=="IEEE VIS"and row["year"]==2024:
            source=next((u for u in row["ee"]if u.startswith("https://doi.org/10.1109/VIS55277.2024.")),"")
            if source:
                yield convert(dict(title=row["title"],venue="IEEE VIS",year=2024,authors=row["authors"],url=source,track="Short Papers",source="https://dblp.org/"+row["path"].split("#")[0],dblp="https://dblp.org/rec/"+row["key"]))
    for p in tree("vis25").xpath("//article/p[strong]"):
        section=p.xpath('preceding-sibling::*[self::h3 or self::h4][1]')
        if not section:
            continue
        label=clean(section[0].text_content())
        if "short paper"not in label.lower()or"full paper"in label.lower():
            continue
        title=clean(p.find("strong").text_content())
        title=re.sub(r"\s+\[(?:Honorable Mention|Best Paper|Best Short Paper|Best Paper Award)\]$","",title,flags=re.I)
        authors=clean(p.text_content().split("by ",1)[-1]).replace(", & ",", ").replace(" & ",", ")
        if not title or authors.startswith(title):
            continue
        url=feeds["vis25.html"]
        yield convert(dict(title=title,venue="IEEE VIS",year=2025,authors=unparen(authors),source=url,url=url,track="Short Papers",book=label))
    for node in tree("vis26").xpath('//article[@data-type="short"]'):
        anchor=node.xpath('.//a[@class="program-card__title-link"]')
        writers=node.xpath('.//a[@class="program-card__person-link"]/text()')
        if not anchor or not writers:
            continue
        src=feeds["vis26.html"]
        yield convert(dict(title=clean(anchor[0].text_content()),venue="IEEE VIS",year=2026,authors=writers,url=urljoin(src,anchor[0].get("href")),source=src,track="Short Papers"))

def authors_2027():
    document=local(parts/"feng.html")
    articles=document.xpath('//article[@id="paper-140" and @data-year="2027"]')
    if len(articles)==1:
        article=articles[0]
        title=clean(article.xpath("string(.//h3)")).rstrip(".")
        authors=clean(article.xpath('string(.//p[@class="authors"])')).replace("*","").rstrip(".")
        preprint_people="Kaibing Yang, Guangfeng Cai, Shengtian Yang, Shuo He, Yu Li, Mengyi Liu, Pengwei Chen, Jun Xu, Lei Feng"
        origin="https://lfeng1995.github.io/research.html#paper-140"
        if "accepted, 2027" in clean(article.text_content())and title.startswith("Learning from All-Failed Groups")and overlap(names(authors),names(preprint_people))[0]==9:
            p=convert(dict(title=title,authors=authors,venue="ICLR",year=2027,url="https://arxiv.org/abs/2607.22724",source=origin,track="Conference",pdf=arxiv+"2607.22724",publication_year=2026,arxiv="2607.22724",public_version="author manuscript"))
            p.update(preprint_title="Progress-conditioned Group Policy Optimization for Long-Horizon Agentic Tasks",preprint_match=dict(shared_authors=9,similarity=round(similarity(p["title"],"Progress-conditioned Group Policy Optimization for Long-Horizon Agentic Tasks"),4)))
            p["supplement_evidence"]=[dict(method="Author explicitly lists acceptance in ICLR 2027, nine authors and long-horizon agentic tasks match the earlier title",url=origin,pdf=p["pdfs"][0])]
            yield p
    home=out/"routes04"/"metadata"
    doc=local(home/"tsinghua.html")
    for a in doc.xpath('//a[starts-with(@href,"/public/publications/")]'):
        for b in a.iterancestors():
            text=clean(b.text_content())
            if len(text)>500:
                break
            if not re.search(r"\((?:AAAI|ICLR) 2027\)",text)or ". "not in text or ", in "not in text:
                continue
            authors,entry=text.split(". ",1)
            title=entry.split(", in ")[0]
            links=b.xpath('.//a/@href')
            official=urljoin(pages["tsinghua"],a.get("href"))
            if not official.endswith(".pdf")or len(links)>6:
                break
            venue=re.search(r"\((AAAI|ICLR) 2027\)",text)[1]
            if not title.startswith(("From Scoring to Acting:", "Align the Reasoning,")):
                break
            p=convert(dict(title=title,authors=authors,venue=venue,year=2027,url=pages["tsinghua"],source=pages["tsinghua"],track="Conference",pdf=official,publication_year=2026,public_version="author manuscript"))
            match=next((m[1]for u in links if(m:=public_link.fullmatch(u))),None)
            if match:
                p["source"]="https://arxiv.org/abs/"+match
                p["arxiv"]=match
                p["pdfs"].insert(0,arxiv+match)
            p["evidence"]=pages["tsinghua"]
            p["supplement_evidence"]=[dict(method="Author publication list explicitly names AAAI 2027, gives authors and paper link",url=pages["tsinghua"],pdf=official)]
            yield p
            break

def literature(folder):
    source=list(rows(parts/"program.jsonl"))
    source.extend(vis_records(folder))
    source.extend(authors_2027())
    return source

def openmeta(folder):
    for rec in stored(folder):
        yield rec
    for path in sorted(parts.glob("oa_*.json")):
        for rec in obj(path)["results"]:
            yield rec

def bydoi(folder):
    return {doi_key(item.get("doi")):item for item in openmeta(folder)if item.get("doi")and item.get("title")}

def oa_info(p,lookup):
    record=lookup.get(doi_key(p["doi"]))
    if not record:
        return None
    title=record["title"]
    who=[a.get("raw_author_name")or a["author"].get("display_name","")for a in record["authorships"]]
    n,f,g=overlap(p["authors"],who)
    if n<min(2,len(p["authors"]))or min(f,g)<.6 or key(title)!=key(p["title"]):
        return None
    locs=set()
    for loc in record.get("locations",[]):
        if not loc.get("is_oa"):
            continue
        url=loc.get("pdf_url")or""
        match=public_link.fullmatch(url)or public_link.fullmatch(loc.get("landing_page_url")or"")
        if match:
            locs.add(arxiv+match[1])
        elif url.startswith("https://")and urlsplit(url).hostname in sites and urlsplit(url).path.lower().endswith(".pdf"):
            locs.add(url)
    abstract=record.get("abstract_inverted_index")or{}
    text=clean(" ".join(w for i,w in sorted((j,w)for w,positions in abstract.items()for j in positions)))
    return dict(reference=record["id"].replace("https://openalex.org/","https://api.openalex.org/works/"),urls=sorted(locs),shared=n,retracted=record.get("is_retracted",False),abstract=text,title=title)

def local_matches(folder):
    source=literature(folder)+list(rows(parts/"no_gallery.jsonl"))
    keys={key(p["title"])for p in source}
    dois={doi_key(p["doi"])for p in source if p["doi"]}
    refs={p["arxiv"]for p in source if p.get("arxiv")}
    refs.update(("2607.18840","2610.18697","2610.35044"))
    for d,record in bydoi(folder).items():
        if d not in dois:
            continue
        for loc in record["locations"]:
            match=public_link.fullmatch(loc.get("pdf_url")or"")or public_link.fullmatch(loc.get("landing_page_url")or"")
            if match:
                refs.add(match[1])
    titles=("allfailedgroupsviafirstvisit","agenticgraphllm","autonomousagentagraph","whatremainsattwotokensperframe","personaConditionedSocialSimulation".lower(),"llm4adlargelanguage","guidingllmbasedloop","socialreasoningawaretrajectory","unleashinggptonthemetaverse","perceivingurbaninequality")
    result=[]
    for ident,title,authors in rows(folder/"dblp/axwriters.jsonl"):
        if not ident.startswith(("22","23","24","25","26")):
            continue
        k=norm(title)
        if ident in refs or k in keys or any(t in k for t in titles):
            result.append(dict(arxiv=ident,title=title,authors=names(authors)))
    emit(parts/"manuscripts.jsonl",result)
    print("Local matches",len(result),"external index",len(refs),flush=True)

def basis(folder):
    papers=list(rows(index))
    routes=list(rows(out/"routes04"/"candidates.jsonl"))
    history=list(rows(data/"work_v5.jsonl"))
    known={norm(p["title"])for p in papers}
    known_dois={doi_key(p["doi"])for p in papers if p["doi"]}
    omissions={norm(p["title"])for p in rows(out/"duplicates.jsonl")}
    current={norm(p["title"]):p for p in papers+history}
    used={u for p in papers+history+routes for u in p["pdfs"]}
    used.update(y["url"]for x in rows(root/"logs/bulk_download.jsonl")for y in x.get("errors",[])if y.get("url"))
    prior_ids={m[1]for u in used if(m:=public_link.fullmatch(u))}
    return papers,known,known_dois,omissions,current,used,prior_ids

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("metadata",type=Path)
    args=parser.parse_args()
    local_matches(args.metadata)

