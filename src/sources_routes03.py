import argparse
import csv
import gzip
import json
import re
from collections import Counter,defaultdict
from pathlib import Path
from urllib.parse import urlsplit
from index_sources import cache,clean,emit,names,norm,obj,out,root,rows,write_csv
from sources_extra import tree
from sources_fetch import feeds
from sources_reconcile import similarity
from sources_routes03_fetch import archive,catalog,prepare,results

blocked={"dl.acm.org","openreview.net","openaccess.thecvf.com","cdn.jsdelivr.net"}
code=re.compile(r"2[0-6](?:0[1-9]|1[0-2])\.\d{5}")
public_link=re.compile(r"https?://(?:www\.)?arxiv\.org/(?:abs|pdf|html)/(\d{4}\.\d{5})(?:v\d+)?(?:\.pdf)?(?:[#?].*)?")
prefix="https://arxiv.org/pdf/"
landing="https://arxiv.org/abs/"
token=re.compile(r"[a-z0-9]+")
macro=re.compile(r"\\(?:textsuperscript|textsubscript|textbf|textrm|textit|textsf|texttt|mathbf|mathrm|mathsf|mathcal|mathbb|operatorname|mathit|emph|boldsymbol|text)\s*\{")
greek=dict(zip("αβγδεζηθικλμνξοπρστυφχψω°","alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu nu xi omicron pi rho sigma tau upsilon phi chi psi omega deg".split()))

def key(text):
    t=macro.sub("",clean(text).lower())
    t=t.translate(str.maketrans(greek))
    t=re.sub(r"^position(?: paper)?\s*[:\-]\s*","",t)
    return norm(t)

def people(authors):
    return {s for s in (norm(a) for a in authors) if len(s)>=4}

def overlap(a,b):
    u,v=people(a),people(b)
    n=len(u&v)
    return n,round(n/max(1,len(u)),4),round(n/max(1,len(v)),4)

def grams(text):
    words=token.findall((text or "").lower())
    return {tuple(words[j:j+5])for j in range(len(words)-4)}

def abstract_measure(a,b):
    u,v=grams(a),grams(b)
    n=len(u&v)
    return n,round(n/max(1,min(len(u),len(v))),4)

def inputs():
    papers=list(rows(out/"candidates.jsonl"))
    excluded={p["doi"].lower()for p in rows(results/"exclude.jsonl")}if (results/"exclude.jsonl").exists() else set()
    previous=list(rows(out/"supplement"/"candidates.jsonl"))
    prior={norm(p["title"]) for p in previous if p.get("arxiv")}
    known={u for p in papers+previous for u in p["pdfs"]}
    gaps={norm(p["title"]):p["reason"]for p in rows(root/"data"/"gaps.jsonl")}
    eligible={}
    for p in papers:
        k=norm(p["title"])
        if k in prior or p["doi"].lower() in excluded or p.get("arxiv") or any("arxiv.org" in u for u in p["pdfs"]):
            continue
        if not p["pdfs"] or all(urlsplit(u).hostname in blocked for u in p["pdfs"]):
            kind="new"
        elif p["venue"]=="ICLR" and p["year"]==2026:
            kind="reserve"
        else:
            continue
        if re.search("time[- ]series|temporal forecasting",p["title"],re.I) or gaps.get(k) in {"out_of_domain","relevance","manual_review","awaiting_review","no_figure"}:
            continue
        eligible[k]={**p,"route_kind":kind}
    return eligible,known

def snapshot():
    seen=set()
    for f in sorted(archive.glob("*.jsonl.gz")):
        with gzip.open(f,"rb")as data:
            data.readline()
            for line in data:
                if not line.endswith(b"\n") or not line.strip():
                    continue
                x=json.loads(line)
                ident=x["arxiv_id"]
                if ident in seen or not code.fullmatch(ident) or not x["title"] or not x["authors"]:
                    continue
                seen.add(ident)
                yield ident,x["title"],[a.strip() for a in x["authors"].split(";")],x.get("abstract","")or""

def versions():
    for path in sorted(archive.glob("oa_*.json")):
        for record in obj(path)["results"]:
            ident=(record.get("doi") or "").lower().removeprefix("https://doi.org/10.48550/arxiv.")
            if not code.fullmatch(ident) or not record.get("title") or record.get("is_retracted"):
                continue
            authors=[]
            for person in record["authorships"]:
                raw=person.get("raw_author_name") or person["author"].get("display_name") or ""
                if raw.count(",")==1:
                    family,given=raw.split(",",1)
                    raw=given.strip()+" "+family.strip()
                authors.append(raw)
            index=record.get("abstract_inverted_index") or {}
            text=" ".join(w for i,w in sorted((j,w)for w,positions in index.items()for j in positions))
            ref=record["id"].replace("https://openalex.org/","https://api.openalex.org/works/")
            yield ident,record["title"],authors,text,ref

def linked(eligible):
    for k,p in eligible.items():
        match=public_link.fullmatch(p.get("repo",""))
        if match:
            yield k,match[1],p.get("evidence",p["source"]),"conference project link",True
    for name in ("cvf24","cvf25","cvpr25"):
        for x in obj(cache/(name+".json")):
            k=norm(x["title"])
            if k not in eligible or not x.get("arxiv") or x.get("track")!="main":
                continue
            p=eligible[k]
            official=x.get("oa")==p["source"] and x.get("pdf") in p["pdfs"]
            n,f,g=overlap(p["authors"],x["author"].split(";"))
            if official and f>=.6 and n>=min(2,len(p["authors"])):
                yield k,x["arxiv"],feeds[name+".json"],"CVF title and author match in Paper Copilot",False
    for a in tree("cvpr26index").xpath('//div[@id="title"]/a'):
        k=norm(a.text_content())
        if k not in eligible or eligible[k]["venue"]!="CVPR" or eligible[k]["year"]!=2026:
            continue
        p=eligible[k]
        pdf=a.get("href","").replace("thecvf.com//content/","thecvf.com/content/")
        if pdf not in p["pdfs"]:
            continue
        authors=a.getparent().getprevious()
        actual=names(clean(authors.text_content()).removeprefix("Authors: "))
        n,f,g=overlap(p["authors"],actual)
        if n<min(2,len(p["authors"])) or f<.6:
            continue
        for href in authors.getprevious().xpath(".//a/@href"):
            match=public_link.fullmatch(href)
            if match:
                yield k,match[1],feeds["cvpr26index.html"],"CVF title and author match in CVPR 2026 portal",False

def associations(metadata,eligible,known):
    variants=defaultdict(dict)
    links=defaultdict(dict)
    for k,ident,source,method,official in linked(eligible):
        if code.fullmatch(ident) and prefix+ident not in known:
            links[ident][k]=(source,method,official)
    by_key=defaultdict(list)
    by_author=defaultdict(set)
    who={}
    for k,p in eligible.items():
        by_key[key(p["title"])].append(k)
        who[k]=people(p["authors"])
        for a in who[k]:
            by_author[a].add(k)
    guessed=defaultdict(dict)
    for x in rows(cache/"possible_preprints.jsonl"):
        k=norm(x["title"])
        if k in eligible and prefix+x["arxiv"] not in known:
            guessed[x["arxiv"]][k]=x["score"]
    def add(ident,title,authors,text,reference=""):
        if prefix+ident in known:
            return
        targets=set(links[ident])if ident in links else set()
        tkey=key(title)
        targets.update(by_key.get(tkey,[]))
        if reference:
            counts=Counter(k for a in people(authors)for k in by_author.get(a,()))
            targets.update(k for k,n in counts.items()if n>=2 and n/len(who[k])>=.5)
        targets.update(guessed.get(ident,{}))
        for k in targets:
            p=eligible[k]
            if not -1<=p["year"]-2000-int(ident[:2])<=4:
                continue
            n,f,g=overlap(p["authors"],authors)
            if not n:
                continue
            equal=tkey==key(p["title"]) and len(tkey)>=20
            score=1 if equal else similarity(title,p["title"])
            related=links.get(ident,{}).get(k)
            z,ab=abstract_measure(p["abstract"],text) if text else (0,0)
            reason=""
            if (equal or score==1) and n>=1 and ab>=.70 and z>=25:
                reason="Matching title, author and abstract"
            elif equal and (n>=2 and f>=.3 or f==1):
                reason="Exact normalized title and authors"
            elif related and related[2] and (f>=.4 and n>=2 or equal):
                reason="Official author link"
            elif n>=2 and f>=.6 and g>=.5 and ab>=.43 and z>=16:
                reason="Authors and overlapping abstracts"
            elif n>=2 and f>=.6 and score>=.92:
                reason="Close title and authors"
            elif related and n>=2 and f>=.6 and g>=.6 and score>=.65:
                reason="Conference index and matching version"
            elif not related and score<.62 and ab<.18:
                continue
            rec=dict(key=k,arxiv=ident,title=p["title"],preprint=title,source=p["source"],venue=p["venue"],year=p["year"],reason=reason,score=round(score,4),shared=n,official_fraction=f,manuscript_fraction=g,abstract_overlap=ab,shared_5grams=z,index=reference or landing+ident)
            if related:
                rec["crosscheck"],rec["method"],_=related
            if ident not in variants[k] or reason and not variants[k][ident]["reason"] or ab>variants[k][ident]["abstract_overlap"] and reason:
                variants[k][ident]=rec
    frozen=catalog().replace("/resolve/","/blob/")
    for ident,title,authors,text in snapshot():
        add(ident,title,authors,text,frozen)
    for record in versions():
        add(*record)
    print("Recent matching titles",len(variants),flush=True)
    for ident,title,auth in rows(metadata/"dblp/axwriters.jsonl"):
        if not code.fullmatch(ident) or prefix+ident in known:
            continue
        if ident in guessed or ident in links or key(title) in by_key:
            add(ident,title,names(auth),"")
    for ident,records in links.items():
        for k,(source,method,official) in records.items():
            if ident in variants[k]:
                continue
            p=eligible[k]
            variants[k][ident]=dict(key=k,arxiv=ident,title=p["title"],preprint="",source=p["source"],venue=p["venue"],year=p["year"],reason="Official author link" if official else "",score=0,shared=0,official_fraction=0,manuscript_fraction=0,abstract_overlap=0,shared_5grams=0,index=landing+ident,crosscheck=source,method=method)
    emit(archive/"matches.jsonl",(x for k in sorted(variants) for x in variants[k].values()))

def publication_metadata():
    identified={}
    for path in sorted(archive.glob("published_*.json")):
        for record in obj(path)["results"]:
            if record.get("is_retracted") or not record.get("doi") or not record.get("title"):
                continue
            doi=record["doi"].split("doi.org/")[-1].lower()
            ref=record["id"].replace("https://openalex.org/","https://api.openalex.org/works/")
            for loc in record.get("locations",[]):
                for field in ("landing_page_url","pdf_url"):
                    path_match=public_link.fullmatch(loc.get(field)or"")
                    if path_match:
                        identified[doi,path_match[1]]=record["title"],ref
    return identified

def publish(eligible):
    decisions={}
    published=publication_metadata()
    path=results/"reviewed.jsonl"
    if path.exists():
        decisions={(x["key"],x["arxiv"]):x["rationale"]for x in rows(path)}
    path=results/"deferred.jsonl"
    deferred={(x["key"],x["arxiv"]) for x in rows(path)}if path.exists()else set()
    matches=[]
    pending=[]
    for m in rows(archive/"matches.jsonl"):
        if m["key"] not in eligible:
            continue
        key_pair=m["key"],m["arxiv"]
        if key_pair in deferred:
            pending.append({**m,"reason":"Topic or version pending closer review"})
            continue
        if key_pair in decisions:
            m["reason"]=decisions[key_pair]
        verified=published.get((eligible[m["key"]]["doi"].lower(),m["arxiv"]))
        if verified and (key(verified[0])==key(m["title"]) or key_pair in decisions) and m["shared"]>=2 and min(m["official_fraction"],m["manuscript_fraction"])>=.5:
            if not m["reason"]:
                m["reason"]="Matching author group and author manuscript listed under publisher DOI"
            m["crosscheck"]=verified[1]
            m["method"]="OpenAlex repository location under matching publication DOI"
        if m["reason"]:
            matches.append(m)
        else:
            pending.append(m)
    ids=Counter(m["arxiv"]for m in matches)
    titles=Counter(m["key"]for m in matches)
    packets=[]
    evidence=[]
    for m in matches:
        k=m["key"]
        ident=m["arxiv"]
        if ids[ident]!=1 or titles[k]!=1:
            pending.append({**m,"reason":"Conflicting matches"})
            continue
        p=dict(eligible[k])
        extra=prefix+ident
        p.update(arxiv=ident,pdfs=[extra,*p["pdfs"]],added_pdfs=[extra],preprint_title=m["preprint"],preprint_match=dict(similarity=m["score"],shared_authors=m["shared"],abstract_overlap=m["abstract_overlap"]),supplement_evidence=[dict(method=m["reason"],url=m["index"],pdf=extra)])
        if m.get("crosscheck"):
            p["supplement_evidence"].append(dict(method=m["method"],url=m["crosscheck"],pdf=extra))
        packets.append(p)
        evidence.append(dict(venue=p["venue"],year=p["year"],title=p["title"],route_kind=p["route_kind"],source=p["source"],preprint_title=m["preprint"],pdf=extra,index=m["index"],crosscheck=m.get("crosscheck",""),matched_authors=m["shared"],author_fraction=m["official_fraction"],title_similarity=m["score"],abstract_overlap=m["abstract_overlap"],method=m["reason"]))
    packets.sort(key=lambda p:(p["venue"]!="NeurIPS",p["confidence"]!="high",p["venue"],-p["year"],p["title"]))
    emit(archive/"held.jsonl",sorted(pending,key=lambda x:(-x["score"],x["key"])))
    emit(results/"candidates.jsonl",(p for p in packets if p["route_kind"]=="new"))
    emit(results/"reserve.jsonl",(p for p in packets if p["route_kind"]=="reserve"))
    write_csv(results/"evidence.csv",evidence)
    original=Counter((x["venue"],x["year"],x["route_kind"])for x in eligible.values())
    updated=Counter((x["venue"],x["year"],x["route_kind"])for x in packets)
    coverage=[dict(venue=v,year=y,route_kind=kind,examined=n,added=updated[v,y,kind],unresolved=n-updated[v,y,kind])for (v,y,kind),n in sorted(original.items())]
    write_csv(results/"coverage.csv",coverage)
    summary=dict(eligible=len(eligible),results=dict(Counter(p["route_kind"]for p in packets)),papers_by_venue=dict(Counter(p["venue"]for p in packets if p["route_kind"]=="new")),method=dict(Counter(x["method"] for x in evidence)),held=len(pending),snapshot=catalog().replace("/resolve/","/blob/"))
    (results/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(summary)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("metadata",type=Path)
    parser.add_argument("--publish",action="store_true")
    args=parser.parse_args()
    prepare()
    eligible,known=inputs()
    if not args.publish:
        associations(args.metadata,eligible,known)
    publish(eligible)

