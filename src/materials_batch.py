import argparse
import collections
import contextlib
import hashlib
import json
import os
import re
import time
from urllib.parse import urlparse
import pymupdf
from materials_index import CACHE, DATA, LOGS, MEDIA, ROOT, ensure, normalized, rows, save, schedule, serial
from materials_audit import audit
from materials_decisions import arguments, decide, requested as review_requested
from materials_fetch import ERR, FILES, META, local, marker, queue, run, stress
from materials_render import publish
from materials_review import OUT, grid
from materials_usenix import lookup

LATEST = DATA / "latest.jsonl"

@contextlib.contextmanager
def exclusive():
    lock = CACHE / "batch.lock"
    with lock.open("a+b") as stream:
        if stream.tell() == 0:
            stream.write(b"\0")
            stream.flush()
        stream.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield

def snapshot():
    base = ROOT / "data"
    papers = {r["id"]:r for r in rows(base / "papers.jsonl")}
    skipped = []
    if not papers:
        raise ValueError("Empty paper snapshot")
    accepted = []
    known = {}
    for p in papers.values():
        fields = ["t:" + normalized(p["title"])]
        if p.get("doi"):
            fields.append("d:" + p["doi"].strip().lower())
        if p.get("sha256"):
            fields.append("h:" + p["sha256"])
        prior = next((known[f] for f in fields if f in known), None)
        if prior:
            skipped.append(dict(id=p["id"], sameAs=prior))
            continue
        for f in fields:
            known[f] = p["id"]
        accepted.append(p)
    save(LOGS / "duplicates.json", serial(skipped))
    save(LATEST, "".join(serial(p) + "\n" for p in accepted))
    return accepted

def complete(job):
    path = marker(job)
    if not path.is_file():
        return False
    record = json.loads(path.read_bytes())
    return record["url"] == job["url"] and all((ROOT / page[p]).is_file() for page in record["pages"] for p in ("src","thumb"))

def occupied():
    path = ROOT / "logs/bulk_status.json"
    control = ROOT / "data/bulk_control.json"
    if not path.is_file() or time.time() - path.stat().st_mtime > 210:
        return set()
    state = json.loads(path.read_bytes())
    if state.get("reason"):
        return set()
    avoid = json.loads(control.read_bytes()).get("avoid", []) if control.is_file() else []
    return set(state.get("queue", {})) - set(avoid)

def pending(entries, opts):
    now = time.time()
    errors = {r["url"]:r for r in rows(ERR)}
    output = []
    unavailable = []
    seen = set()
    busy = occupied()
    if not opts.usenix:
        busy.add("usenix.org")
    for job in entries:
        if not all(re.fullmatch(r"talk-[\w-]+-(poster|slides)", job.get(k, job["id"])) for k in ("id", "originalId")):
            raise ValueError("Unexpected file name")
        url = job["url"]
        if url in seen or complete(job):
            seen.add(url)
            continue
        seen.add(url)
        if marker(job).exists():
            unavailable.append([job["id"], "changed source or missing local image"])
            continue
        if opts.cached and not local(job).is_file():
            continue
        if urlparse(url).hostname.removeprefix("www.") in busy and not local(job).is_file():
            unavailable.append([job["id"], "host reserved for paper collection"])
            continue
        last = errors.get(url)
        if last and not opts.retry:
            wait = now - last["time"]
            code = last.get("code")
            if last["error"].startswith("OverflowError"):
                last = None
            elif local(job).is_file() and job["id"] != last["id"] and job.get("verifiedHash") == last.get("sha256"):
                last = None
            elif code in (401, 403, 404, 410) or code == 0 or (code == 429 and wait < 3600) or wait < 240:
                unavailable.append([job["id"], last["error"]])
                continue
        output.append(job)
    save(LOGS / "deferred.json", serial(unavailable))
    return output

def inspect(entries, initial, label, manifest=DATA / "talks.jsonl"):
    approved = {r["id"]: r for r in rows(manifest)}
    decisions = {r["id"]: r for r in rows(DATA / "manual.jsonl")}
    art = []
    cover = []
    pages = []
    notes = []
    rejected = []
    for job in entries:
        if job["id"] in initial:
            continue
        path = marker(job)
        if not path.is_file():
            source = local(job)
            if source.is_file() and source.suffix == ".pdf":
                try:
                    with pymupdf.open(source) as doc:
                        if len(doc) == 1:
                            OUT.mkdir(exist_ok=True, parents=True)
                            scale = 660 / max(doc[0].rect.width, doc[0].rect.height)
                            target = OUT / (job["id"] + ".png")
                            doc[0].get_pixmap(matrix=pymupdf.Matrix(scale,scale)).save(target)
                            rejected.append((target, job["pid"] + " PDF"))
                            poster = approved.get("talk-" + job["pid"] + "-poster")
                            if poster:
                                rejected.append((poster["pages"][0]["thumb"], job["pid"] + " PNG"))
                            choice = "--alternate" if poster else "--as-poster"
                            notes.append(dict(id=job["id"], pages=1, url=job["url"], evidence=job["evidence"], title=job["title"], sha256=hashlib.sha256(source.read_bytes()).hexdigest(), titleCheck="single-page", visible=False, possibleAction=choice+" "+job["pid"]))
                except (RuntimeError, ValueError, OSError) as error:
                    notes.append(dict(id=job["id"], source=job["url"], error=str(error)))
            continue
        data = approved.get(job["id"]) or json.loads(path.read_bytes())
        title = f"{data['pid']} {data['venue']}{str(data['year'])[2:]}"
        n = data["cover"]
        thumb = data["pages"][n - 1]["thumb"]
        if data["kind"] == "poster":
            art.append((thumb, title))
        else:
            cover.append((thumb, title + f" #{n}"))
            pages.extend((p["thumb"], title + f" #{k}") for k, p in enumerate(data["pages"], 1))
        notes.append(dict(id=job["id"], pages=len(data["pages"]), cover=n, coverReviewed=bool(decisions.get(job["id"],{}).get("cover")), url=data["url"], evidence=data["evidence"], alternate=data.get("alternate"), title=job["title"], sha256=data["sha256"], titleCheck=data["titleCheck"], notices=data.get("notices",{}), visible=job["id"] in approved))
    save(LOGS / f"review-{label}.jsonl", "".join(serial(n) + "\n" for n in notes))
    OUT.mkdir(exist_ok=True, parents=True)
    grid(art, label + "-posters", 3, 4, 480, 332)
    grid(cover, label + "-covers", 4, 5, 369, 220)
    grid(pages, label + "-pages", 5, 7, 265, 155)
    grid(rejected, label + "-single", 3, 4, 480, 332)

def inventory(entries):
    return {j["id"]:j["kind"] for j in entries if marker(j).is_file()}

def compact():
    sources = {record["id"]:record for record in rows(DATA / "talks.jsonl")}
    log = {(record.get("url"),record.get("sha256")) for record in rows(LOGS / "jobs.jsonl")}
    for note in rows(DATA / "manual.jsonl"):
        if not note.get("exclude") or not note.get("sha256") or not re.fullmatch(r"talk-[\w-]+-(poster|slides)", note["id"]):
            continue
        if note["id"] in sources or (note.get("url"),note.get("sha256")) not in log:
            continue
        if note.get("alternateFor"):
            original = sources.get(note["alternateFor"], {})
            if original.get("alternateSha256") != note["sha256"] or original.get("alternate") != note["url"]:
                continue
        cached = local(note)
        if cached.is_file() and cached.resolve().parent == FILES.resolve() and hashlib.sha256(cached.read_bytes()).hexdigest() == note["sha256"]:
            cached.unlink()

def execute(opts):
    ensure()
    FILES.mkdir(exist_ok=True)
    META.mkdir(exist_ok=True)
    if not (CACHE / "events.jsonl").is_file():
        raise FileNotFoundError("Run materials_index.py --indexes DIRECTORY to populate the official conference index")
    resume = opts.batch and (LOGS / f"batch-{opts.batch}.json").is_file()
    papers = list(rows(LATEST)) if opts.frozen or resume else snapshot()
    if not papers:
        raise ValueError("Empty paper index")
    snapshot_hash = hashlib.sha256("\n".join(sorted(p["id"] for p in papers)).encode()).hexdigest()[:14]
    name = opts.batch or snapshot_hash
    path = LOGS / f"batch-{name}.json"
    baseline = json.loads(path.read_bytes()) if path.is_file() else None
    if baseline and baseline["snapshot"] != snapshot_hash:
        raise ValueError("Batch name already belongs to a different snapshot")
    bounds = baseline or dict(maxPosters=80, maxSlides=25, maxMiB=120)
    if opts.posters is None:
        opts.posters = bounds["maxPosters"]
    if opts.slides is None:
        opts.slides = bounds["maxSlides"]
    if opts.mib is None:
        opts.mib = bounds["maxMiB"]
    if review_requested(opts):
        if not (baseline and opts.cached and opts.frozen):
            raise ValueError("Review a known batch with --batch NAME --frozen --cached")
        decide(opts)
    if opts.usenix and not opts.cached and "usenix.org" not in occupied():
        lookup(papers, opts.usenix, opts.gap)
    entries = schedule(rows(CACHE / "events.jsonl"), papers)
    current = inventory(entries)
    if not baseline:
        baseline = dict(snapshot=snapshot_hash, ids=sorted(current), mediaBytes=sum(f.stat().st_size for f in MEDIA.rglob("*.webp")), maxPosters=opts.posters, maxSlides=opts.slides, maxMiB=opts.mib)
        save(path, serial(baseline))
    initial = set(baseline["ids"])
    counts = collections.Counter(k for key, k in current.items() if key not in initial)
    opts.posters = max(0, min(opts.posters, baseline["maxPosters"]) - counts["poster"])
    opts.slides = max(0, min(opts.slides, baseline["maxSlides"]) - counts["slides"])
    opts.budget = min(1400, min(opts.mib, baseline["maxMiB"]) + baseline["mediaBytes"] / (1 << 20))
    opts.cache_only = False
    queueable = pending(entries, opts)
    tasks = queue(queueable, opts)
    print("Snapshot", name, len(papers), "papers", len(entries), "materials", len(tasks), "queued", flush=True)
    run(tasks, opts)
    manifest = LOGS / f"stage-{name}.jsonl" if opts.stage else DATA / "talks.jsonl"
    publication = LOGS / f"published-{name}.json" if opts.stage else LOGS / "published.json"
    report = LOGS / f"audit-{name}.json" if opts.stage else LOGS / "audit.json"
    status = publish(entries, manifest, publication)
    if stress(opts.reserve + 0.10):
        print("Review grids deferred for disk reserve. Resume with --frozen --cached after space is available.", flush=True)
    else:
        inspect(entries, initial, name, manifest)
    audit(LATEST, manifest, report)
    if opts.stage:
        result = json.loads(report.read_bytes())
        result["manifestSHA256"] = hashlib.sha256(manifest.read_bytes()).hexdigest()
        result["snapshot"] = snapshot_hash
        save(report, json.dumps(result, sort_keys=True, indent=2))
        print("Staged manifest", result["manifestSHA256"], flush=True)
    if not opts.stage:
        compact()
    current = inventory(entries)
    delta = collections.Counter(k for key, k in current.items() if key not in initial)
    total = sum(f.stat().st_size for f in MEDIA.rglob("*.webp"))
    requested = {j["id"] for j in entries}
    failed = {r["id"]:r for r in rows(ERR) if r["id"] in requested and r["id"] not in current}
    delivered = [i for i in rows(manifest) if i["id"] not in initial]
    summary = dict(snapshot=snapshot_hash, papers=len(papers), published=status, added=collections.Counter(i["kind"] for i in delivered), addedSlidePages=sum(len(i["pages"]) for i in delivered if i["kind"] == "slides"), prepared=delta, increaseBytes=total-baseline["mediaBytes"], mediaBytes=total, remaining=sorted(requested - set(current)), failures=list(failed.values()))
    save(LOGS / f"result-{name}.json", json.dumps(summary, ensure_ascii=False, indent=2))
    print("New media", delta, summary["increaseBytes"], "bytes", flush=True)

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--posters", type=int)
    parser.add_argument("--slides", type=int)
    parser.add_argument("--mib", type=float)
    parser.add_argument("--parallel", type=int, choices=[1,2], default=2)
    parser.add_argument("--gap", type=float, default=6)
    parser.add_argument("--reserve", type=float, default=12)
    parser.add_argument("--usenix", type=int, default=0)
    parser.add_argument("--frozen", action="store_true")
    parser.add_argument("--cached", action="store_true")
    parser.add_argument("--stage", action="store_true", help="Keep unreviewed candidates in a batch-specific log without updating talks.jsonl")
    parser.add_argument("--retry", action="store_true")
    parser.add_argument("--batch")
    arguments(parser)
    opts = parser.parse_args()
    if opts.gap < 5 or min(opts.mib or 0, opts.posters or 0, opts.slides or 0, opts.usenix) < 0 or (opts.batch and not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", opts.batch)):
        raise ValueError("Invalid media batch settings")
    ensure()
    with exclusive():
        execute(opts)

if __name__ == "__main__":
    main()

