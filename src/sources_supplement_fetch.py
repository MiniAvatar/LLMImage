import argparse
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
from index_sources import root, rows, obj, norm

archive = root / "cache" / "sources" / "supplement"
material = root / "data" / "sources" / "supplement"
ledger = root / "logs" / "sources" / "supplement"
source = root / "data" / "sources" / "candidates.jsonl"
focus = ("TPAMI","SIGIR","WWW","KDD")

def prepare():
    for d in (archive,material,ledger):
        if not d.exists():
            d.mkdir(parents=True,exist_ok=True)

def doi_key(s):
    return (s or "").lower().removeprefix("https://doi.org/").strip()

def needs(p):
    return not any("dl.acm.org" not in u for u in p["pdfs"])

def priority(p):
    return p["venue"] in focus or p["year"]==2027

def local_oa(r):
    for y in (24,25,26):
        path = r / f"dm/kdoa{y}.json"
        if path.exists():
            for item in obj(path)["results"]:
                if item.get("doi"):
                    yield item

class StopRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def request(kind,batch):
    signature = hashlib.sha256("\n".join(batch).encode()).hexdigest()[:16]
    target = archive/(kind+"_"+signature+".json")
    if target.exists():
        return True
    data = None
    if kind=="oa":
        params = {"filter":"doi:"+"|".join(batch),"per_page":len(batch),"select":"id,doi,title,locations,authorships,is_retracted,publication_year"}
        url = "https://api.openalex.org/works?"+urlencode(params,safe=":/,")
    elif kind=="dc":
        query="doi:("+" OR ".join('"10.48550/arxiv.'+ident+'"' for ident in batch)+")"
        url="https://api.datacite.org/dois?"+urlencode({"query":query,"page[size]":len(batch)})
    elif kind=="s2":
        url = "https://api.semanticscholar.org/graph/v1/paper/batch?fields=title,externalIds,openAccessPdf,authors"
        data = json.dumps({"ids":["DOI:"+v for v in batch]}).encode()
    else:
        raise ValueError("Unknown index")
    record = dict(time=datetime.now(timezone.utc).isoformat(),kind=kind,name=target.name,count=len(batch),host=urlsplit(url).hostname)
    headers = {"User-Agent":"LLMImage/1.0 (public bibliography)","Accept":"application/json"}
    if data:
        headers["Content-Type"]="application/json"
    try:
        with build_opener(StopRedirect).open(Request(url,data=data,headers=headers),timeout=32) as response:
            if response.status!=200 or "json" not in response.headers.get_content_type():
                raise ValueError("Unexpected response")
            raw = response.read(8500000)
            if len(raw)==8500000:
                raise ValueError("Oversize response")
            result = json.loads(raw)
            items = result["results"] if kind=="oa" else result["data"] if kind=="dc" else result
            if not isinstance(items,list):
                raise ValueError("Unexpected items")
            temp = target.with_suffix(".part")
            temp.write_bytes(raw)
            temp.replace(target)
            record.update(returned=len([x for x in items if x]),sha256=hashlib.sha256(raw).hexdigest(),bytes=len(raw))
    except Exception as exc:
        record.update(error=str(exc)[:160])
    with (ledger/"queries.jsonl").open("a",encoding="utf8") as stream:
        stream.write(json.dumps(record,ensure_ascii=False)+"\n")
    print(record,flush=True)
    return "error" not in record and record.get("returned",0)>0

def preprints():
    path=archive/"version_ids.json"
    if not path.exists():
        ids={row["url"].split("/")[-1] for row in rows(archive/"held.jsonl") if row.get("reason")=="Check version"}
        ids.update("2611.00236 2609.05258 2609.34205 2607.06507 2606.06087 2609.38108 2506.08277 2605.14220 2609.36830".split())
        path.write_text(json.dumps(sorted(ids)),encoding="utf8")
    batch=[x for x in obj(path) if re.fullmatch(r"2[0-6]\d\d\.\d{5}",x)]
    for offset in range(0,min(200,len(batch)),50):
        if not request("dc",batch[offset:offset+50]):
            break
        time.sleep(8)

def main():
    arg = argparse.ArgumentParser()
    arg.add_argument("metadata",type=Path)
    arg.add_argument("--kind",choices=["oa","s2","dc"],default="oa")
    arg.add_argument("--other",action="store_true")
    args = arg.parse_args()
    prepare()
    if args.kind=="dc":
        return preprints()
    known = {doi_key(p["doi"]) for p in local_oa(args.metadata)} if args.kind=="oa" else set()
    if args.kind=="s2" and (material/"candidates.jsonl").exists():
        known.update(doi_key(p["doi"]) for p in rows(material/"candidates.jsonl"))
    papers = [p for p in rows(source) if needs(p) and p["doi"] and (priority(p) if not args.other else not priority(p) and p["confidence"]=="high")]
    papers.sort(key=lambda p:(p["year"]!=2027,p["venue"]!="TPAMI",p["confidence"]!="high",p["year"],p["venue"],p["doi"]))
    batch = [doi_key(p["doi"]) for p in papers if doi_key(p["doi"]) not in known and re.fullmatch(r"10\.\d{4,9}/[a-z0-9./_-]+",doi_key(p["doi"]))]
    width = 50 if args.kind=="oa" else 300
    maximum = 16 if args.kind=="oa" else 4
    print(len(batch),"target records",flush=True)
    for offset in range(0,min(len(batch),width*maximum),width):
        if not request(args.kind,batch[offset:offset+width]):
            break
        if offset+width<len(batch):
            time.sleep(9)

if __name__ == "__main__":
    main()

