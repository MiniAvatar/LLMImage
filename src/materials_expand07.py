from pathlib import Path
from urllib.parse import urlparse
import collections
import csv
import re
import shutil
import sys
import time

import materials_expand06 as previous
from materials_expand06 import digest, dump, read, fetch, old, FLAGS
from materials_index import ROOT, CACHE, MEDIA, LOGS, DATA, normalized, rows, save, serial
from materials_fetch import marker, append, EVENTS, ERR, local
from materials_batch import exclusive, occupied
from materials_render import notices
import pymupdf

NAME = "expansion7"
OUT = ROOT / "review/materials/routes07"
TEMP = CACHE / NAME
BASE = DATA / (NAME+".jsonl")
JOURNAL = OUT / "intake.jsonl"
PLAN = OUT / "plan.jsonl"
BEFORE = LOGS / ("batch-"+NAME+".json")
PROOF = LOGS / ("review-"+NAME+".jsonl")
STAGE = LOGS / ("stage-"+NAME+".jsonl")
REPORT = LOGS / ("audit-"+NAME+".json")
EXTRA = LOGS / ("result-"+NAME+".json")
BEFORE_SHA = "7cc4a5b8bc1e92bb1dade11af73521dec7b9333f583a4f86a851ab209172b7d9"
SOURCES = {"candidates.jsonl":"9c47263bc8f30e0168495637a8d4a856c91cd7dad18f311cc736d484b8b1c7d6","deferred.jsonl":"ccba9ba233f9ad8900e115f3d1efdfaafe61dd23901a7f8ef87671e761bddc3b"}
HOSTS = {"dmlab.kaist.ac.kr","oaimli.github.io","sheilaschoepp.github.io","gengminghong.github.io","neurips.cc"}
CAP = 25 << 20

def guard(reserve=0):
    if shutil.disk_usage(ROOT).free < (8.6 * (1<<30)) + reserve + (4<<20):
        raise SystemExit("Storage pause")

def storage():
    return sum(p.stat().st_size for d in (DATA, LOGS, CACHE, MEDIA, OUT) for p in d.rglob("*") if p.is_file()) + Path(__file__).stat().st_size

def check_prior():
    for filename in ("approved.jsonl","talks.jsonl"):
        if digest((DATA/filename).read_bytes())!=BEFORE_SHA:
            raise ValueError("Earlier manifest changed")

def init():
    guard(5<<20)
    check_prior()
    for name,sha in SOURCES.items():
        if digest((OUT/name).read_bytes())!=sha:
            raise ValueError("Changed candidate source")
    plan=list(rows(OUT/"candidates.jsonl"))+[dict(r,pages=1) for r in rows(OUT/"deferred.jsonl") if r["pid"] in {"L600696ad1c","L97404b5457"}]
    if len(plan)!=10 or len({r["url"] for r in plan})!=10:
        raise ValueError("Unexpected source count")
    if not BEFORE.exists():
        baseline=storage()-Path(__file__).stat().st_size
        with (ROOT/"review/relevance12/frozen.csv").open(encoding="utf-8-sig",newline="") as stream:
            papers=[dict(id=p["id"],venue=p["venue"],year=int(p["year"]),title=p["title"],authors=p["authors"].split(" | "),sha256=p["sha256"]) for p in csv.DictReader(stream)]
        current={p["id"] for p in rows(ROOT/"data/papers.jsonl")}
        if any(r["pid"] not in current for r in [*plan,*rows(DATA/"approved.jsonl")]):
            raise ValueError("Material outside current paper scope")
        if len(papers)!=4212 or len(set(p["id"] for p in papers))!=4212:
            raise ValueError("Unexpected paper snapshot")
        snapshot=digest("\n".join(sorted(p["id"] for p in papers)).encode())[:14]
        dump(BASE,papers)
        dump(PLAN,plan)
        save(BEFORE,serial(dict(bytesBefore=baseline,snapshot=snapshot,papers=len(papers),approvalSha256=BEFORE_SHA,planSHA256=digest(PLAN.read_bytes()),maxMiB=25)))
    if list(rows(PLAN))!=plan or digest(PLAN.read_bytes())!=read(BEFORE)["planSHA256"]:
        raise ValueError("Plan changed")
    TEMP.mkdir(exist_ok=True)
    papers={p["id"]:p for p in rows(BASE)}
    jobs={}
    for n,row in enumerate(plan,1):
        p=papers[row["pid"]]
        if any(p[k]!=row[k] for k in ("title","authors","venue","year")) or row.get("publisher",p["authors"][0]) not in p["authors"]:
            raise ValueError("Source mismatch")
        u=urlparse(row["url"])
        if u.scheme!="https" or u.netloc not in HOSTS or not re.fullmatch(r"(?:[\w./~-]|%20)+\.pdf",u.path) or ".." in u.path or u.query or u.fragment:
            raise ValueError("Unapproved route")
        job={k:row[k]for k in ("pid","kind","title","year","venue","evidence","url")}
        job.update(id="talk-"+row["pid"]+"-"+row["kind"],listing=row.get("listing",row["evidence"]),matched="title+author")
        jobs[n]=(job,p,row["pages"])
    return jobs

def screen(doc,job,p,expected):
    if doc.needs_pass or doc.is_repaired or not doc.permissions & pymupdf.PDF_PERM_COPY:
        raise ValueError("Restricted document or damaged PDF")
    if len(doc)!=expected or doc.embfile_count() or notices(doc):
        raise ValueError("Page count, attachment or notice")
    metadata=" ".join(str(q) for q in (doc.metadata or {}).values())+" "+(doc.get_xml_metadata() or "")
    if FLAGS.search(metadata):
        raise ValueError("Restriction in metadata")
    for page in doc:
        if FLAGS.search(" ".join(page.get_text().split())):
            raise ValueError(f"Restriction on page {page.number+1}")
        for a in page.annots() or ():
            if FLAGS.search(str(a.info)) or a.type[1] in ("Redact","FileAttachment","Stamp"):
                raise ValueError(f"Review annotation on page {page.number+1}")
    first=normalized(doc[0].get_text())
    authorhits=sum(normalized(a) in first for a in p["authors"])
    if first and normalized(job["title"]) not in first:
        terms=set(re.findall(r"[a-z]{4,}",job["title"].lower()))
        if sum(t in first for t in terms)<len(terms)*.85:
            raise ValueError("Title mismatch")
    if authorhits!=len(p["authors"]) or normalized(job["title"]) not in first:
        print(job["pid"],"manual cover check required",authorhits,len(p["authors"]),flush=True)
    return authorhits

def configure():
    previous.CACHE6=TEMP
    previous.OUT=OUT
    previous.PLAN=PLAN
    previous.JOURNAL=JOURNAL
    previous.guard=guard
    previous.screen=screen
    previous.init=init

def collect():
    jobs=init()
    past=list(rows(EVENTS))
    history=list(rows(JOURNAL))
    prior={r["id"]for name in ("approved","manual","available") for r in rows(DATA/(name+".jsonl"))}
    seen={r.get("sha256")for r in [*past,*history,*rows(BASE)]}
    urls={r.get("url")for r in past}
    blocked={old.host(r)for r in [*rows(ERR),*history]if r.get("code")in (401,403,429,503)}
    done={r["number"]for r in history if r["code"] not in (-6,-7)}
    earliest=collections.defaultdict(float)
    for r in history:
        earliest[old.host(r)]=max(earliest[old.host(r)],r["time"]+8)
    for n in (1,3,7,6,9,2,4,8,10,5):
        if n in done:
            continue
        job,p,count=jobs[n]
        host=old.host(job)
        if host in blocked or host in occupied():
            print("Held host",n,host,flush=True)
            continue
        if job["id"] in prior or job["url"] in urls or marker(job).is_file():
            raise ValueError("Known material")
        budget=CAP-(4<<20)-(storage()-read(BEFORE)["bytesBefore"])
        if budget<1<<20:
            raise SystemExit("Storage pause")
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
            size,matched=previous.render(n,raw,job,p,count,budget)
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

def stage():
    guard(9<<20)
    baseline=read(BEFORE)
    prior,extra,index,manual,events,decisions,rejected=previous.collect_decisions()
    if not extra or len(prior)!=695 or storage()-baseline["bytesBefore"]>CAP-(4<<20):
        raise ValueError("Unexpected scope or insufficient budget")
    keep={Path(p[field]).name for r in extra for p in r["pages"] for field in ("src","thumb")}
    dump(OUT/"rejected.jsonl",rejected)
    for item in rejected:
        previous.retire(item["number"],keep)
    targets={}
    for r in extra:
        for page in r["pages"]:
            blobs=[]
            for k in ("src","thumb"):
                filename=page[k]
                if not re.fullmatch("media/talks/[a-f0-9]{2}/[a-f0-9]{20}t?\\.webp",filename):
                    raise ValueError("Unexpected media path")
                out=ROOT/filename
                src=TEMP/out.name
                if src.resolve().parent!=TEMP.resolve() or out.resolve().parent.parent!=MEDIA.resolve():
                    raise ValueError("Unsafe media destination")
                if not out.exists():
                    targets[src]=out
                blobs.append((out if out.exists() else src).read_bytes())
            if not page["src"].endswith("/"+digest(b"/".join(blobs))[:20]+".webp"):
                raise ValueError("Asset changed")
        if marker(r).exists() and read(marker(r))!=r:
            raise ValueError("Material marker changed")
    guard(8<<20)
    for src,out in targets.items():
        if out.exists():
            raise ValueError("Concurrent move")
        src.rename(out)
    for r in extra:
        save(marker(r),serial(r))
    approved=list(prior.values())+extra
    dump(STAGE,approved)
    if not STAGE.read_bytes().startswith((DATA/"approved.jsonl").read_bytes()):
        raise ValueError("Previous records changed")
    dump(DATA/"manual.jsonl",manual.values())
    dump(DATA/"available.jsonl",index.values())
    dump(EVENTS,events)
    dump(PROOF,decisions)
    preview=read(OUT/"choices.json")["shortlist"]
    bynum={r["number"]:r for r in decisions}
    if len(preview)>4 or len(set(preview))!=len(preview):
        raise ValueError("Shortlist limit")
    save(OUT/"shortlist.json",serial([{k:bynum[n][k] for k in ("id","cover","preferred","note")}for n in preview]))
    tally=dict(available=collections.Counter(r["kind"]for r in index.values()),ready=collections.Counter(r["kind"]for r in approved),papers=len({r["pid"]for r in approved}),slide_pages=sum(len(r["pages"])for r in approved if r["kind"]=="slides"),duplicates=[],changed=[],review=[])
    save(LOGS/("published-"+NAME+".json"),serial(tally))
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
    check_prior()
    before=read(BEFORE)
    if storage()-before["bytesBefore"]>CAP-(2<<20):
        raise ValueError("Insufficient space")
    if any(r.get("exclude") and local(r).exists() for r in rows(DATA/"manual.jsonl")):
        raise ValueError("Unrelated caches present")
    old.confirm(NAME,expected)
    if digest((DATA/"talks.jsonl").read_bytes())!=expected or read(LOGS/"audit.json")["issues"] or not (DATA/"talks.jsonl").read_bytes().startswith((DATA/"approved.jsonl").read_bytes()):
        raise ValueError("Manifest integrity")
    stats=read(EXTRA)
    stats.update(increaseTotalBytes=storage()-before["bytesBefore"],availableGiB=round(old.free(),3))
    save(EXTRA,serial(stats))
    print("Complete",serial(stats))

if __name__=="__main__":
    configure()
    with exclusive():
        if sys.argv[1]=="collect":
            collect()
        elif sys.argv[1]=="stage":
            stage()
        elif sys.argv[1]=="confirm":
            complete(sys.argv[2])
