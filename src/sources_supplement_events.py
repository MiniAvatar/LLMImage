import argparse
import hashlib
import json
import re
import time
from datetime import datetime,timezone
from urllib.request import Request,build_opener
from lxml import html
from index_sources import clean
from sources_supplement_fetch import archive,ledger,prepare,StopRedirect

public_sites={
    "zhou":"https://0xzhouchenyu.github.io/publications/",
    "oota":"https://subbareddy248.github.io/",
    "ling":"https://neawhen.github.io/neiwen.github.io/publications/",
    "graph":"https://graph-and-geometric-learning.github.io/publications",
    "feng":"https://lfeng1995.github.io/",
    "ma":"https://iamtonymwt.github.io/",
    "chen":"https://chenxy99.github.io/publications.html",
    "yang":"https://ylingfeng.github.io/",
    "lan":"https://lan-long.github.io/publications.html",
    "zhu":"https://zhufengx.github.io/",
    "fcprompt":"https://github.com/llcllc1997/FCPrompt",
    "pan":"https://panzhous.github.io/publication/",
    "cluster":"https://github.com/uyzhang/Cluster-Adapter",
    "qi":"https://zhongangqi.github.io/index.html",
}

def fetch():
    prepare()
    for key,url in public_sites.items():
        path=archive/(key+".html")
        if path.exists():
            continue
        entry=dict(time=datetime.now(timezone.utc).isoformat(),url=url)
        try:
            request=Request(url,headers={"User-Agent":"LLMImage/1.0 (public bibliography)","Accept":"text/html"})
            with build_opener(StopRedirect).open(request,timeout=28) as response:
                if response.status!=200 or response.headers.get_content_type()!="text/html":
                    raise ValueError("Expected author publication list")
                raw=response.read(4000000)
                if len(raw)>=4000000:
                    raise ValueError("Unexpected size")
                path.write_bytes(raw)
                entry.update(bytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
        except Exception as exc:
            entry.update(error=str(exc)[:110])
        print(entry,flush=True)
        with (ledger/"announcements.jsonl").open("a",encoding="utf8")as f:
            f.write(json.dumps(entry)+"\n")
        if entry.get("error","").startswith("HTTP Error 429"):
            break
        time.sleep(7)

def announcements():
    for key,url in public_sites.items():
        path=archive/(key+".html")
        if not path.exists():
            continue
        page=html.fromstring(path.read_bytes(),parser=html.HTMLParser(encoding="utf8"))
        seen=set()
        for a in page.xpath("//a[@href]"):
            ident=re.search(r"arxiv\.org/(?:abs|pdf)/(2[456]\d\d\.\d{4,5})",a.get("href",""),re.I)
            if not ident or ident[1] in seen:
                continue
            for node in a.iterancestors():
                text=clean(node.text_content())
                if len(text)>3800:
                    break
                if len(text)<76 or not re.search(r"(?:AAAI|ICLR|KDD|ICSE)\s*['’(]?\s*(?:20)?27",text,re.I):
                    continue
                seen.add(ident[1])
                yield key,ident[1],text
                break

if __name__=="__main__":
    arg=argparse.ArgumentParser()
    arg.add_argument("--fetch",action="store_true")
    if arg.parse_args().fetch:
        fetch()
    for name,ident,entry in announcements():
        print(name,ident,entry[:170])

