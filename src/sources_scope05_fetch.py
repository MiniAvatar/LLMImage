import argparse
import hashlib
import json
import time
from datetime import datetime,timezone
from urllib.parse import urlsplit
from urllib.request import Request,build_opener,HTTPRedirectHandler
from index_sources import root,out,rows

base=out/"scope05"
parts=base/"metadata"
ledger=parts/"requests.jsonl"
manifests={
    "sigir25":"https://sigir2025.dei.unipd.it/accepted-papers.html",
    "feng":"https://lfeng1995.github.io/research.html",
    "video":"https://z-x-yang.github.io/publications/2027-video-understanding-at-a-glance/"
}

def prepare():
    for p in (base,parts):
        if not p.exists():
            p.mkdir(parents=True,exist_ok=True)

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args):
        return None

def load(url,key,mime="text/html",limit=3500000):
    p=urlsplit(url)
    target=parts/key
    if target.exists():
        return True
    if not p.scheme=="https" or not p.hostname or p.port or p.username or p.password or ".pdf"in p.path.lower():
        raise ValueError("Only HTTPS metadata")
    if url not in manifests.values()and p.hostname!="api.openalex.org":
        raise ValueError("Unexpected host")
    if ledger.exists()and any(x["host"]==p.hostname and x.get("error")and "getaddrinfo failed"not in x["error"]for x in rows(ledger)):
        return False
    if sum(f.stat().st_size for f in base.rglob("*")if f.is_file())+limit>40*1024**2:
        raise ValueError("Cache ceiling")
    evt=dict(url=url,host=p.hostname,file=key,time=datetime.now(timezone.utc).isoformat())
    try:
        request=Request(url,headers={"Accept":mime,"Accept-Encoding":"identity","User-Agent":"LLMImage/1.0 (public proceedings metadata)"})
        with build_opener(NoRedirect).open(request,timeout=26)as response:
            if response.status!=200 or mime!=response.headers.get_content_type()or int(response.headers.get("Content-Length")or"0")>limit:
                raise ValueError("Unexpected response")
            buf=response.read(limit+1)
            if len(buf)>limit or buf.startswith(b"%PDF"):
                raise ValueError("Invalid metadata")
            tmp=target.with_suffix(".part")
            tmp.write_bytes(buf)
            tmp.replace(target)
            evt["length"]=len(buf)
            evt["sha256"]=hashlib.sha256(buf).hexdigest()
    except Exception as e:
        evt["error"]=str(e).split("?")[0][:150]
    print({k:v for k,v in evt.items()if k!="url"},flush=True)
    with ledger.open("a",encoding="utf8") as stream:
        stream.write(json.dumps(evt,ensure_ascii=False)+"\n")
    return not evt.get("error")

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("labels",nargs="+",choices=sorted(manifests))
    args=parser.parse_args()
    prepare()
    for i,tag in enumerate(args.labels):
        if i:
            time.sleep(15)
        load(manifests[tag],tag+".html")

