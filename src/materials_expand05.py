import collections
import concurrent.futures
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from urllib.parse import urlparse

import pymupdf
from PIL import Image
from materials_index import CACHE, DATA, LOGS, MEDIA, ROOT, SOURCES, rows, save, serial, schedule
from materials_batch import exclusive, occupied
from materials_fetch import append, marker, local, interleave, ERR, EVENTS
from materials_render import notices
import materials_review
from materials_audit import audit
from materials_confirm import confirm

NAME = "expansion5"
BASE = DATA / (NAME+".jsonl")
OUT = ROOT / "review/materials/expand05"
materials_review.OUT = OUT
BASELINE = LOGS / "batch-expansion5.json"
JOURNAL = LOGS / "intake-expansion5.jsonl"
PLAN = LOGS / "plan-expansion5.jsonl"
REPORT = LOGS / "audit-expansion5.json"
STAGE = LOGS / "stage-expansion5.jsonl"
PROOF = LOGS / "review-expansion5.jsonl"
ALLOWED = set(SOURCES.values())
CAP = 106 << 20
MEDIA_CAP = 88 << 20
RESTRICTED = re.compile(r"\b(?:confidential\w*|proprietary|privileged|(?:internal|restricted|private) (?:circulation|only|use|draft|preview|distribution|release)|(?:do not|not (?:for|to be)|no) (?:copy|distribut\w*|circulat\w*|shar\w*|public\w*|redistribut\w*|release\w*|reproduc\w*|post\w*)|embargo\w*)\b|严禁|禁止外传|内部资料|禁止传播|不予公开|保密资料|机密", re.I)
LIMIT = {"poster":100,"slides":20}

def read(path):
    return json.loads(path.read_bytes())

def storage():
    return sum(x.stat().st_size for d in (CACHE, DATA, LOGS, MEDIA, OUT) for x in d.rglob("*") if x.is_file()) + Path(__file__).stat().st_size

def free():
    return shutil.disk_usage(ROOT).free/(1<<30)

def guard(buffer=0):
    if free() < 11.25 + buffer / 1024:
        raise SystemExit("Paused at %.4f GiB"%free())

def host(item):
    return urlparse(item["url"]).hostname

def accepted():
    return {e["id"]:e for e in rows(DATA/"approved.jsonl")}

def verified_route(job):
    h = host(job)
    return (job["venue"],h) in ALLOWED and urlparse(job["evidence"]).hostname == h and re.fullmatch(r"https://"+re.escape(h)+r"/media/(?:PosterPDFs/[\w%.-]+/[\w.-]+\.png|[\w-]+/Slides/[\w.-]+\.pdf)",job["url"]) and re.fullmatch(r"talk-L[0-9a-f]{10}-(?:poster|slides)",job["id"])

def initial():
    guard(15)
    if BASELINE.exists():
        return read(BASELINE)
    if not BASE.exists() or len(list(rows(BASE)))!=3347:
        raise ValueError("Unexpected snapshot")
    if (DATA/"talks.jsonl").read_bytes() != (DATA/"approved.jsonl").read_bytes():
        raise ValueError("A prior review is pending")
    if not OUT.exists():
        OUT.mkdir()
    base_size = storage() - BASE.stat().st_size - Path(__file__).stat().st_size
    previous = accepted()
    aliases = {i["pid"]:i["title"]for i in previous.values()}
    picks = {"L817183be08","L435cb19f58","L4c8509f324","L9208150acc"}
    papers = list(rows(BASE))
    jobs = schedule(rows(CACHE/"events.jsonl"), [dict(p,title=aliases[p["id"]]) if p["id"] in picks else p for p in papers])
    observed = {x["id"]:x for x in jobs}
    if any(key not in observed or any(observed[key][k]!=entry[k] for k in ("pid","venue","year","url","evidence","listing","matched")) for key,entry in previous.items()):
        raise ValueError("Previous entry mismatch")
    past = {entry["url"] for entry in rows(EVENTS)} | {j["url"]for j in previous.values()}
    forbidden = {host(e)for e in rows(ERR)if e.get("code") in (401,403,429)}
    seen = set()
    plan = []
    for job in jobs:
        if not verified_route(job) or job["id"] in previous or marker(job).is_file() or host(job) in forbidden:
            continue
        if job["url"] in past and not (job.get("verifiedHash") and local(job).is_file()):
            continue
        if job["url"] in seen:
            continue
        seen.add(job["url"])
        plan.append(job)
    ordered = []
    queues = {}
    for kind in ("poster","slides"):
        ready = [p for p in plan if p["kind"]==kind]
        priority = re.compile(r"(?:visual|multi[- ]?modal|planning|embodied|agent|video|tool|retrieval|reasoning|diagram|robot|world model|interpretability|skill|image|audio|explain|safety|diverse|graph|chain.of.thought)", re.I)
        ready.sort(key=lambda p:(not local(p).is_file(),not priority.search(p["title"]),p["id"]))
        queues[kind] = collections.deque(sorted(interleave(ready),key=lambda p:not local(p).is_file()))
    while any(queues.values()):
        for kind in ("poster","slides","poster","poster"):
            if queues[kind]:
                ordered.append(queues[kind].popleft())
    snapshot_hash = hashlib.sha256("\n".join(sorted(p["id"] for p in papers)).encode()).hexdigest()[:14]
    save(PLAN,"".join(serial(r)+"\n"for r in ordered))
    baseline = dict(snapshot=snapshot_hash,bytesBefore=base_size,approvalSha256=hashlib.sha256((DATA/"approved.jsonl").read_bytes()).hexdigest(),ids=sorted(previous),maxPosters=100,maxSlides=20,maxMiB=106,aliases=sorted(picks))
    save(BASELINE,serial(baseline))
    print("Plan", collections.Counter(e["kind"] for e in ordered),"free",free(),flush=True)
    return baseline

def receive(item):
    if not verified_route(item):
        raise ValueError("Route mismatch")
    if local(item).is_file() and item.get("verifiedHash"):
        return 0,local(item).read_bytes(),"cached"
    command = ["curl","-fsS","--globoff","--proto","=https","--max-filesize","42000000","--max-time","135","--connect-timeout","18","--speed-time","35","--speed-limit","4096","-A","LLMImage/1.0 (academic figure index)","-w","%{http_code}",item["url"]]
    r = subprocess.run(command,capture_output=True)
    raw = r.stdout[:-3]
    status = r.stdout[-3:]
    if r.returncode or status!=b"200":
        code = int(status) if status.isdigit() and status not in (b"000",b"200") else -max(1,r.returncode)
        return code,b"",r.stderr.decode("utf8","replace")[:140]
    return 0,raw,"fetched"

def check_source(data,item,paper_shas):
    digest = hashlib.sha256(data).hexdigest()
    if digest in paper_shas:
        raise ValueError("Paper PDF rather than material")
    if item.get("verifiedHash") and digest!=item["verifiedHash"]:
        raise ValueError("Source changed")
    isposter = item["kind"]=="poster"
    if item["url"].endswith(".png"):
        if not data.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff",b"RIFF")):
            raise ValueError("Not a PNG or JPEG")
    else:
        if b"%PDF-" not in data[:1024]:
            raise ValueError("Not a PDF")
        with pymupdf.open(stream=data,filetype="pdf") as doc:
            if doc.needs_pass or not(doc.permissions & pymupdf.PDF_PERM_COPY) or notices(doc):
                raise ValueError("Restrictions in PDF")
            lines = " ".join((" ".join(str(u) for u in (doc.metadata or {}).values())+" "+" ".join(p.get_text() for p in doc)).split())
            if RESTRICTED.search(lines):
                raise ValueError("Restriction marker")
            if not isposter and len(doc)==1:
                return "single"
            if not isposter and not 2<=len(doc)<=65:
                raise ValueError("Unusual deck length")
    return "ok"


def convert(raw, source, hashes, seenpages, known_posters, room, paper_shas):
    from materials_render import pdf_frames, title_evidence, page_asset, render_poster
    import io
    sha = hashlib.sha256(raw).hexdigest()
    if sha in hashes:
        raise ValueError("Duplicate source")
    job = dict(source)
    single = check_source(raw,job,paper_shas) == "single"
    if single:
        poster_id = "talk-"+job["pid"]+"-poster"
        if poster_id in known_posters or marker(dict(id=poster_id)).exists():
            raise ValueError("Single-page PDF with existing poster source")
        job.update(id=poster_id,originalId=job["id"],kind="poster",verifiedHash=sha)
    poster = job["kind"]=="poster"
    if not room[job["kind"]]:
        raise ValueError("Category full")
    if marker(job).exists():
        raise ValueError("Existing marker")
    title_state = "image"
    pending = {}
    size = 0
    pages = []
    scores = []
    if job["url"].endswith(".png"):
        stream = io.BytesIO(raw)
        stream.suffix = ".png"
        image = render_poster(stream)
        if max(image.size)<1200 or min(image.size)<650:
            raise ValueError("Insufficient poster resolution")
        page, size, score, ink = page_asset(image,True,pending)
        if not (.015 < ink < .9998):
            raise ValueError("Potentially empty poster")
        pages.append(page)
        scores.append(score)
    else:
        with pymupdf.open(stream=raw,filetype="pdf") as doc:
            if poster:
                if len(doc)!=1:
                    raise ValueError("Unexpected multi-page poster")
                az = 3024 / max(doc[0].rect.width,doc[0].rect.height)
                px = doc[0].get_pixmap(matrix=pymupdf.Matrix(az,az),colorspace=pymupdf.csRGB,alpha=False,annots=False)
                frames = [Image.frombytes("RGB",(px.width,px.height),px.samples)]
            else:
                if doc[0].rect.width<doc[0].rect.height:
                    raise ValueError("Portrait manuscript or handout")
                frames = pdf_frames(doc)
                title_state = title_evidence(doc,job["title"])
            for i,image in enumerate(frames):
                page, amount, score, ink = page_asset(image,poster,pending)
                if not (.006 < ink < .9998):
                    raise ValueError("Potentially empty frame")
                size += amount
                if size > room["bytes"]:
                    raise ValueError("Insufficient remaining batch bytes")
                pages.append(page)
                scores.append(score-.5*(i==0)-.3*(i==len(doc)-1))
    signature = tuple(p["src"]for p in pages)
    if signature in seenpages:
        raise ValueError("Duplicate rendered material")
    if size > room["bytes"]:
        raise ValueError("Insufficient remaining batch bytes")
    guard(5+size/(1<<20))
    cover = max(range(len(scores)),key=scores.__getitem__)+1
    created = dict(**job,sha256=sha,pages=pages,cover=cover,titleCheck=title_state,colorVersion=2)
    for path,data in pending.items():
        if not path.exists():
            with path.open("xb") as f:
                f.write(data)
    save(marker(job),serial(created))
    hashes.add(sha)
    seenpages.add(signature)
    return created,size

def collect(limit=120):
    baseline = initial()
    if baseline["approvalSha256"]!=hashlib.sha256((DATA/"approved.jsonl").read_bytes()).hexdigest():
        raise ValueError("Approved list changed")
    entries = list(rows(DATA/"available.jsonl"))
    originals = list(accepted().values())
    known_posters = {r["id"]for r in entries if r["kind"]=="poster"}
    paper_shas = {p.get("sha256")for p in rows(BASE)}
    history = list(rows(JOURNAL))
    seen = {r["url"]for r in history if r.get("code")!=-6}
    excluded = {r["id"]for r in rows(DATA/"manual.jsonl") if r.get("exclude")}
    done = [e for e in history if e.get("status")=="ready" and e["id"]not in excluded]
    previous = originals + [read(marker(e))for e in done]
    hashes = {x["sha256"]for x in previous}
    deferred = {r["url"]for r in rows(PLAN)if r.get("verifiedHash")}
    hashes.update(x["sha256"]for x in rows(EVENTS)if x.get("sha256") and x["url"] not in deferred)
    seenpages = {tuple(p["src"]for p in x["pages"])for x in previous}
    remaining = {k:LIMIT[k]-sum(r["kind"]==k for r in done)for k in LIMIT}
    remaining["bytes"] = MEDIA_CAP - sum(e.get("webBytes",0)for e in history)
    blocked = {host(e)for e in rows(ERR)if e.get("code")in (401,403,429)}
    waiting = [r for r in rows(PLAN)if r["url"]not in seen and r["id"]not in excluded and not marker(r).is_file()]
    waiting.sort(key=lambda x:0 if local(x).is_file() else 1)
    earliest = collections.defaultdict(float)
    ongoing = {}
    seen_errors = collections.Counter()
    called = 0
    print("Queue",remaining,"pending",len(waiting),"free",free(),flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=2)as pool:
        while waiting or ongoing:
            if free() < 11.25:
                print("Storage pause", free(),flush=True)
                break
            now=time.monotonic()
            if free() < 11.262 or remaining["bytes"]<75000 or called>=limit:
                waiting.clear()
            busy={host(j) for j in ongoing.values()} | occupied()
            for k in LIMIT:
                if remaining[k] <= 0:
                    waiting = [j for j in waiting if j["kind"]!=k]
            if len(ongoing)<2 and waiting:
                available = [j for j in waiting if host(j)not in blocked and host(j)not in busy and remaining[j["kind"]]>sum(x["kind"]==j["kind"] for x in ongoing.values())]
                job = next((j for j in available if earliest[host(j)]<=now),None)
                if job:
                    waiting.remove(job)
                    earliest[host(job)] = now+7.1
                    ongoing[pool.submit(receive,job)]=job
                    called += 1
                    continue
                if not ongoing:
                    if not available:
                        break
                    time.sleep(min(4,max(.1,min(earliest[host(j)]-now for j in available))))
                    continue
            if not ongoing:
                break
            completed = concurrent.futures.wait(ongoing,timeout=2,return_when=concurrent.futures.FIRST_COMPLETED).done
            for future in completed:
                x = ongoing.pop(future)
                guard()
                event = dict(time=int(time.time()),id=x["id"],pid=x["pid"],kind=x["kind"],url=x["url"],evidence=x["evidence"],code=0,status="failed")
                try:
                    code,raw,detail = future.result()
                    event.update(code=code,detail=detail)
                    if code:
                        seen_errors[host(x)] += 1
                        if code in (401,403,429) or seen_errors[host(x)]>=2:
                            blocked.add(host(x))
                        else:
                            earliest[host(x)] = time.monotonic()+30
                        raise ValueError("Transfer "+str(code)+" "+detail)
                    event.update(sourceBytes=len(raw),sha256=hashlib.sha256(raw).hexdigest())
                    created,size=convert(raw,x,hashes,seenpages,known_posters,remaining,paper_shas)
                    event.update(status="ready",pages=len(created["pages"]),id=created["id"],kind=created["kind"],webBytes=size,titleCheck=created["titleCheck"])
                    if "originalId" in created:
                        event.update(originalId=created["originalId"])
                    remaining[created["kind"]]-=1
                    remaining["bytes"]-=size
                except Exception as ex:
                    event.update(error=f"{type(ex).__name__} {ex}"[:180])
                    append(ERR,event)
                    print("Held",x["pid"],event["error"],flush=True)
                append(EVENTS,event)
                append(JOURNAL,event)
                history.append(event)
                if len(history)%8==0 or len(history)<=3:
                    print(len(history),remaining,round(free(),3),flush=True)
    print("Stopped",len(history),remaining,round(free(),3),flush=True)


def intake():
    return [read(marker(e))for e in rows(JOURNAL)if e.get("status")=="ready"]

def contact(stream,name,cols,lines,w,h):
    from PIL import ImageFont,ImageDraw
    try:font=ImageFont.truetype("arialbd.ttf",14)
    except OSError:font=ImageFont.load_default(size=14)
    for idx in range(0,len(stream),cols*lines):
        subset=stream[idx:idx+cols*lines]
        grid=Image.new("RGB",(w*cols,(h+25)*((len(subset)+cols-1)//cols)),"#eef3f9")
        label=ImageDraw.Draw(grid)
        for n,(thumb,key)in enumerate(subset):
            x,y=w*(n%cols),(h+25)*(n//cols)
            with Image.open(ROOT/thumb)as im:
                im.thumbnail((w-5,h-4),Image.Resampling.LANCZOS)
                grid.paste(im,(x+(w-im.width)//2,y+(h-im.height)//2))
            label.text((x+5,y+h),key,font=font,fill="#15213b")
        target = OUT/f"{name}-{idx//(cols*lines):02}.jpg"
        guard(3)
        grid.save(target,quality=85,optimize=True)
        print(target.name,subset[0][1],subset[-1][1],flush=True)

def check(start):
    guard(10)
    items=intake()
    art,slides,foot=[],[],[]
    index = []
    for n,r in enumerate(items,1):
        index.append(dict(n=n,id=r["id"],kind=r["kind"],pid=r["pid"],title=r["title"],meeting=f"{r['venue']}{r['year']%100}",pages=len(r["pages"]),titleCheck=r["titleCheck"],cover=r["cover"]))
        if n<start:
            continue
        k=f"{n:03} {r['pid']} {r['venue']}{str(r['year'])[2:]}"
        if r["kind"]=="poster":
            art.append((r["pages"][0]["thumb"],k))
        else:
            slides.extend((p["thumb"],k+f" p{i}")for i,p in enumerate(r["pages"],1))
    save(OUT/"index.json",serial(index))
    contact(art,f"p{start}",3,4,475,323)
    contact(slides,f"s{start}",5,6,293,170)
    print("Read",len(items),"added",len(art),len(slides),"bytes net",storage()-read(BASELINE)["bytesBefore"],"free",round(free(),3))

def refresh_audit(previous, before):
    records=list(rows(STAGE))
    if not before or before.get("issues")!=[] or before.get("manifestSHA256")!=hashlib.sha256(previous).hexdigest():
        audit(BASE,STAGE,REPORT)
        return
    index={r["id"]:r for r in map(json.loads,previous.splitlines())}
    if not all(index.get(r["id"])==r for r in records):
        audit(BASE,STAGE,REPORT)
        return
    files={}
    metrics=collections.defaultdict(collections.Counter)
    events=collections.defaultdict(collections.Counter)
    for item in records:
        k=item["kind"]
        metrics[k]["records"]+=1
        events[item["venue"]+" "+str(item["year"])][k]+=1
        for page in item["pages"]:
            metrics[k]["pages"]+=1
            blobs=[]
            for key in ("src","thumb"):
                path=page[key]
                data=(ROOT/path).read_bytes()
                blobs.append(data)
                if path not in files:
                    files[path]=len(data)
                    metrics[k][key+"Bytes"]+=len(data)
            key=hashlib.sha256(b"/".join(blobs)).hexdigest()[:20]
            if not page["src"].endswith("/"+key+".webp") or not page["thumb"].endswith("/"+key+"t.webp"):
                raise ValueError("Image changed after audit")
    report=dict(papers=len({item["pid"]for item in records}),files=len(files),bytes=sum(files.values()),metrics=metrics,events=events,issues=[],subsetOfAuditedSHA256=before["manifestSHA256"])
    save(REPORT,serial(report))

def finish():
    guard(8)
    choices=read(OUT/"choices.json")
    baseline=read(BASELINE)
    if hashlib.sha256((DATA/"approved.jsonl").read_bytes()).hexdigest()!=baseline["approvalSha256"]:
        raise ValueError("Approved list changed")
    items=intake()
    prior=accepted()
    seen = {r["sha256"]for r in prior.values()}
    signatures = {tuple(p["src"]for p in r["pages"])for r in prior.values()}
    notes = {r["id"]:r for r in rows(DATA/"manual.jsonl")}
    references = {r["id"]:r for r in rows(DATA/"available.jsonl")}
    if len(items)!=choices["count"]:
        raise ValueError("Review incomplete")
    staged,provenance=[],[]
    for n,r in enumerate(items,1):
        k=str(n)
        note=notes.setdefault(r["id"],dict(id=r["id"]))
        if k in choices["exclude"]:
            note.update(exclude=choices["exclude"][k],url=r["url"],sha256=r["sha256"])
            provenance.append(dict(id=r["id"],visible=False,reason=note["exclude"],sha256=r["sha256"],url=r["url"]))
            continue
        if k not in choices["verified"]:
            raise ValueError(("Manual review required",n))
        sig=tuple(p["src"] for p in r["pages"])
        if r["id"] in prior or r.get("notices") or r["sha256"] in seen or sig in signatures or note.get("exclude"):
            raise ValueError(("Check source or duplicate",n))
        seen.add(r["sha256"])
        signatures.add(sig)
        if r.get("originalId"):
            original = r["originalId"]
            if original in prior:
                raise ValueError(("Original linked to existing deck",n))
            notes[original]=dict(id=original,url=r["url"],sha256=r["sha256"],asPoster=True)
            references.pop(original,None)
            references[r["id"]]={f:r[f]for f in ("id","pid","venue","year","title","kind","url","evidence","listing","matched","originalId","verifiedHash")}
        if r["kind"]=="slides":
            c=choices["covers"][k]
            if not 1<=c<=len(r["pages"]):
                raise ValueError(("Invalid cover",n))
            note["cover"]=c
            r["cover"]=c
        if k in choices["rank"]:
            note["rank"]=choices["rank"][k]
        if r.get("titleCheck") in ("review","image") and r["kind"]=="slides":
            note.update(approved=True,url=r["url"],sha256=r["sha256"])
            r["titleCheck"]="manual"
        staged.append(r)
        provenance.append(dict(id=r["id"],number=n,visible=True,title=r["title"],sha256=r["sha256"],pages=len(r["pages"]),cover=r["cover"],coverReviewed=True,evidence=r["evidence"],url=r["url"],titleCheck=r["titleCheck"]))
    if storage()-baseline["bytesBefore"] > CAP-(3<<20):
        raise ValueError("Not enough room for staged manifest")
    approved=list(prior.values())+staged
    approved.sort(key=lambda r:notes.get(r["id"],{}).get("rank",999999))
    status = dict(available=collections.Counter(x["kind"]for x in references.values()),ready=collections.Counter(x["kind"]for x in approved),papers=len({x["pid"]for x in approved}),slide_pages=sum(len(r["pages"])for r in approved if r["kind"]=="slides"),duplicates=[],changed=[],review=[])
    tally=collections.Counter(x["kind"]for x in staged)
    if any(tally[k]>LIMIT[k] for k in LIMIT):
        raise ValueError("Batch count exceeded")
    save(DATA/"manual.jsonl","".join(serial(n)+"\n"for n in notes.values()if len(n)>1))
    save(DATA/"available.jsonl","".join(serial(n)+"\n"for n in references.values()))
    save(PROOF,"".join(serial(n)+"\n"for n in provenance))
    previous=STAGE.read_bytes()if STAGE.is_file()else None
    before=read(REPORT)if REPORT.is_file()else None
    save(STAGE,"".join(serial(r)+"\n"for r in approved))
    save(LOGS/"published-expansion5.json",serial(status))
    refresh_audit(previous,before)
    report=read(REPORT)
    digest=hashlib.sha256(STAGE.read_bytes()).hexdigest()
    report.update(snapshot=baseline["snapshot"],manifestSHA256=digest)
    save(REPORT,serial(report))
    summary = dict(snapshot=baseline["snapshot"],papers=3347,published=status,added=tally,addedSlidePages=sum(len(r["pages"])for r in staged if r["kind"]=="slides"),increaseBytes=sum(e.get("webBytes",0) for e in rows(JOURNAL)),priorRecords=len(prior),reviewed=len(items),attempts=len(list(rows(JOURNAL))),stagedSHA256=digest)
    save(LOGS/"result-expansion5.json",serial(summary))
    print("Review ready",serial(summary),"storage",storage()-baseline["bytesBefore"],"free",free())

def release(expected):
    guard(5)
    baseline=read(BASELINE)
    if storage()-baseline["bytesBefore"]>CAP-(1<<20):
        raise ValueError("No room")
    confirm(NAME,expected)
    stats=read(LOGS/"result-expansion5.json")
    final={r["id"]:r for r in rows(DATA/"talks.jsonl")}
    if any(final.get(k)!=r for k,r in accepted().items()):
        raise ValueError("Previous item changed")
    stats.update(increaseTotalBytes=storage()-baseline["bytesBefore"],availableGiB=round(free(),3))
    save(LOGS/"result-expansion5.json",serial(stats))
    print("Done",serial(stats))
    
if __name__=="__main__":
    import sys
    with exclusive():
        mode=sys.argv[1]
        if mode=="collect":
            collect(int(sys.argv[2])if len(sys.argv)>2 else 140)
        elif mode=="check":
            check(int(sys.argv[2])if len(sys.argv)>2 else 1)
        elif mode=="stage":
            finish()
        elif mode=="confirm":
            release(sys.argv[2])
