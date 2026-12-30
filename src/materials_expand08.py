from pathlib import Path
from urllib.parse import urlparse
import collections
import csv
import itertools
import os
import re
import shutil
import sys
import time

import materials_expand06 as inherited
from materials_expand06 import read, digest, dump, fetch
import materials_expand07 as last
import materials_audit
from materials_index import ROOT, MEDIA, CACHE, LOGS, DATA, normalized, rows, serial, save
from materials_fetch import marker, append, ERR, EVENTS
import materials_batch

NAME="expansion8"
OUT=ROOT/"review/materials15"
TEMP=CACHE/NAME
BASE=DATA/(NAME+".jsonl")
FROZEN=ROOT/"review/snapshot15/papers.csv"
PLAN=OUT/"plan.jsonl"
JOURNAL=OUT/"intake.jsonl"
BEFORE=LOGS/("batch-"+NAME+".json")
PROOF=LOGS/("review-"+NAME+".jsonl")
STAGE=LOGS/("stage-"+NAME+".jsonl")
REPORT=LOGS/("audit-"+NAME+".json")
EXTRA=LOGS/("result-"+NAME+".json")
TALLY=LOGS/("published-"+NAME+".json")
DIFF=LOGS/("updates-"+NAME+".json")
MANIFEST="13ee87352e877a7de940e1805dfacfeb3a5f77225a060f8cc53f7621ca8b0f08"
PIN={FROZEN:"6193f4cbff7c60566df29a5b9f1d688145b28db7df59d2c66289e37e3af6360b",OUT/"candidates.jsonl":"8663623caef851d1fff628c1a4eaf1fcc9b083d20685f08c51a821ff5eca9f08",OUT/"deferred.jsonl":"72d8aea90930af0bd5362fcda07593d1d662b729fd13c7bdeebe839db1bcd976"}
EXCLUDE={"Lc439938d4c","Lbf1eca3ee3"}
ROUTES=[
    "https://stevetantan.github.io/assets/files/WWW_PoG_poster.pdf",
    "https://dsail.kaist.ac.kr/files/KDD24_ALLMRec_slide.pdf",
    "https://zouyingcao.github.io/_pages/files/SCANS-poster.pdf",
    "https://xingchengxu.github.io/Slides/LLMs_Generalization_Poster_IJCAI24.pdf",
    "https://xingchengxu.github.io/Slides/LLMs_Generalization_PPT_IJCAI24.pdf",
    "https://sigir2025.dei.unipd.it/detailed-program/loadslides?paper=a223c6b3710f85df22e9377d6c4f7553"
]
LIMIT=38<<20
MIN_FREE=int(7.9*(1<<30))
EXTRA_FLAGS=re.compile(r"prohibited|non[ -]?commercial|without (?:the |prior )?(?:permission|consent)|no reprints|not to be published|for personal use|not intended for publication|no derivatives|CC\s*BY[\s-]*(?:NC|ND)|no reproduction|仅供|未公开|禁止转载|未经许可|不得复制|不得转发|保密",re.I)

def guard(reserve=0):
    if shutil.disk_usage(ROOT).free<MIN_FREE+reserve+(4<<20):
        raise SystemExit("Low free space")

def used():
    files=[BASE,Path(__file__),*TEMP.rglob("*"),*OUT.glob("*"),*LOGS.glob("*-"+NAME+".*")]
    if (OUT/"media.json").is_file():
        files.extend(ROOT/name for name in read(OUT/"media.json"))
    return sum(p.stat().st_size for p in files if p.is_file() and p not in PIN and p.name not in ("links.jsonl","evidence.json"))

def core():
    for f in ("approved.jsonl","talks.jsonl"):
        if digest((DATA/f).read_bytes())!=MANIFEST:
            raise ValueError("Before manifest has changed")
    existing=list(rows(DATA/"approved.jsonl"))
    if len(existing)!=703 or len({r["id"]for r in existing})!=703:
        raise ValueError("Before manifest incomplete")
    return existing

def init():
    guard(6<<20)
    prior=core()
    for f,sha in PIN.items():
        if digest(f.read_bytes())!=sha:
            raise ValueError(str(f))
    with FROZEN.open(encoding="utf-8-sig",newline="") as stream:
        papers=[dict(id=p["id"],title=p["title"],venue=p["venue"],year=int(p["year"]),authors=p["authors"].split(" | "),sha256=p["sha256"]) for p in csv.DictReader(stream) if p["id"] not in EXCLUDE]
    index={p["id"]:p for p in papers}
    if len(index)!=4579 or len(papers)!=4579 or any(r["pid"]not in index for r in prior):
        raise ValueError("Unexpected scope")
    plan=[*rows(OUT/"candidates.jsonl"),*(r for r in rows(OUT/"deferred.jsonl") if r["pid"]=="L2c34794a63")]
    if [r["url"]for r in plan]!=ROUTES:
        raise ValueError("Unapproved route")
    if not BEFORE.is_file():
        dump(BASE,papers)
        dump(PLAN,plan)
        snap=digest("\n".join(sorted(index)).encode())[:14]
        save(BEFORE,serial(dict(snapshot=snap,papers=len(index),frozenPapers=4581,papersSha256=PIN[FROZEN],excluded=sorted(EXCLUDE),approvalSha256=MANIFEST,planSHA256=digest(PLAN.read_bytes()),maxMiB=38)))
    if list(rows(BASE))!=papers or list(rows(PLAN))!=plan or read(BEFORE)["planSHA256"]!=digest(PLAN.read_bytes()):
        raise ValueError("Frozen inputs changed")
    jobs={}
    for n,r in enumerate(plan,1):
        p=index[r["pid"]]
        if any(r[field]!=p[field]for field in ("title","venue","authors","year")) or r["pid"] in EXCLUDE:
            raise ValueError("Mismatched metadata")
        if urlparse(r["url"]).hostname!=urlparse(r["evidence"]).hostname:
            raise ValueError("Cross-domain origin")
        job={k:r[k]for k in ("pid","title","venue","year","kind","url","evidence")}
        job.update(id="talk-"+r["pid"]+"-"+r["kind"],listing=r["evidence"],matched="title+author")
        jobs[n]=(job,p,r["pages"])
    return jobs

def screen(doc,job,p,count):
    hits=last.screen(doc,job,p,count)
    for txt in (str(doc.metadata),doc.get_xml_metadata()or"",*(page.get_text() for page in doc)):
        if EXTRA_FLAGS.search(" ".join(txt.split())):
            raise ValueError("Rights notice requiring review")
    return hits

def collect():
    jobs=init()
    existing=list(rows(EVENTS))
    journal=list(rows(JOURNAL))
    history={r["number"]:r for r in journal}
    seen={r.get("sha256")for r in [*rows(BASE),*existing,*journal,*core()]}
    prior={r["id"]for f in ("manual","approved","available") for r in rows(DATA/(f+".jsonl"))}
    urls={r.get("url")for r in existing}
    held={urlparse(r["url"]).hostname for r in [*rows(ERR),*journal] if r.get("code")in (401,403,429,503)}
    available=collections.defaultdict(float)
    for r in journal:
        available[urlparse(r["url"]).hostname]=max(available[urlparse(r["url"]).hostname],r["time"]+9)
    for n in (1,4,2,3,6,5):
        if n in history and history[n]["code"] not in (-6,-7):
            continue
        job,p,count=jobs[n]
        host=urlparse(job["url"]).hostname
        if host in held or host in materials_batch.occupied():
            print("Host busy",n,host,flush=True)
            continue
        if job["id"] in prior or marker(job).is_file() or job["url"] in urls:
            raise ValueError("Already collected")
        budget=LIMIT-used()-(6<<20)
        if budget<1<<20:
            raise SystemExit("Storage cap")
        time.sleep(max(0.,available[host]-time.time()))
        guard(budget)
        start=time.time()
        code,raw=fetch(job)
        available[host]=time.time()+8
        rec=dict(id=job["id"],number=n,pid=job["pid"],url=job["url"],code=code,status="held",time=int(time.time()),seconds=round(time.time()-start,2))
        try:
            if code:
                if code in (401,403,429,503):
                    held.add(host)
                raise ValueError("HTTP or transport error "+str(code))
            sha=digest(raw)
            if sha in seen:
                raise ValueError("Duplicate")
            amount,hits=inherited.render(n,raw,job,p,count,budget)
            rec.update(status="pending_visual",sha256=sha,sourceBytes=len(raw),webBytes=amount,pages=count,matchedAuthors=hits)
            seen.add(sha)
        except Exception as ex:
            rec["reason"]=str(ex)[:130]
        finally:
            del raw
        append(JOURNAL,rec)
        print(n,job["pid"],rec.get("reason",rec["status"]),rec.get("matchedAuthors"),used(),flush=True)
        if code in (-6,-7):
            raise SystemExit(6)
    print("Net",used(),"free",shutil.disk_usage(ROOT).free,flush=True)

SUPPORT={"manual":DATA/"manual.jsonl","available":DATA/"available.jsonl","jobs":EVENTS}

def reviewed():
    jobs=init()
    opts=read(OUT/"choices.json")
    history={r["number"]:r for r in rows(JOURNAL)}
    screened=[]
    for n,(job,p,count) in jobs.items():
        r=history[n]
        v=opts["votes"][str(n)]
        if r["status"]!="pending_visual" or r["code"] or v["sha256"]!=r["sha256"] or v["checkedPages"]!=count:
            raise ValueError(("Stale review",n))
        if not all(v.get(k) is True for k in ("visualTitle","visualAuthors","visualNoRestriction")):
            raise ValueError(("Needs review",n))
        if n==1 and normalized(v["visualTitleText"].replace("(PoG)",""))!=normalized(job["title"]):
            raise ValueError("WWW title")
        if n==6:
            if v["visualByline"]!=p["authors"] or v["visualTitleText"]!=job["title"]:
                raise ValueError("SIGIR byline")
        elif r["matchedAuthors"]!=len(p["authors"]):
            raise ValueError(("Author mismatch",n))
        screened.append(dict(r,authorTextMatches=r["matchedAuthors"],matchedAuthors=len(p["authors"]),visualBylineVerified=True,status="ready"))
    inherited.JOURNAL=OUT/"screened.jsonl"
    inherited.init=init
    dump(inherited.JOURNAL,screened)
    prior,extra,index,manual,events,decisions,rejected=inherited.collect_decisions()
    if rejected or len(prior)!=703 or len(extra)!=6 or len(decisions)!=6:
        raise ValueError("Unexpected scope")
    for proof in decisions:
        v=opts["votes"][str(proof["number"])]
        proof.update({k:t for k,t in v.items() if k.startswith("visual")})
        proof.update(republicationAuthorized=None,authorTextMatches=history[proof["number"]]["matchedAuthors"])
    dump(PROOF,decisions)
    short=opts["shortlist"]
    if len(short)>4 or len(set(short))!=len(short):
        raise ValueError("Too many selections")
    by_number={r["number"]:r for r in decisions}
    save(OUT/"shortlist.json",serial([{k:by_number[n][k] for k in ("id","cover","preferred","note")} for n in short]))
    return prior,extra,index,manual,events

def place(prior,extra,verify=False):
    footprint=OUT/"media.json"
    owned=set(read(footprint)) if footprint.is_file() else set()
    old={p[k] for r in prior for p in r["pages"] for k in ("src","thumb")}
    names=set()
    transfers={}
    for r in extra:
        for page in r["pages"]:
            parts=[]
            for k in ("src","thumb"):
                name=page[k]
                if name in old or name in names or not re.fullmatch(r"media/talks/[0-9a-f]{2}/[0-9a-f]{20}t?\.webp",name):
                    raise ValueError("Non-unique or unexpected media path")
                names.add(name)
                out=ROOT/name
                src=TEMP/out.name
                if src.resolve().parent!=TEMP.resolve() or out.resolve().parent.parent!=MEDIA.resolve():
                    raise ValueError("Invalid destination")
                if out.exists():
                    if name not in owned or src.exists():
                        raise ValueError("Unexpected existing image")
                    parts.append(out.read_bytes())
                else:
                    if verify:
                        raise ValueError("Missing staged image")
                    parts.append(src.read_bytes())
                    transfers[src]=out
            key=digest(b"/".join(parts))[:20]
            path=f"media/talks/{key[:2]}/{key}"
            if page["src"]!=path+".webp" or page["thumb"]!=path+"t.webp":
                raise ValueError("Media checksum")
    if owned and owned!=names:
        raise ValueError("Batch media changed")
    if verify:
        return
    if not owned:
        save(footprint,serial(sorted(names)))
    guard(6<<20)
    for src,out in transfers.items():
        if out.exists():
            raise ValueError("Concurrent image write")
        src.rename(out)

def stage():
    guard(8<<20)
    prior,extra,index,manual,events=reviewed()
    if used()>LIMIT-(5<<20):
        raise ValueError("Space budget")
    keys={r["id"]for r in extra}
    base=read(BEFORE)
    diff={name:[r for r in entries if r.get("id") in keys] for name,entries in (("available",index.values()),("manual",manual.values()),("jobs",events))}
    if any(r.get("id") in keys for path in SUPPORT.values() for r in rows(path)) or [len(diff[k]) for k in SUPPORT]!=[3,6,6]:
        raise ValueError("Shared records changed")
    diff["before"]={k:digest(path.read_bytes()) for k,path in SUPPORT.items()}
    save(DIFF,serial(diff))
    approved=[*prior.values(),*extra]
    dump(STAGE,approved)
    if not STAGE.read_bytes().startswith((DATA/"approved.jsonl").read_bytes()):
        raise ValueError("Prior records changed")
    place(prior.values(),extra)
    tally=dict(available=collections.Counter(r["kind"]for r in index.values()),ready=collections.Counter(r["kind"]for r in approved),papers=len({r["pid"]for r in approved}),slide_pages=sum(len(r["pages"])for r in approved if r["kind"]=="slides"),duplicates=[],changed=[],review=[])
    save(TALLY,serial(tally))
    side={path:diff[k]for k,path in SUPPORT.items()}
    materials_audit.rows=lambda p:itertools.chain(rows(p),side.get(p,()))
    try:
        materials_audit.audit(BASE,STAGE,REPORT)
    finally:
        materials_audit.rows=rows
    report=read(REPORT)
    staged=digest(STAGE.read_bytes())
    if report["issues"] or report["manifestSHA256"]!=staged or any(digest(path.read_bytes())!=diff["before"][k] for k,path in SUPPORT.items()):
        raise ValueError("Staged audit failed")
    core()
    report.update(snapshot=base["snapshot"],updatesSHA256=digest(DIFF.read_bytes()),reviewSHA256=digest(PROOF.read_bytes()),tallySHA256=digest(TALLY.read_bytes()))
    save(REPORT,serial(report))
    result=dict(snapshot=base["snapshot"],papers=base["papers"],published=tally,added=collections.Counter(r["kind"]for r in extra),addedSlidePages=sum(len(r["pages"])for r in extra if r["kind"]=="slides"),priorRecords=len(prior),reviewed=len(extra),omitted=0,stagedSHA256=staged,increaseBytes=report["bytes"]-read(LOGS/"audit.json")["bytes"])
    save(EXTRA,serial(result))
    print("Staged",serial(result),"net",used(),"free",shutil.disk_usage(ROOT).free,flush=True)

def complete(expected):
    from materials_confirm import confirm
    guard(9<<20)
    prior=core()
    jobs=init()
    report=read(REPORT)
    if expected!=digest(STAGE.read_bytes()) or expected!=report["manifestSHA256"] or report["issues"] or read(BEFORE)["snapshot"]!=report["snapshot"]:
        raise ValueError("Review hash or snapshot changed")
    if any(digest(path.read_bytes())!=report[k] for path,k in ((DIFF,"updatesSHA256"),(PROOF,"reviewSHA256"),(TALLY,"tallySHA256"))):
        raise ValueError("Companion records changed")
    staged=list(rows(STAGE))
    extra=staged[len(prior):]
    if staged[:len(prior)]!=prior or len(extra)!=len(jobs) or used()>LIMIT-(2<<20):
        raise ValueError("Review scope or storage")
    if any(r.get("exclude") and last.local(r).exists() for r in rows(DATA/"manual.jsonl")):
        raise ValueError("Unrelated caches present")
    current={r["id"]for r in rows(ROOT/"data/papers.jsonl")}
    proof={r["id"]:r for r in rows(PROOF)}
    for n,r in enumerate(extra,1):
        check=proof[r["id"]]
        if any(r[k]!=v for k,v in jobs[n][0].items()) or r["pid"] not in current or r.get("notices"):
            raise ValueError("Paper or permission status")
        if not check["visible"] or not check["visualNoRestriction"] or not check["coverReviewed"] or check["cover"]!=r["cover"] or check["sha256"]!=r["sha256"]:
            raise ValueError("Review changed")
        if marker(r).exists() and read(marker(r))!=r:
            raise ValueError("Marker conflict")
    place(prior,extra,True)
    active={p[k]for r in staged for p in r["pages"]for k in ("src","thumb")}
    if len(active)!=report["files"] or sum((ROOT/f).stat().st_size for f in active)!=report["bytes"]:
        raise ValueError("Media changed")
    updates=read(DIFF)
    pending={}
    for k,path in SUPPORT.items():
        body=path.read_bytes()
        suffix="".join(serial(r)+"\n" for r in updates[k])
        expected_before=updates["before"][k]
        if digest(body)==expected_before:
            if not body.endswith(b"\n"):
                raise ValueError("Invalid JSONL ending")
            pending[path]=body.decode("utf8").replace("\r\n","\n")+suffix
        else:
            tail=suffix.replace("\n",os.linesep).encode("utf8")
            if not body.endswith(tail) or digest(body[:-len(tail)])!=expected_before:
                raise ValueError("Prior metadata changed")
    for path,text in pending.items():
        save(path,text)
    for r in extra:
        if not marker(r).exists():
            save(marker(r),serial(r))
    confirm(NAME,expected)
    if digest((DATA/"talks.jsonl").read_bytes())!=expected or digest((DATA/"approved.jsonl").read_bytes())!=MANIFEST or read(LOGS/"audit.json")["issues"]:
        raise ValueError("Manifest integrity")

if __name__=="__main__":
    guard()
    TEMP.mkdir(exist_ok=True)
    inherited.CACHE6=TEMP
    inherited.OUT=OUT
    inherited.PLAN=PLAN
    inherited.guard=guard
    inherited.screen=screen
    if sys.argv[1:2]!=["confirm"]:
        materials_batch.CACHE=TEMP
    with materials_batch.exclusive():
        if sys.argv[1:]==["collect"]:
            collect()
        elif sys.argv[1:]==["stage"]:
            stage()
        elif len(sys.argv)==3 and sys.argv[1]=="confirm":
            complete(sys.argv[2])
        else:
            raise SystemExit("Expected collect, stage or confirm SHA256")
