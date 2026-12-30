import argparse
import gzip
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit,urlencode
from urllib.request import Request,build_opener,HTTPRedirectHandler
from index_sources import root, obj,rows

archive=root/"cache"/"sources"/"routes03"
results=root/"data"/"sources"/"routes03"
dataset="yufan/arxiv-metadata-2020-2026"
base="https://huggingface.co"
permitted={"huggingface.co","hf.co","api.openalex.org"}
MiB=1024**2

def prepare():
    for directory in (archive,results):
        if not directory.exists():
            directory.mkdir(exist_ok=True,parents=True)

def safe(url):
    address=urlsplit(url)
    if address.scheme!="https" or address.username or address.password or address.port or not any(address.hostname==key or address.hostname.endswith("."+key) for key in permitted):
        raise ValueError("Unapproved metadata host")
    if address.path.lower().endswith((".pdf",".pptx",".ppt",".png",".jpeg",".jpg")):
        raise ValueError("Unexpected media link")

class Redirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        safe(newurl)
        return super().redirect_request(req,fp,code,msg,headers,newurl)

def log(event):
    with (archive/"access.jsonl").open("a",encoding="utf8") as f:
        f.write(json.dumps(event,ensure_ascii=False)+"\n")
    print({**event,"url":event["url"].split("?")[0]},flush=True)

def bounded(path,limit):
    total=sum(p.stat().st_size for p in archive.rglob("*") if p.is_file())
    if total+limit>98*MiB:
        raise ValueError("Cache ceiling")
    return path

def get(url,key,maximum,region=None):
    safe(url)
    path=archive/key
    if path.exists():
        return path
    bounded(path,maximum)
    headers={"User-Agent":"LLMImage/1.0 (bibliographic metadata)","Accept-Encoding":"identity"}
    if region:
        headers["Range"]=region
    event=dict(url=url,requested=region,time=datetime.now(timezone.utc).isoformat())
    try:
        with build_opener(Redirect).open(Request(url,headers=headers),timeout=40) as response:
            mime=response.headers.get_content_type().lower()
            if "pdf" in mime or mime.startswith(("image/","video/","text/html")):
                raise ValueError("Expected metadata")
            if region and response.status!=206:
                raise ValueError("Metadata range not supported")
            size=int(response.headers.get("Content-Length","0"))
            if size>maximum:
                raise ValueError("Declared response too large")
            body=[]
            total=0
            while True:
                block=response.read(262144)
                if not block:
                    break
                total+=len(block)
                if total>maximum:
                    raise ValueError("Metadata too large")
                body.append(block)
                if maximum>=5*MiB:
                    time.sleep(.22)
            data=b"".join(body)
            if data.startswith(b"%PDF") or len(data)<5 or (size and size!=total):
                raise ValueError("Invalid metadata")
            checksum=hashlib.sha256(data).hexdigest()
            if key.endswith(".gz"):
                data=gzip.compress(data,compresslevel=3)
            tmp=path.with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(path)
            event.update(content_hash=checksum,status=response.status,bytes=total,saved=len(data),type=mime,region=response.headers.get("Content-Range"))
    except Exception as e:
        log({**event,"error":str(e).split("?")[0][:140]})
        return None
    log(event)
    return path

def inventory():
    path=get(base+"/api/datasets/"+dataset,"dataset.json",2*MiB)
    if not path:
        return
    payload=obj(path)
    entries=[x["rfilename"] for x in payload["siblings"] if "2026" in x["rfilename"]]
    print(payload.get("sha"),entries[:25],flush=True)

def catalog():
    version=obj(archive/"dataset.json")["sha"]
    return base+"/datasets/"+dataset+"/resolve/"+version+"/Computer_Science/2026/metadata.jsonl"

def latest():
    size=36*MiB
    raw=get(catalog(),"latest.jsonl.gz",size,"bytes=-"+str(size))
    if raw:
        with gzip.open(raw,"rb") as stream:
            stream.readline()
            first=json.loads(stream.readline())
            last=first
            count=1
            for line in stream:
                if line.strip():
                    last=json.loads(line)
                    count+=1
            print(count,first.get("arxiv_id"),last.get("arxiv_id"))

def version_metadata(extended=False):
    ids=archive/("other_ids.json" if extended else "version_ids.json")
    if not ids.exists():
        candidates=[m for m in rows(archive/"held.jsonl") if m["year"]>=2025 and m["venue"] in {"NeurIPS","ICLR","CVPR","ICCV"} and not m["abstract_overlap"] and m["shared"]>=2 and m["official_fraction"]>=.5 and m["manuscript_fraction"]>=.5]
        if extended:
            done=set(obj(archive/"version_ids.json"))
            candidates=[m for m in rows(archive/"held.jsonl") if m["arxiv"]not in done and m["score"]>=.6 and m["shared"]>=2 and m["official_fraction"]>=.6 and m["manuscript_fraction"]>=.6]
        candidates.sort(key=lambda m:(m["venue"]=="ICLR",m["venue"]!="NeurIPS",-m["score"]))
        examples=list(dict.fromkeys(m["arxiv"] for m in candidates if re.fullmatch(r"2[0-6]\d{2}\.\d{5}",m["arxiv"])))[:350 if extended else 400]
        ids.write_text(json.dumps(examples),encoding="utf8")
    if any(x.get("error") and "api.openalex.org" in x["url"] for x in rows(archive/"access.jsonl")):
        return
    todo=obj(ids)
    for offset in range(0,len(todo),50):
        name=f"oa_{offset+(400 if extended else 0):03d}.json"
        if (archive/name).exists():
            continue
        batch=todo[offset:offset+50]
        params={"filter":"doi:"+"|".join("10.48550/arxiv."+x for x in batch),"per_page":len(batch),"select":"id,doi,title,authorships,is_retracted,abstract_inverted_index"}
        result=get("https://api.openalex.org/works?"+urlencode(params,safe=":/,"),name,3*MiB)
        if not result:
            break
        data=obj(result)["results"]
        count=sum(bool(x.get("abstract_inverted_index"))for x in data)
        print("Retrieved",len(data),"with abstract",count,flush=True)
        if count<len(batch)*.2:
            break
        time.sleep(16 if extended else 12)

def preceding():
    cursor=303109575
    size=32*MiB
    raw=get(catalog(),"preceding.jsonl.gz",size+32768,f"bytes={cursor-size}-{cursor+32767}")
    if raw:
        with gzip.open(raw,"rb") as stream:
            stream.readline()
            first=json.loads(stream.readline())
            last=first
            count=1
            for line in stream:
                if line.endswith(b"\n"):
                    last=json.loads(line)
                    count+=1
            print(count,first.get("arxiv_id"),last.get("arxiv_id"))

def publication_locations():
    if any(x.get("error") and "getaddrinfo failed"not in x["error"] and "api.openalex.org" in x["url"] for x in rows(archive/"access.jsonl")):
        return
    target=archive/"official_ids.json"
    if not target.exists():
        publications={x["source"] for x in rows(archive/"held.jsonl") if x["shared"]>=2}
        identifiers={x["doi"].lower()for x in rows(results.parent/"candidates.jsonl") if x["source"] in publications and x["doi"]}
        records={r["id"].split("/")[-1]for f in archive.glob("oa_*.json")for r in obj(f)["results"]if not r.get("is_retracted")and (r.get("doi")or"").split("doi.org/")[-1].lower()in identifiers}
        target.write_text(json.dumps(sorted(records)),encoding="utf8")
    todo=obj(target)
    for offset in range(0,len(todo),50):
        name=f"published_{offset:03d}.json"
        if (archive/name).exists():
            continue
        batch=todo[offset:offset+50]
        params={"filter":"openalex:"+"|".join(batch),"per_page":len(batch),"select":"id,doi,title,locations,is_retracted"}
        result=get("https://api.openalex.org/works?"+urlencode(params,safe=":/,"),name,2*MiB)
        if not result:
            break
        data=obj(result)["results"]
        count=sum(any("arxiv.org/"in str(loc).lower()for loc in x.get("locations",[]))for x in data)
        print("Retrieved",len(data),"with repository location",count,flush=True)
        if count<len(batch)*.2:
            break
        if offset+50<len(todo):
            time.sleep(17)

if __name__=="__main__":
    prepare()
    parser=argparse.ArgumentParser()
    parser.add_argument("--latest",action="store_true")
    parser.add_argument("--preceding",action="store_true")
    parser.add_argument("--versions",action="store_true")
    parser.add_argument("--other-versions",action="store_true")
    parser.add_argument("--locations",action="store_true")
    args=parser.parse_args()
    if args.latest:
        latest()
    elif args.preceding:
        preceding()
    elif args.versions:
        version_metadata()
    elif args.other_versions:
        version_metadata(True)
    elif args.locations:
        publication_locations()
    else:
        inventory()

