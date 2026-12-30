import argparse
import csv
import json
import re
from collections import Counter,defaultdict
from pathlib import Path
from urllib.parse import urljoin,urlsplit
from lxml import html
from index_sources import emit,rows,obj,norm,clean,names,write_csv
from sources_routes03 import key,people,overlap
from sources_reconcile import similarity
from sources_routes04_meta import output,archive,focus,extra,public_link,doi_key,oa_papers,initialize,safe_repositories
from sources_routes04_pages import pages

landing="https://arxiv.org/abs/"
pdf="https://arxiv.org/pdf/"
repo={"vtechworks.lib.vt.edu","edepot.wur.nl","hss-opus.ub.ruhr-uni-bochum.de","orbilu.uni.lu","eprints.whiterose.ac.uk","hal.science","ieeexplore.ieee.org"}
records=archive/"target.jsonl"

def publication_records(folder):
    for x in oa_papers(folder):
        yield x
    for f in sorted(archive.glob("publication_*.json")):
        yield from obj(f)["results"]

def publication_index(folder,target):
    by_doi={doi_key(p["doi"]):k for k,p in target.items()if p["doi"]}
    matched={}
    for record in publication_records(folder):
        doi=doi_key(record.get("doi"))
        k=by_doi.get(doi)
        if not k or record.get("is_retracted") or not record.get("title"):
            continue
        p=target[k]
        author_list=[a.get("raw_author_name")or a["author"].get("display_name","")for a in record["authorships"]]
        n,f,g=overlap(p["authors"],author_list)
        if key(record["title"])!=key(p["title"]) or n<min(2,len(p["authors"])) or min(f,g)<.6:
            continue
        sources=set()
        for loc in record.get("locations",[]):
            if not loc.get("is_oa"):
                continue
            url=loc.get("pdf_url")or""
            match=public_link.fullmatch(url)or public_link.fullmatch(loc.get("landing_page_url")or"")
            if match and re.fullmatch(r"2[0-6]\d{2}\.\d{5}",match[1]):
                sources.add(pdf+match[1])
            elif url.startswith("https://")and urlsplit(url).hostname in repo:
                sources.add(url)
        matched[k]=dict(title=record["title"],authors=author_list,reference=record["id"].replace("https://openalex.org/","https://api.openalex.org/works/"),urls=sorted(sources))
    return matched

def collect(folder,target,prior):
    author_index=defaultdict(set)
    teams={k:people(x["authors"])for k,x in target.items()}
    for k,group in teams.items():
        for a in group:
            author_index[a].add(k)
    potential=[]
    for ident,title,raw in rows(folder/"dblp/axwriters.jsonl"):
        if not ident.startswith(("22","23","24","25","26")) or ident in prior:
            continue
        writers=names(raw)
        actual=people(writers)
        if not actual:
            continue
        hits=Counter(k for a in actual for k in author_index.get(a,()))
        for k,n in hits.items():
            if n<2 or n/len(teams[k])<.42 or n/len(actual)<.42:
                continue
            p=target[k]
            if not -1<=p["year"]-2000-int(ident[:2])<=3:
                continue
            score=similarity(p["title"],title)
            potential.append(dict(key=k,arxiv=ident,preprint=title,authors=writers,score=round(score,3),shared=n,ref_fraction=round(n/len(teams[k]),3),ms_fraction=round(n/len(actual),3),lead=norm(p["authors"][0])==norm(writers[0])))
    potential.sort(key=lambda p:(-p["score"],-p["shared"],p["key"],p["arxiv"]))
    emit(archive/"author_matches.jsonl",potential)

def document(path):
    return html.fromstring(path.read_bytes(),parser=html.HTMLParser(encoding="utf8"))

def institutional(target,publications):
    lab=archive/"tsinghua.html"
    if lab.exists():
        page=document(lab)
        blocks=[]
        for a in page.xpath('//a[starts-with(@href,"/public/publications/")]'):
            href=a.get("href","")
            if not re.fullmatch("/public/publications/[0-9a-f-]{36}[.]pdf",href):
                continue
            for b in a.iterancestors():
                text=clean(b.text_content())
                if len(text)>950:
                    break
                if len(text)>72 and len(b.xpath('.//a[starts-with(@href,"/public/publications/")]'))==1:
                    blocks.append((norm(text),urljoin(pages["tsinghua"],href)))
        for k,p in target.items():
            available={u for t,u in blocks if k in t and str(p["year"])in t and all(norm(a) in t for a in p["authors"])}
            if len(available)==1:
                yield k,available.pop(),p["title"],p["authors"],"Tsinghua University FIB Lab publication listing, title, year and every author",pages["tsinghua"],p["source"]
    selected={
        "fine":("FiNE:","static/pdfs/manuscript.pdf","Author project page, exact title and six authors"),
        "dare":("Information Seeking Behavior in LLM-Based RAG","https://pure.uva.nl/ws/files/355539182/3805712.3808537.pdf","University of Amsterdam publication record, title and both authors"),
        "zenodo":("Human vs ChatGPT:","https://zenodo.org/records/11441773/files/3589334.3648141.pdf","Open Zenodo record, DOI, contributor and corresponding publication"),
        "silo":("SILO:","https://eprints.whiterose.ac.uk/id/eprint/231319/8/SILO.pdf","White Rose Research Online, CC BY author manuscript, title and DOI"),
        "uts":("ST-LEGO:","https://opus.lib.uts.edu.au/bitstream/10453/197152/2/2113301.pdf","University of Technology Sydney, explicitly open version, DOI and title")
    }
    for label,(prefix,link,method)in selected.items():
        path=archive/(label+".html")
        if not path.exists():
            continue
        matches=[k for k,p in target.items()if p["title"].startswith(prefix)]
        if len(matches)!=1:
            continue
        k=matches[0]
        p=target[k]
        doc=document(path)
        for element in doc.xpath("//script|//style"):
            element.drop_tree()
        text=clean(doc.text_content())
        meta={a.get("name"):a.get("content") for a in doc.xpath("//meta[@name and @content]")}
        if k not in norm(text) and k!=norm(meta.get("citation_title","")):
            continue
        if link not in doc.xpath("//a/@href") and link!=meta.get("citation_pdf_url"):
            continue
        if "closed access" in text.lower() or "closedaccess" in text.lower():
            continue
        evidence=pages[label]
        url=urljoin(evidence,link)
        if label in ("fine","dare"):
            if not all(norm(a)in norm(text)for a in p["authors"]):
                continue
            yield k,url,p["title"],p["authors"],method,evidence,""
        elif k in publications and p["doi"].lower() in (text+" "+str(meta)).lower():
            if label=="uts"and"this item is open access"not in text.lower():
                continue
            if label=="silo"and "Creative Commons Attribution"not in text:
                continue
            yield k,url,p["title"],publications[k]["authors"],method,evidence,publications[k]["reference"]

def page_versions():
    for path in sorted(archive.glob("preprint_*.html")):
        doc=document(path)
        meta={a.get("name"):a.get("content") for a in doc.xpath("//meta[@name and @content]")}
        ident=path.stem.split("_")[-1]
        if meta.get("citation_pdf_url")==pdf+ident and meta.get("citation_title") and meta.get("citation_authors"):
            yield ident,dict(title=meta["citation_title"],authors=[a.strip()for a in meta["citation_authors"].split(";")],reference="https://papers.cool/arxiv/"+ident)

def publish(folder,target,prior,previous):
    snapshot=obj(archive/"snapshot.json")
    blocked=set(snapshot["blocked"])
    blocked.update(x["host"]for x in rows(archive/"queries.jsonl")if x.get("error") and "getaddrinfo failed"not in x["error"])
    candidates=defaultdict(dict)
    index=publication_index(folder,target)
    recent=dict(page_versions())
    pairs={(x["key"],x["arxiv"]):x for x in rows(archive/"author_matches.jsonl")}
    reviewed=list(rows(output/"reviewed.jsonl"))if(output/"reviewed.jsonl").exists()else[]
    overrides={(x["key"],x["arxiv"]):x for x in reviewed}
    def add(k,url,title,authors,method,proof,second=""):
        m=public_link.fullmatch(url)
        ident=m[1]if m else""
        host=urlsplit(url).hostname
        if url in previous or ident in prior or host in blocked or not url.startswith("https://"):
            return
        p=target[k]
        n,f,g=overlap(p["authors"],authors)
        if n<2 or min(f,g)<.50:
            return
        shared=sorted(a for a in p["authors"]if norm(a) in people(authors))
        candidates[k][url]=dict(venue=p["venue"],year=p["year"],doi=p["doi"],title=p["title"],source=p["source"],pdf=url,host=host,method=method,evidence=proof,crosscheck=second,version_title=title,common_authors="; ".join(shared),shared=n,published_fraction=f,manuscript_fraction=g,title_score=round(similarity(title,p["title"]),3),arxiv=ident)
    for k,record in index.items():
        for url in record["urls"]:
            m=public_link.fullmatch(url)
            if not m:
                add(k,url,record["title"],record["authors"],"OpenAlex OA location under exact DOI, title and matching authors",record["reference"])
                continue
            ident=m[1]
            choice=overrides.get((k,ident))
            if choice and choice.get("hold"):
                continue
            version=pairs.get((k,ident))
            if ident in recent and key(recent[ident]["title"])==key(target[k]["title"]) and min(overlap(target[k]["authors"],recent[ident]["authors"])[1:])>=.6:
                variant=recent[ident]
                add(k,url,variant["title"],variant["authors"],"Published DOI lists manuscript, matching revised title and authors",record["reference"],variant["reference"])
            elif version:
                if min(version["ref_fraction"],version["ms_fraction"])<.6 and not choice:
                    continue
                add(k,url,version["preprint"],version["authors"],"Published DOI lists manuscript, matching publication title and author groups",record["reference"],landing+ident)
            elif ident in recent:
                variant=recent[ident]
                if key(variant["title"])==key(target[k]["title"])or choice:
                    add(k,url,variant["title"],variant["authors"],"Published DOI lists manuscript, revised title and authors reviewed",record["reference"],variant["reference"])
    for k,url,title,authors,method,evidence,proof in institutional(target,index):
        add(k,url,title,authors,method,evidence,proof)
    for change in reviewed:
        k=change["key"]
        ident=change["arxiv"]
        if change.get("hold")or k not in target:
            continue
        p=target[k]
        variant=pairs.get((k,ident),{})
        author_group=change.get("authors")or variant.get("authors")
        title=change.get("preprint")or variant.get("preprint")
        if not title or not author_group:
            continue
        official=index.get(k,{})
        linked=pdf+ident in official.get("urls",[])
        evidence=change.get("evidence")or (official["reference"] if linked else landing+ident)
        add(k,pdf+ident,title,author_group,change["rationale"],evidence,change.get("crosscheck",landing+ident if evidence!=landing+ident else p["source"]))
    count=Counter(url for version in candidates.values()for url in version)
    evidence=[]
    packets=[]
    unresolved=[]
    source={x["key"]:x for x in rows(records)}
    for k,p in target.items():
        routes=[x for url,x in candidates[k].items()if count[url]==1]
        routes.sort(key=lambda x:(not x["arxiv"],x["host"]not in safe_repositories,x["pdf"]))
        if not routes:
            unresolved.append(dict(venue=p["venue"],year=p["year"],title=p["title"],doi=p["doi"],source=p["source"],id=source[k]["id"],status=source[k]["reason"],in_work_v4=source[k]["queued"],openalex=index.get(k,{}).get("reference","")))
            continue
        added=[r["pdf"]for r in routes]
        top=routes[0]
        packet={**p,"pdfs":list(dict.fromkeys(added+p["pdfs"])),"added_pdfs":added,"supplement_evidence":[]}
        for x in routes:
            packet["supplement_evidence"].append(dict(method=x["method"],url=x["evidence"],pdf=x["pdf"],crosscheck=x["crosscheck"]))
        if top["arxiv"]:
            packet.update(arxiv=top["arxiv"],preprint_title=top["version_title"],preprint_match=dict(similarity=top["title_score"],shared_authors=top["shared"]))
        packets.append(packet)
        evidence.extend(routes)
    packets.sort(key=lambda x:(x["venue"]not in focus,x["venue"],-x["year"],x["title"]))
    write_csv(output/"evidence.csv",evidence)
    write_csv(output/"gaps.csv",unresolved)
    emit(output/"candidates.jsonl",packets)
    existing=safe_repositories|{"ieeexplore.ieee.org"}
    lanes={
        "institutional":lambda host:host in existing and host!="arxiv.org",
        "arxiv":lambda host:host=="arxiv.org",
        "new_hosts":lambda host:host not in existing
    }
    for lane,permitted in lanes.items():
        subset=[]
        for p in packets:
            urls=[url for url in p["added_pdfs"]if permitted(urlsplit(url).hostname)]
            if not urls:
                continue
            record={**target[norm(p["title"])],"added_pdfs":urls,"pdfs":urls+[u for u in p["pdfs"]if u not in p["added_pdfs"]],"supplement_evidence":[item for item in p["supplement_evidence"]if item["pdf"]in urls]}
            if lane=="arxiv":
                record.update({x:p[x]for x in ("arxiv","preprint_title","preprint_match")})
            subset.append(record)
        emit(output/(lane+".jsonl"),subset)
    coverage=[]
    for v in (*focus,*extra):
        for y in sorted(set(p["year"]for p in target.values()if p["venue"]==v)):
            keys={k for k,p in target.items()if p["venue"]==v and p["year"]==y}
            added=[p for p in packets if p["venue"]==v and p["year"]==y]
            coverage.append(dict(venue=v,year=y,examined=len(keys),added=len(added),arxiv=sum(bool(p.get("arxiv"))for p in added),in_work_v4=sum(source[norm(p["title"])]["queued"]for p in added),unresolved=len(keys)-len(added)))
    write_csv(output/"coverage.csv",coverage)
    total=dict(snapshot=snapshot["date"],index_sha256=snapshot["index_sha256"],work_v4_sha256=snapshot["work_v4_sha256"],initial=snapshot["status"],examined=len(target),openalex_verified_publications=len(index),papers=len(packets),urls=len(evidence),unique_arxiv=sum(bool(p.get("arxiv"))for p in packets),by_venue=dict(Counter(p["venue"]for p in packets)),in_work_v4=sum(source[norm(p["title"])]["queued"]for p in packets),residual=len(unresolved),hosts=dict(Counter(x["host"]for x in evidence)),not_in_current_repository_list=sorted(set(x["host"]for x in evidence)-safe_repositories-{"ieeexplore.ieee.org"}))
    (output/"summary.json").write_text(json.dumps(total,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    print({k:v for k,v in total.items() if k not in ("initial","index_sha256","work_v4_sha256")})

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("metadata",type=Path)
    parser.add_argument("--rebuild",action="store_true")
    args=parser.parse_args()
    initialize()
    target={x["key"]:x["paper"]for x in rows(records)}
    existing=obj(archive/"prior.json")
    prior=set(existing["arxiv"])
    if args.rebuild or not (archive/"author_matches.jsonl").exists():
        collect(args.metadata,target,prior)
    publish(args.metadata,target,prior,set(existing["other"]))

