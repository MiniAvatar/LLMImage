import argparse
import hashlib
import json
import re
import time
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlencode,urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from index_sources import root,out,cache,emit,rows,obj,norm,write_csv,snapshot
from sources_supplement import oa_papers,doi_key
from sources_routes03 import public_link

data=root/"data"
index=data/"index"/"candidates.jsonl"
output=out/"routes04"
archive=output/"metadata"
focus=("KDD","WWW","SIGIR","TPAMI")
extra=("ISCA","TSE","ICSE","ASE")
blocked={"dl.acm.org","openreview.net","openaccess.thecvf.com","cdn.jsdelivr.net"}
safe_repositories={"arxiv.org","pmc.ncbi.nlm.nih.gov","eprints.gla.ac.uk","opus.lib.uts.edu.au","ora.ox.ac.uk","orbilu.uni.lu","hal.science","eprints.whiterose.ac.uk","iris.uniroma1.it","chenxy99.github.io","researchportal.bath.ac.uk"}
ledger=archive/"queries.jsonl"
MB=1024**2

def prepare():
    for path in (output,archive):
        if not path.exists():
            path.mkdir(exist_ok=True,parents=True)

def time_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")

def initialize():
    prepare()
    if (archive/"snapshot.json").exists():
        return
    refs={norm(p["title"]):p for p in rows(index) if p["venue"]in focus+extra and p["confidence"]=="high"}
    queue={norm(p["title"]):p for p in rows(data/"work_v4.jsonl") if p["venue"]in focus+extra and p["confidence"]=="high"}
    gaps={norm(p["title"]):p for p in rows(data/"gaps.jsonl") if p["venue"]in focus+extra}
    used=set()
    attempted=set()
    delivered=set()
    errors={}
    for p in (index,data/"work_v4.jsonl",out/"supplement"/"candidates.jsonl",out/"routes03"/"candidates.jsonl",out/"routes03"/"reserve.jsonl"):
        for x in rows(p):
            used.update(x["pdfs"])
    for file in ("pilot","supplement","bulk_download"):
        for event in rows(root/"logs"/(file+".jsonl")):
            if event.get("pdf"):
                delivered.add(event["id"])
            for failure in event.get("errors",[]):
                if failure.get("url"):
                    url=failure["url"]
                    attempted.add(url)
                    host=urlsplit(url).hostname
                    if host and host not in ("arxiv.org",):
                        errors.setdefault(host,set()).add(failure["error"][:65])
    warnings={h:sorted(v)for h,v in errors.items()}
    skip_hosts=blocked|set(warnings)
    count=Counter()
    included=[]
    for k,p in refs.items():
        row=queue.get(k,{})
        gap=gaps.get(k,{})
        reason=gap.get("reason","")
        id=row.get("id")or gap.get("id","")
        if not reason or id in delivered:
            category="processed_or_downloaded"
        elif reason not in ("no_pdf_link","failed_download","restricted_route"):
            category=reason
        elif any(u not in attempted and urlsplit(u).hostname not in skip_hosts for u in {*row.get("pdfs",[]),*p["pdfs"]}):
            category="new_link_already_queued"
        else:
            category="target"
            included.append(dict(key=k,reason=reason,id=id,queued=k in queue,paper=p))
        count[p["venue"],category]+=1
    used_ids=sorted(set(m[1] for u in used|attempted if (m:=public_link.fullmatch(u))))
    emit(archive/"target.jsonl",included)
    with snapshot(data/"work_v4.jsonl",binary=True) as stream:
        digest=hashlib.file_digest(stream,"sha256").hexdigest()
    frozen=dict(date=time_now(),index_sha256=hashlib.sha256(index.read_bytes()).hexdigest(),work_v4_sha256=digest,status={v:{reason:n for (venue,reason),n in count.items() if v==venue}for v in focus+extra},blocked=sorted(skip_hosts))
    (archive/"prior.json").write_text(json.dumps(dict(arxiv=used_ids,errors=warnings,other=sorted(u for u in attempted|used if urlsplit(u).hostname not in blocked and not public_link.fullmatch(u) and urlsplit(u).hostname not in {"aclanthology.org","proceedings.iclr.cc","ojs.aaai.org","www.ijcai.org","proceedings.neurips.cc","raw.githubusercontent.com"}))),encoding="utf8")
    (archive/"snapshot.json").write_text(json.dumps(frozen,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(frozen["status"],flush=True)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def get(url,name,limit=MB,document=False):
    u=urlsplit(url)
    if not u.hostname or not u.scheme=="https" or u.port or u.username or u.password or u.hostname in obj(archive/"snapshot.json")["blocked"]:
        raise ValueError("Invalid host")
    if not document and u.hostname!="api.openalex.org":
        raise ValueError("Metadata only")
    if re.search(r"\.(pdf|pptx?|zip|gz|png|jpe?g|docx?)(/|$)",u.path,re.I):
        raise ValueError("File link")
    dst=archive/name
    if dst.exists():
        return True
    if ledger.exists() and any(x["host"]==u.hostname and x.get("error") and "getaddrinfo failed"not in x["error"]for x in rows(ledger)):
        return False
    if sum(f.stat().st_size for f in output.rglob("*")if f.is_file())+limit>45*MB:
        raise ValueError("Maximum cache size")
    event=dict(url=url,host=u.hostname,time=time_now(),name=name)
    mime="text/html"if document else"application/json"
    try:
        request=Request(url,headers={"User-Agent":"LLMImage/1.0 (public bibliography)","Accept":mime,"Accept-Encoding":"identity"})
        with build_opener(NoRedirect).open(request,timeout=25)as response:
            if response.status!=200 or response.headers.get_content_type()!=mime:
                raise ValueError("Unexpected metadata type")
            if int(response.headers.get("Content-Length")or"0")>limit:
                raise ValueError("Exceeded limit")
            data=response.read(limit+1)
            if len(data)>limit or data.startswith(b"%PDF"):
                raise ValueError("Invalid response")
            if not document:
                event["count"]=len(json.loads(data)["results"])
            tmp=dst.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(dst)
            event["sha256"]=hashlib.sha256(data).hexdigest()
            event["size"]=len(data)
    except Exception as e:
        event["error"]=str(e).split("?")[0][:150]
    with ledger.open("a",encoding="utf8")as f:
        f.write(json.dumps(event,ensure_ascii=False)+"\n")
    print({k:v for k,v in event.items()if k!="url"},flush=True)
    return "error"not in event

def lookup(identifiers,prefix="publication"):
    for offset in range(0,len(identifiers),50):
        batch=identifiers[offset:offset+50]
        key=hashlib.sha256("\n".join(batch).encode()).hexdigest()[:12]
        filename=prefix+"_"+key+".json"
        if (archive/filename).exists():
            continue
        params={"filter":"doi:"+"|".join(batch),"per_page":len(batch),"select":"id,doi,title,locations,authorships,is_retracted,publication_year"}
        url="https://api.openalex.org/works?"+urlencode(params,safe=":/,")
        if not get(url,filename,limit=2*MB):
            return
        if offset+50<len(identifiers):
            time.sleep(17)

def publications(folder):
    known={doi_key(p.get("doi")) for p in oa_papers(folder)}
    papers=[x["paper"] for x in rows(archive/"target.jsonl")]
    wanted=sorted(set(doi_key(p["doi"])for p in papers if p["venue"] in extra and p["doi"] and doi_key(p["doi"])not in known))
    if not all(re.fullmatch("10[.][0-9]+/[a-z0-9._/-]+",s)for s in wanted):
        raise ValueError("Invalid DOI")
    print("Publication records",len(wanted),flush=True)
    lookup(wanted)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("metadata",type=Path)
    parser.add_argument("--publications",action="store_true")
    args=parser.parse_args()
    initialize()
    if args.publications:
        publications(args.metadata)

