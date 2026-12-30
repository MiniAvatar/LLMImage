import argparse
import json
import re
from collections import Counter, defaultdict
from urllib.parse import urljoin, urlsplit
from pathlib import Path
from index_sources import clean, emit, names, norm, obj, rows, write_csv
from sources_reconcile import similarity
from sources_supplement_fetch import archive, doi_key, local_oa, material, needs, prepare, priority, source
from sources_supplement_events import public_sites

arxiv = re.compile(r"https?://(?:www\.)?arxiv\.org/(?:pdf|abs)/((?:2[0-6]|1[5-9])\d{2}\.\d{4,5})(?:v\d+)?(?:\.pdf)?(?:[?#].*)?$")
announced = {
    "2609.24812":("AAAI","https://iamtonymwt.github.io/","MSI-Bench"),
    "2606.19595":("AAAI","https://iamtonymwt.github.io/","IHBench"),
    "2610.19705":("ICLR","https://github.com/ulab-uiuc/LLMRouter","RouteWeaver"),
    "2611.00236":("ICLR",public_sites["zhou"],"ProLand"),
    "2609.05258":("ICLR",public_sites["zhou"],"Ask Before You Optimize"),
    "2609.34205":("ICLR",public_sites["zhou"],"OPT-Zero"),
    "2607.06507":("AAAI",public_sites["zhou"],"DynaKRAG"),
    "2606.06087":("AAAI",public_sites["zhou"],"LatentSkill"),
    "2609.38108":("ICLR",public_sites["oota"],"Do LLM Agents Execute the Plans They Declare"),
    "2506.08277":("ICLR",public_sites["oota"],"Task-conditioned probing of instruction-tuned multimodal LLMs"),
    "2605.14220":("ICLR",public_sites["ling"],"Diagnosing Training Inference Mismatch"),
    "2609.36830":("ICLR",public_sites["ling"],"Where Does Staleness Accumulate"),
    "2610.12304":("ICLR",public_sites["graph"],"Looking Inside LLMs"),
    "2610.18860":("ICLR",public_sites["graph"],"AesCode"),
    "2608.03700":("AAAI",public_sites["feng"],"When Agents Learn to Be You"),
    "2610.09941":("ICLR",public_sites["feng"],"Purifying Backdoored Large Vision-Language Models"),
    "2610.13314":("ICLR",public_sites["feng"],"NEAR: Neighborhood-Aware Residuals for Memory Retrieval"),
    "2606.15455":("ICLR",public_sites["feng"],"Understanding Diversity Collapse in RLVR"),
    "2610.27524":("ICLR",public_sites["feng"],"MemDev-Bench"),
    "2610.13277":("ICLR",public_sites["feng"],"Beyond the Final Embedding"),
    "2609.08452":("ICLR",public_sites["feng"],"SRPO: Setwise Relative Policy Optimization"),
    "2609.23640":("ICLR",public_sites["feng"],"A Turing-Test Gap in Preference Alignment"),
}
author_titles = {
    "2611.00236":"ProLand: A New Infeasible Manifold Optimization Method for LoRA Fine-Tuning",
    "2609.34205":"OPT-Zero: Data-Free Fine-Tuning of Language Models for Optimization Modeling",
    "2506.08277":"Task-conditioned probing of instruction-tuned multimodal LLMs: Region-specific brain alignment patterns under naturalistic stimuli",
    "2605.14220":"Diagnosing Training Inference Mismatch in LLM Reinforcement Learning via a Zero-Mismatch Reference",
    "2609.23640":"Are Human-Aligned LLMs Models of Humans? A Turing-Test Gap in Preference Alignment",
    "2610.27524":"MemDev-Bench: Does Memory Help Code Agents? Benchmarking Memory Systems over Real Repository Histories",
}

def registry():
    for path in sorted(archive.glob("dc_*.json")):
        for entry in obj(path)["data"]:
            record=entry["attributes"]
            doi=record["doi"].lower()
            if not doi.startswith("10.48550/arxiv."):
                continue
            ident=doi.split("arxiv.")[-1]
            if int(record["publicationYear"])>2026 or not record["titles"]:
                continue
            title=clean(record["titles"][0]["title"])
            authors=[(a.get("givenName","")+" "+a.get("familyName","")).strip() or a.get("name","") for a in record["creators"]]
            description=next((x["description"] for x in record.get("descriptions",[]) if x["descriptionType"]=="Abstract"),"")
            if title and any(authors):
                yield ident,(title,authors,description,"https://api.datacite.org/dois/"+doi)

def oa_papers(r):
    yield from local_oa(r)
    for path in sorted(archive.glob("oa_*.json")):
        yield from obj(path)["results"]

def canonical(authors):
    return {norm(a) for a in authors if len(norm(a))>=4}

def overlap(a,b):
    a,b=canonical(a),canonical(b)
    common=len(a&b)
    return common,common/max(1,min(len(a),len(b)))

def official_match(x,data):
    if norm(x["title"])!=norm(data["title"]):
        return None
    count,ratio=overlap(x["authors"],data["authors"])
    if count<min(2,len(x["authors"])) or ratio<.6:
        return None
    return count

def institutional_pdf(url):
    if not url or len(url)>650:
        return False
    u=urlsplit(url)
    patterns={
        "dr.ntu.edu.sg":r"/bitstreams/[a-z0-9-]+/download",
        "ora.ox.ac.uk":r"/objects/uuid:[a-z0-9-]+/files/[a-z0-9]+",
        "orbilu.uni.lu":r"/bitstream/[\w./-]+\.pdf",
        "hal.science":r"/hal-\d+v\d+/file/[\w.-]+\.pdf",
        "ink.library.smu.edu.sg":r"/cgi/viewcontent\.cgi\?article=\d+&context=sis_research",
        "ieeexplore.ieee.org":r"/ielx8/\d+/\d+/(\d+)\.pdf\?arnumber=\1",
    }
    if u.hostname in patterns and re.fullmatch("https://"+re.escape(u.hostname)+patterns[u.hostname],url):
        return True
    return bool(u.scheme=="https" and not u.username and not u.password and not u.port and (u.hostname or "").endswith((".edu",".edu.sg",".ac.uk",".edu.au",".ac.jp",".edu.hk",".edu.cn",".edu.tw",".uniroma1.it",".ac.in",".gov",".inria.fr",".ac.kr")) and u.path.lower().endswith(".pdf") and not u.query and not u.fragment)

def metadata_links(r):
    from lxml import html
    path=archive/"chen.html"
    if path.exists():
        page=html.fromstring(path.read_bytes(),parser=html.HTMLParser(encoding="utf8"))
        for block in page.xpath('//div[@class="acts"][.//a[@href="paper/TPAMI_2024_VisualHow.pdf"]]'):
            fields=dict(re.findall(r"(title|author|doi)\s*=\s*\{([^{}]+)\}",block.text_content()))
            if fields.get("doi")!="10.1109/TPAMI.2024.3357631":
                continue
            authors=[" ".join(reversed(a.split(", "))) for a in fields["author"].split(" and ")]
            href=block.xpath('.//a[normalize-space()="Author manuscript"]/@href')
            if href==["paper/TPAMI_2024_VisualHow.pdf"]:
                yield dict(doi=doi_key(fields["doi"]),title=fields["title"],authors=authors,proof=public_sites["chen"],pdf=urljoin(public_sites["chen"],href[0]),method="Author manuscript with matching BibTeX DOI")
    for p in oa_papers(r):
        doi=doi_key(p.get("doi"))
        if not doi or not p.get("title") or p.get("is_retracted") or not (p.get("id") or "").startswith("https://openalex.org/W"):
            continue
        authors=[a.get("raw_author_name") or a["author"].get("display_name") or "" for a in p["authorships"]]
        evidence=p["id"].replace("https://openalex.org/","https://api.openalex.org/works/")
        for loc in p.get("locations",[]):
            if not loc.get("is_oa"):
                continue
            url=loc.get("pdf_url") or ""
            match=arxiv.fullmatch(url) or arxiv.fullmatch(loc.get("landing_page_url") or "")
            if match:
                ident=match[1]
                if loc.get("id","").lower().startswith("pmh:oai:arxiv.org:") and loc["id"].split(":")[-1]!=ident:
                    continue
                url="https://arxiv.org/pdf/"+ident
            elif not institutional_pdf(url):
                continue
            yield dict(doi=doi,title=p["title"],authors=authors,proof=evidence,pdf=url,method="OpenAlex DOI location")
    for path in sorted(archive.glob("s2_*.json")):
        for p in obj(path):
            if not p or not p.get("title") or not p.get("paperId"):
                continue
            ext=p.get("externalIds") or {}
            doi=doi_key(ext.get("DOI"))
            if not doi:
                continue
            ident=ext.get("ArXiv") or ""
            urls=[]
            direct=(p.get("openAccessPdf") or {}).get("url")
            if arxiv.fullmatch("https://arxiv.org/pdf/"+ident):
                urls.append("https://arxiv.org/pdf/"+ident)
            if direct and institutional_pdf(direct):
                urls.append(direct)
            for url in urls:
                yield dict(doi=doi,title=p["title"],authors=[a["name"]for a in p.get("authors",[])if a.get("name")],proof="https://www.semanticscholar.org/paper/"+p["paperId"],pdf=url,method="Semantic Scholar DOI mapping")

def authors_snapshot(r,identifiers):
    with (r/"dblp/axwriters.jsonl").open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line[2:12] in identifiers:
                ident,title,authors=json.loads(line)
                yield ident,(title,names(authors))

def review_records():
    source=material/"reviewed.jsonl"
    if source.exists():
        yield from rows(source)

def early(papers,lookup,existing,registered):
    labels={norm(p["title"])for p in papers}
    for ident,(venue,evidence,tag) in announced.items():
        if ident not in lookup:
            continue
        old,authors=lookup[ident]
        title=author_titles.get(ident,old)
        url="https://arxiv.org/pdf/"+ident
        if norm(title) in labels or url in existing or norm(tag) not in norm(title):
            continue
        proofs=[dict(method="author acceptance statement",url=evidence,named=tag)]
        if ident in registered:
            proofs.append(dict(method="DataCite registered author manuscript",url=registered[ident][3]))
        confidence="medium" if ident in {"2610.13314","2610.13277","2611.00236"} else "high"
        paper=dict(title=title,authors=authors,venue=venue,year=2027,source="https://arxiv.org/abs/"+ident,pdfs=[url],doi="",abstract="",track="Conference",publication_year=2000+int(ident[:2]),arxiv=ident,evidence=evidence,confidence=confidence,public_version="author manuscript",supplement_evidence=proofs,added_pdfs=[url])
        if norm(old)!=norm(title):
            paper["preprint_title"]=old
        yield paper

def collect(r):
    papers=list(rows(source))
    known={u for p in papers for u in p["pdfs"]}
    base={doi_key(p["doi"]):p for p in papers if needs(p) and p["doi"]}
    records=defaultdict(lambda:defaultdict(dict))
    held=[]
    seen=Counter()
    for data in metadata_links(r):
        doi=data["doi"]
        if doi not in base:
            continue
        x=base[doi]
        match=official_match(x,data)
        if not match:
            held.append(dict(doi=doi,method=data["method"],reason="Cross-index title or authors differ",external=data["title"],url=data["proof"]))
            continue
        pdf=data["pdf"]
        if pdf in known:
            held.append(dict(doi=doi,method=data["method"],reason="Used by a different source",url=pdf))
            continue
        evidence=dict(method=data["method"],url=data["proof"],matched_authors=match,pdf=pdf)
        records[doi][pdf][data["proof"]]=evidence
    checked={}
    for data in review_records():
        doi=doi_key(data["doi"])
        if doi not in base:
            continue
        ident=data["arxiv"]
        pdf="https://arxiv.org/pdf/"+ident
        if pdf in known or not arxiv.fullmatch(pdf) or not records.get(doi,{}).get(pdf) or norm(data["title"])!=norm(base[doi]["title"]):
            continue
        checked[doi,pdf]=data
        records[doi][pdf][data["proof"]]=dict(method=data["method"],url=data["proof"],pdf=pdf)
    for links in records.values():
        seen.update(links.keys())
    identifiers=set(announced)
    for url in seen:
        m=arxiv.fullmatch(url)
        if m:
            identifiers.add(m[1])
    lookup=dict(authors_snapshot(r,identifiers))
    lookup.setdefault("2611.00236",(author_titles["2611.00236"],["Chenyu Zhou","Yuxuan Zeng","Qi Deng","Dongdong Ge","Yinyu Ye"]))
    registered=dict(registry())
    for ident,(title,authors,_,_) in registered.items():
        if ident in identifiers:
            lookup[ident]=title,authors
    results=list(early(papers,lookup,known|set(seen),registered))
    for doi,links in records.items():
        p=dict(base[doi])
        extra=[]
        evidence=[]
        for url,proofs in links.items():
            if seen[url]>1:
                held.append(dict(doi=doi,reason="Multiple source DOIs",url=url))
                continue
            m=arxiv.fullmatch(url)
            if m:
                ident=m[1]
                if not -1<=p["year"]-2000-int(ident[:2])<=5 or p.get("arxiv"):
                    held.append(dict(doi=doi,reason="Conflicting year or preprint",url=url))
                    continue
                if ident in lookup:
                    title,authors=lookup[ident]
                    count,ratio=overlap(p["authors"],authors)
                    score=similarity(title,p["title"])
                    verified=norm(title)==norm(p["title"]) and count>=1 or score>=.92 and count>=2 and ratio>=.6
                    corroborated=len(proofs)>=2 and count>=2 and ratio>=.6 and score>=.66
                    reviewed=(doi,url) in checked and count>=2 and ratio>=.6
                    if not (verified or corroborated or reviewed):
                        held.append(dict(doi=doi,title=p["title"],reason="Check version",preprint=title,shared=count,ratio=round(ratio,3),score=round(score,4),url=url,sources=list(proofs)))
                        continue
                    p["preprint_title"]=title
                    p["preprint_match"]=dict(similarity=round(score,4),shared_authors=count)
                    if ident in registered:
                        evidence.append(dict(method="DataCite registered author manuscript",url=registered[ident][3],pdf=url,matched_authors=count))
                else:
                    held.append(dict(doi=doi,title=p["title"],reason="Missing independent preprint metadata",url=url,sources=list(proofs)))
                    continue
                p["arxiv"]=ident
            extra.append(url)
            evidence.extend(proofs.values())
        if extra:
            p["added_pdfs"]=sorted(extra,key=lambda u:"arxiv.org" not in u)
            p["pdfs"]=p["added_pdfs"]+p["pdfs"]
            p["supplement_evidence"]=evidence
            results.append(p)
    results.sort(key=lambda p:(not priority(p),p["year"]!=2027,["high","medium","review"].index(p["confidence"]),p["venue"],p["year"],p["title"]))
    return papers,results,held

def save(papers,results,held):
    if not results:
        raise ValueError("No verifiable entries")
    urls=[u for p in results for u in p["added_pdfs"]]
    if len(urls)!=len(set(urls)) or len(set(norm(x["title"]) for x in results))!=len(results):
        raise ValueError("Overlapping supplement entries")
    if set(urls) & {u for p in papers for u in p["pdfs"]}:
        raise ValueError("Duplicate existing URL")
    emit(material/"candidates.jsonl",results)
    emit(archive/"held.jsonl",held)
    emit(material/"early.jsonl",[p for p in results if not p["doi"]])
    evidence=[]
    for p in results:
        for item in p["supplement_evidence"]:
            evidence.append(dict(venue=p["venue"],year=p["year"],title=p["title"],doi=p["doi"],source=p["source"],pdf=item.get("pdf") or p["added_pdfs"][0],reference=item["url"],method=item["method"],preprint_title=p.get("preprint_title",""),matched_authors=item.get("matched_authors","")))
    write_csv(material/"evidence.csv",evidence)
    group=lambda p:(p["venue"],p["year"])
    before=Counter(group(p)for p in papers if needs(p))
    current=Counter(group(p)for p in results if not p["doi"])
    recovered=Counter(group(p)for p in results if p["doi"])
    coverage=[dict(venue=v,year=y,initial_gap=before[v,y],with_new_entry=recovered[v,y],gap_left=before[v,y]-recovered[v,y],new_acceptances=current[v,y]) for v,y in sorted(set(before)|set(current)) if v in ("TPAMI","SIGIR","WWW","KDD") or y==2027 or recovered[v,y]]
    write_csv(material/"coverage.csv",coverage)
    resolved={doi_key(x["doi"]) for x in results if x["doi"]}
    unresolved=[dict(venue=p["venue"],year=p["year"],title=p["title"],doi=p["doi"],source=p["source"],confidence=p["confidence"],issue="publisher only" if p["pdfs"] else "missing PDF") for p in papers if needs(p) and priority(p) and doi_key(p["doi"]) not in resolved]
    write_csv(material/"gaps.csv",unresolved)
    summary=dict(records=len(results),extra_versions=sum(recovered.values()),new_acceptances=sum(current.values()),previously_no_link=sum(p["doi"]!="" and len(p["added_pdfs"])==len(p["pdfs"])for p in results),hosts=dict(Counter(urlsplit(u).hostname for u in urls)),high=sum(x["confidence"]=="high"for x in results),unconfirmed=dict(Counter(x["reason"]for x in held)))
    (material/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(summary)
    print(Counter(x["venue"] for x in results))

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("metadata",type=Path)
    prepare()
    save(*collect(parser.parse_args().metadata))

