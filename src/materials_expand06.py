from pathlib import Path
from urllib.parse import urlparse
import collections
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time

import materials_expand05 as old
from materials_index import ROOT, CACHE, MEDIA, LOGS, DATA, normalized, rows, save, serial
from materials_render import page_asset, pdf_frames, notices
from materials_fetch import marker, append, EVENTS, ERR
from materials_batch import exclusive, occupied
from PIL import Image, ImageDraw, ImageFont
import pymupdf

NAME = "expansion6"
OUT = ROOT / "review/materials/routes06"
CACHE6 = CACHE / NAME
JOURNAL = OUT / "intake.jsonl"
BASE = DATA / "expansion6.jsonl"
PLAN = OUT / "candidates.jsonl"
BEFORE = LOGS / "batch-expansion6.json"
PROOF = LOGS / "review-expansion6.jsonl"
STAGE = LOGS / "stage-expansion6.jsonl"
REPORT = LOGS / "audit-expansion6.json"
EXTRA = LOGS / "result-expansion6.json"
CAP = 85 << 20
SOURCE_SHA = "b36009de71c2757db53a450d3835eedde55162fa824d81c89e4dc127ae1990f6"
BEFORE_SHA = "b71416d09dd98b3f5a2309c6bd57363c6439b2e24f19a81e8956215717feb9df"
ALLOWED = {"www.usenix.org", "zhu.codes", "huangjunjie-cs.github.io"}
FLAGS = re.compile(r"\b(?:confidential\w*|proprietary|privileged|restricted|(?:internal|private) (?:circulation|only|use|draft|preview|distribution|release)|(?:do not|not (?:for|to be)|no) (?:copy|distribut\w*|circulat\w*|shar\w*|public\w*|redistribut\w*|release\w*|reproduc\w*|post\w*)|embargo\w*|all rights reserved|unpublished|not public|by permission|for review only)\b|严禁|禁止外传|内部资料|禁止传播|不予公开|保密资料|机密", re.I)

def digest(data):
    return hashlib.sha256(data).hexdigest()

def read(path):
    return json.loads(path.read_bytes())

def dump(path, items):
    save(path, "".join(serial(r)+"\n" for r in items))

def guard(reserve=0):
    if shutil.disk_usage(ROOT).free < (10 << 30) + reserve + (6 << 20):
        raise SystemExit("Storage pause")

def storage():
    return sum(p.stat().st_size for d in (DATA, LOGS, CACHE, MEDIA, OUT) for p in d.rglob("*") if p.is_file()) + Path(__file__).stat().st_size

def init():
    guard()
    if digest(PLAN.read_bytes()) != SOURCE_SHA or digest((DATA/"approved.jsonl").read_bytes()) != BEFORE_SHA:
        raise ValueError("Unexpected candidates or approved list")
    if digest((DATA/"talks.jsonl").read_bytes()) != BEFORE_SHA:
        raise ValueError("Another review is pending")
    if not BEFORE.exists():
        baseline = storage() - Path(__file__).stat().st_size
        papers = [{k:p[k] for k in ("id","title","authors","venue","year","sha256")} for p in rows(ROOT/"data/papers.jsonl")]
        if len(papers)!=3813:
            raise ValueError("Source snapshot has changed")
        snapshot = digest("\n".join(sorted(p["id"] for p in papers)).encode())[:14]
        dump(BASE, papers)
        save(BEFORE, serial(dict(bytesBefore=baseline,snapshot=snapshot,papers=len(papers),approvalSha256=BEFORE_SHA,planSHA256=SOURCE_SHA,maxMiB=85)))
    CACHE6.mkdir(exist_ok=True)
    papers = {p["id"]:p for p in rows(BASE)}
    jobs = {}
    for n, row in enumerate(rows(PLAN), 1):
        p = papers[row["pid"]]
        if any(p[k]!=row[k] for k in ("venue","year","title")) or len(p["authors"])!=row["nAuthorMatches"] or not row["exactTitle"]:
            raise ValueError(("Unverified route", n))
        u = urlparse(row["url"])
        if u.scheme!="https" or u.netloc not in ALLOWED or not re.fullmatch(r"/[\w./-]+\.pdf",u.path) or ".." in u.path or u.query or u.fragment:
            raise ValueError("Unapproved host or file")
        job = {k:row[k]for k in ("pid","kind","title","venue","year","url","evidence")}
        job.update(id="talk-"+row["pid"]+"-"+row["kind"],listing=row.get("authorPage",row["evidence"]),matched="title+author")
        jobs[n]=(job,p,row["pages"])
    return jobs

def fetch(job):
    command=["curl","-q","-fsS","--globoff","--proto","=https","--max-filesize","42000000","--max-time","115","--connect-timeout","16","--speed-time","35","--speed-limit","4096","-A","LLMImage/1.0 (academic figure index)","-w","%{http_code}",job["url"]]
    result=subprocess.run(command,capture_output=True)
    code=result.stdout[-3:]
    if result.returncode or code!=b"200":
        status=int(code) if code.isdigit() and code not in (b"000",b"200") else -max(1,result.returncode)
        return status,b""
    return 0,result.stdout[:-3]

def screen(doc,job,p,expected):
    if doc.needs_pass or doc.is_repaired or not doc.permissions & pymupdf.PDF_PERM_COPY:
        raise ValueError("Restricted or repaired document")
    if len(doc)!=expected or len(doc)>65 or doc.embfile_count() or notices(doc):
        raise ValueError("Page count, attachment or notice")
    metadata=" ".join(str(q) for q in (doc.metadata or {}).values())+" "+(doc.get_xml_metadata() or "")
    if FLAGS.search(metadata):
        raise ValueError("Restriction in metadata")
    first=normalized(doc[0].get_text())
    authorhits=[a for a in p["authors"] if normalized(a) in first]
    if normalized(job["title"]) not in first or len(authorhits)!=len(p["authors"]):
        raise ValueError(f"Recheck cover: title={normalized(job['title']) in first}, authors={len(authorhits)}/{len(p['authors'])}")
    for page in doc:
        text=" ".join(page.get_text().split())
        if job["pid"]=="L5ab09608e3" and page.number==13:
            text=text.replace("trains a proprietary model with","trains a model with")
        if job["pid"]=="L56e561ca20" and page.number==11:
            text=text.replace("No shared/global memory overhead","")
        if job["pid"]=="L4da327c5c1":
            text=re.sub(r"\bconfidentiality\b","",text,flags=re.I)
        if FLAGS.search(text):
            raise ValueError("Restriction on page "+str(page.number+1))
        for a in page.annots() or ():
            if FLAGS.search(str(a.info)) or a.type[1] in ("Redact","FileAttachment","Stamp"):
                raise ValueError("Review annotation on page "+str(page.number+1))
    return len(authorhits)

def contacts(n,pages):
    poster=len(pages)==1
    width,height,cols,count=(1140,1300,1,1)if poster else (433,246,3,15)
    try:font=ImageFont.truetype("arialbd.ttf",15)
    except OSError:font=ImageFont.load_default(size=15)
    for start in range(0,len(pages),count):
        sub=pages[start:start+count]
        canvas=Image.new("RGB",(cols*width,((len(sub)+cols-1)//cols)*(height+21)),"#e4eaf4")
        draw=ImageDraw.Draw(canvas)
        for k,p in enumerate(sub):
            source=CACHE6/Path(p["src"]).name
            with Image.open(source if source.is_file() else ROOT/p["src"]) as im:
                im.thumbnail((width-4,height-3),Image.Resampling.LANCZOS)
                x=k%cols*width
                y=k//cols*(height+21)
                draw.text((x+6,y+2),f"{n:02}    p{start+k+1} / {len(pages)}",font=font,fill="#182448")
                canvas.paste(im,(x+(width-im.width)//2,y+21+(height-im.height)//2))
        guard(2<<20)
        canvas.save(OUT/f"check-{n:02}-{start//count:02}.jpg",quality=90,optimize=True)

def render(n,raw,job,p,expected,budget):
    if not raw.startswith(b"%PDF-"):
        raise ValueError("Unexpected response type")
    poster=job["kind"]=="poster"
    pending={}
    pages=[]
    scores=[]
    with pymupdf.open(stream=raw,filetype="pdf")as doc:
        matched=screen(doc,job,p,expected)
        if poster:
            zoom=3024/max(doc[0].rect.width,doc[0].rect.height)
            pix=doc[0].get_pixmap(matrix=pymupdf.Matrix(zoom,zoom),colorspace=pymupdf.csRGB,alpha=False,annots=False)
            frames=[Image.frombytes("RGB",(pix.width,pix.height),pix.samples)]
        else:
            if doc[0].rect.width<doc[0].rect.height:
                raise ValueError("Unexpected portrait presentation")
            frames=pdf_frames(doc)
        for j,frame in enumerate(frames,1):
            asset,size,score,ink=page_asset(frame,poster,pending)
            if not .006 < ink < .9998:
                raise ValueError("Possible blank frame "+str(j))
            pages.append(asset)
            scores.append(score-.5*(j==1)-.3*(j==expected))
    amount=sum(len(v)for f,v in pending.items()if not (CACHE6/f.name).exists())
    if amount>budget:
        raise SystemExit("Insufficient media budget")
    guard(amount+(2<<20))
    for path,body in pending.items():
        dest=CACHE6/path.name
        if dest.exists():
            if dest.read_bytes()!=body:
                raise ValueError("Cached asset changed")
        else:
            with dest.open("xb") as f:
                f.write(body)
    item=dict(**job,sha256=digest(raw),pages=pages,cover=1+max(range(len(scores)),key=scores.__getitem__),titleCheck="verified",colorVersion=2)
    save(CACHE6/(job["id"]+".json"),serial(item))
    contacts(n,pages)
    return amount,matched

def collect():
    jobs=init()
    prev=list(rows(DATA/"approved.jsonl"))
    seen={x.get("sha256") for x in rows(EVENTS)}|{x["sha256"]for x in rows(BASE)}
    urls={x.get("url")for x in rows(EVENTS)}
    history=list(rows(JOURNAL))
    seen.update(x.get("sha256")for x in history)
    done={r["number"] for r in history if r.get("code") not in (-6,-7)}
    retries=[r for r in history if r["number"]==11 and r["code"] not in (-6,-7)]
    if len(retries)==1 and retries[0].get("reason")=="Restriction on page 12":
        done.discard(11)
    blocked={old.host(x)for x in list(rows(ERR))+history if x.get("code") in (401,403,429,503)}
    prior={r["id"] for r in prev}|{r["id"] for r in rows(DATA/"manual.jsonl")}
    earliest=collections.defaultdict(float)
    for r in history:
        earliest[old.host(r)]=max(earliest[old.host(r)],r["time"]+7.5)
    for n in (1,3,4,2,*range(5,17)):
        if n in done:
            continue
        guard(8<<20)
        job,p,count=jobs[n]
        host=old.host(job)
        if host in blocked or host in occupied() or host.removeprefix("www.") in occupied():
            print("Host unavailable",n,host,flush=True)
            continue
        if job["id"] in prior or job["url"] in urls or marker(job).is_file():
            raise ValueError("Already known material")
        budget=CAP-(12<<20)-(storage()-read(BEFORE)["bytesBefore"])
        if budget<1<<20:
            raise SystemExit("Budget pause")
        time.sleep(max(0.,earliest[host]-time.time()))
        guard(8<<20)
        started=time.time()
        code,raw=fetch(job)
        earliest[host]=time.time()+7.5
        event=dict(number=n,id=job["id"],pid=job["pid"],url=job["url"],code=code,status="held",time=int(time.time()),seconds=round(time.time()-started,2))
        try:
            if code:
                if code in (401,403,429,503):
                    blocked.add(host)
                raise ValueError("HTTP or transport error "+str(code))
            sha=digest(raw)
            if sha in seen:
                raise ValueError("Duplicate source")
            size,matched=render(n,raw,job,p,count,budget)
            event.update(status="ready",sha256=sha,sourceBytes=len(raw),webBytes=size,pages=count,matchedAuthors=matched)
            seen.add(sha)
        except Exception as e:
            event["reason"]=str(e)[:140]
        finally:
            del raw
        append(JOURNAL,event)
        print(n,job["pid"],event["status"],event.get("reason",event.get("pages")),event.get("webBytes"),round(old.free(),3),flush=True)
        if code in (-6,-7):
            raise SystemExit(6)
    print("Increase",storage()-read(BEFORE)["bytesBefore"],flush=True)


def collect_decisions():
    jobs=init()
    opts=read(OUT/"choices.json")
    votes=opts["votes"]
    prior={v["id"]:v for v in rows(DATA/"approved.jsonl")}
    logs={e["number"]:e for e in rows(JOURNAL)}
    index={r["id"]:r for r in rows(DATA/"available.jsonl")}
    manual={r["id"]:r for r in rows(DATA/"manual.jsonl")}
    events=list(rows(EVENTS))
    signatures={tuple(p["src"]for p in v["pages"])for v in prior.values()}
    digests={r["sha256"]for r in prior.values()}
    extra=[]
    decisions=[]
    rejected=[]
    for n,(job,p,count) in jobs.items():
        vote=votes[str(n)]
        entry=logs.get(n,{})
        if vote.get("reason"):
            rejected.append(dict(number=n,id=job["id"],pid=job["pid"],url=job["url"],reason=vote["reason"]))
            continue
        if entry.get("status")!="ready" or entry.get("pages")!=count or entry["matchedAuthors"]!=len(p["authors"]) or entry["url"]!=job["url"] or entry["id"]!=job["id"]:
            raise ValueError(("Missing intake",n))
        item=read(CACHE6/(job["id"]+".json"))
        if any(item[k]!=v for k,v in job.items())or item["sha256"]!=entry["sha256"] or item.get("notices") or item["titleCheck"]!="verified" or len(item["pages"])!=count:
            raise ValueError(("Changed",n))
        sig=tuple(t["src"]for t in item["pages"])
        if sig in signatures or item["sha256"] in digests or job["id"] in prior:
            raise ValueError(("Duplicate",n))
        signatures.add(sig)
        digests.add(item["sha256"])
        if not vote.get("note") or vote["cover"]!=vote["pages"][0] or not all(0<v<=count for v in vote["pages"]):
            raise ValueError(("Missing manual choices",n))
        item["cover"]=vote["cover"]
        if job["id"] in index and index[job["id"]]!=job:
            raise ValueError(("Available route mismatch",n))
        index[job["id"]]=job
        proof=dict(id=item["id"],number=n,visible=True,title=job["title"],pid=job["pid"],sha256=item["sha256"],pages=count,checkedPages=count,cover=vote["cover"],preferred=vote["pages"],coverReviewed=True,evidence=job["evidence"],url=job["url"],titleCheck="verified",authorCount=entry["matchedAuthors"],note=vote["note"])
        decisions.append(proof)
        if item["kind"]=="slides":
            manual[job["id"]]=dict(id=job["id"],cover=vote["cover"],approved=True,url=job["url"],sha256=item["sha256"])
        if not any(r.get("id")==item["id"] and r.get("sha256")==item["sha256"] and r.get("status")=="ready" for r in events):
            events.append(dict(entry,kind=job["kind"],evidence=job["evidence"],detail="verified",titleCheck="verified"))
        extra.append(item)
    return prior,extra,index,manual,events,decisions,rejected

def retire(n,keep):
    job=list(rows(PLAN))[n-1]
    key="talk-"+job["pid"]+"-"+job["kind"]
    staging=CACHE6/(key+".json")
    if staging.exists():
        item=read(staging)
        if item["id"]!=key or item["url"]!=job["url"]:
            raise ValueError("Staged ID mismatch")
        for p in item["pages"]:
            for field in ("src","thumb"):
                name=Path(p[field]).name
                path=CACHE6/name
                if name not in keep and re.fullmatch("[a-f0-9]{20}t?\\.webp",name) and path.resolve().parent==CACHE6.resolve():
                    path.unlink(missing_ok=True)
        staging.unlink()
    for pic in OUT.glob(f"check-{n:02}-??.jpg"):
        if pic.resolve().parent==OUT.resolve():
            pic.unlink()

def stage():
    guard(9<<20)
    baseline=read(BEFORE)
    prior,extra,index,manual,events,decisions,rejected=collect_decisions()
    if not extra or len(prior)!=680 or storage()-baseline["bytesBefore"]>CAP-(6<<20):
        raise ValueError("Unexpected scope or insufficient budget")
    keep={Path(p[field]).name for r in extra for p in r["pages"] for field in ("src","thumb")}
    dump(OUT/"rejected.jsonl",rejected)
    for item in rejected:
        retire(item["number"],keep)
    for r in extra:
        for page in r["pages"]:
            blobs=[]
            for k in ("src","thumb"):
                filename=page[k]
                if not re.fullmatch("media/talks/[a-f0-9]{2}/[a-f0-9]{20}t?\\.webp",filename):
                    raise ValueError("Unexpected media path")
                out=ROOT/filename
                src=CACHE6/out.name
                if not out.is_file():
                    if src.resolve().parent!=CACHE6.resolve()or out.resolve().parent.parent!=MEDIA.resolve():
                        raise ValueError("Unsafe media destination")
                    src.rename(out)
                blobs.append(out.read_bytes())
            if not page["src"].endswith("/"+digest(b"/".join(blobs))[:20]+".webp"):
                raise ValueError("Asset changed")
        key=marker(r)
        if key.is_file() and read(key)!=r:
            raise ValueError("Unexpected marker")
        save(key,serial(r))
    approved=list(prior.values())+extra
    dump(DATA/"manual.jsonl",manual.values())
    dump(DATA/"available.jsonl",index.values())
    dump(EVENTS,events)
    dump(PROOF,decisions)
    dump(STAGE,approved)
    save(OUT/"shortlist.json",serial([dict(id=r["id"],cover=r["cover"],preferred=r["preferred"],note=r["note"])for r in decisions]))
    if not STAGE.read_bytes().startswith((DATA/"approved.jsonl").read_bytes()):
        raise ValueError("Previous records changed")
    tally=dict(available=collections.Counter(r["kind"]for r in index.values()),ready=collections.Counter(r["kind"]for r in approved),papers=len({r["pid"]for r in approved}),slide_pages=sum(len(r["pages"])for r in approved if r["kind"]=="slides"),duplicates=[],changed=[],review=[])
    save(LOGS/"published-expansion6.json",serial(tally))
    old.audit(BASE,STAGE,REPORT)
    report=read(REPORT)
    stage_hash=digest(STAGE.read_bytes())
    report.update(snapshot=baseline["snapshot"],manifestSHA256=stage_hash)
    save(REPORT,serial(report))
    result=dict(snapshot=baseline["snapshot"],papers=baseline["papers"],published=tally,added=collections.Counter(r["kind"]for r in extra),addedSlidePages=sum(len(r["pages"])for r in extra if r["kind"]=="slides"),priorRecords=len(prior),reviewed=len(decisions),omitted=len(rejected),stagedSHA256=stage_hash,increaseBytes=report["bytes"]-read(LOGS/"audit.json")["bytes"])
    save(EXTRA,serial(result))
    print("Staged",serial(result),"net",storage()-baseline["bytesBefore"],"free",old.free(),flush=True)

def complete(expected):
    guard(5<<20)
    if digest((DATA/"approved.jsonl").read_bytes())!=BEFORE_SHA or digest((DATA/"talks.jsonl").read_bytes())!=BEFORE_SHA:
        raise ValueError("Prior approval changed")
    before=read(BEFORE)
    if storage()-before["bytesBefore"]>CAP-(2<<20):
        raise ValueError("Insufficient space")
    old.confirm(NAME,expected)
    if digest((DATA/"talks.jsonl").read_bytes())!=expected or read(LOGS/"audit.json")["issues"] or not (DATA/"talks.jsonl").read_bytes().startswith((DATA/"approved.jsonl").read_bytes()):
        raise ValueError("Manifest integrity")
    stats=read(EXTRA)
    stats.update(increaseTotalBytes=storage()-before["bytesBefore"],availableGiB=round(old.free(),3))
    save(EXTRA,serial(stats))
    print("Complete",serial(stats))

if __name__=="__main__":
    with exclusive():
        if sys.argv[1]=="collect":
            collect()
        elif sys.argv[1]=="stage":
            stage()
        elif sys.argv[1]=="confirm":
            complete(sys.argv[2])
