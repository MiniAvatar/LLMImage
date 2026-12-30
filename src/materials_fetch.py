import argparse
import collections
import concurrent.futures
import hashlib
import itertools
import re
import shutil
import subprocess
import time
from urllib.parse import urlparse
from materials_index import CACHE, DATA, LOGS, MEDIA, ROOT, SOURCES, ensure, rows, save, serial
from materials_usenix import DECK, source_for

FILES = CACHE / "files"
META = CACHE / "state"
ERR = LOGS / "errors.jsonl"
EVENTS = LOGS / "jobs.jsonl"

def append(path, item):
    with path.open("a", encoding="utf8") as f:
        f.write(serial(item) + "\n")

def local(item):
    return FILES / (item.get("originalId", item["id"]) + (".png" if item["url"].endswith(".png") else ".pdf"))

def marker(item):
    return META / (item["id"] + ".json")

def fetch(item, cached=False):
    path = local(item)
    begin = time.monotonic()
    url = item["url"]
    host = urlparse(url).hostname
    usenix = DECK.fullmatch(url) and item["kind"] == "slides" and source_for(dict(item, source=item["evidence"]))
    ndss = item["venue"] == "NDSS" and item["kind"] == "slides" and re.fullmatch(r"https://www\.ndss-symposium\.org/wp-content/uploads/[\w.-]+\.pdf", url) and any(r["evidence"] == item["evidence"] and r["assets"].get("slides") == url for r in rows(DATA / "verified-links.jsonl"))
    if not usenix and not ndss and ((item["venue"], host) not in SOURCES.values() or not re.fullmatch(r"https://" + re.escape(host) + r"/media/(?:PosterPDFs/[\w%.-]+/[\w.-]+\.png|[\w-]+/Slides/[\w.-]+\.pdf)", url)):
        raise ValueError("Unsupported media link")
    if path.is_file():
        return 0, "cached", 0.0
    if cached:
        raise FileNotFoundError("Offline review requires a local source")
    key = hashlib.sha256(url.encode()).hexdigest()[:12]
    temp = path.with_suffix(f".{key}.part")
    if temp.is_file() and temp.stat().st_size >= 52000000:
        raise ValueError("Source exceeds size limit")
    cmd = ["curl", "-fsS", "--globoff", "--proto", "=https", "--max-filesize", "52000000", "--max-time", "345", "--connect-timeout", "18", "--speed-time", "35", "--speed-limit", "4096", "-C", "-", "-A", "LLMImage/1.0 (academic figure index)", "-w", "%{http_code}", "-o", str(temp), url]
    response = subprocess.run(cmd, capture_output=True)
    status = response.stdout.decode("ascii", "replace")[:3]
    elapsed = round(time.monotonic() - begin, 2)
    if response.returncode or status not in ("200", "206"):
        if response.returncode not in (6, 7, 18, 28, 35, 52, 55, 56):
            temp.unlink(missing_ok=True)
        code = int(status) if status.isdigit() and status not in ("000", "200", "206") else -max(1, response.returncode)
        return code, response.stderr.decode("utf8", "replace")[:180].strip() or f"HTTP {status}", elapsed
    with temp.open("rb") as f:
        header = f.read(1024)
    image = header.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")) or (header.startswith(b"RIFF") and header[8:12] == b"WEBP")
    if not (image if path.suffix == ".png" else b"%PDF-" in header):
        temp.unlink(missing_ok=True)
        return -1, "invalid signature " + header[:10].hex(), elapsed
    temp.replace(path)
    return 0, "fetched", elapsed

def interleave(jobs):
    by_venue = collections.defaultdict(lambda: collections.defaultdict(list))
    for job in jobs:
        by_venue[job["venue"]][job["year"]].append(job)
    def weave(groups):
        return [j for g in itertools.zip_longest(*groups) for j in g if j is not None]
    return weave(weave(v.values()) for v in by_venue.values())

def queue(jobs, options):
    groups = []
    for kind, count in [("poster", options.posters), ("slides", options.slides)]:
        ready = [p for p in jobs if p["kind"] == kind and not marker(p).is_file()]
        order = interleave(ready)
        if kind == "poster" and options.cached and getattr(options, "as_poster", None):
            priority = {pid:index for index,pid in enumerate(options.as_poster)}
            order.sort(key=lambda job: priority.get(job["pid"], -1))
        groups.append(order[:count])
    return [j for pair in itertools.zip_longest(*groups) for j in pair if j is not None]

def stress(limit):
    return shutil.disk_usage(ROOT).free < limit * (1 << 30)

def run(items, options):
    if not options.cache_only:
        from materials_render import process, publish
    entries = list(rows(DATA / "available.jsonl"))
    stats = collections.Counter()
    waiting = collections.deque(items)
    def endpoint(row):
        return urlparse(row["url"]).hostname
    busy = set()
    earliest = collections.defaultdict(float)
    interrupted = collections.Counter()
    starts = {}
    total = sum(file.stat().st_size for file in MEDIA.rglob("*.webp"))
    print("Material queue", len(items), "current MiB", round(total / (1 << 20), 1), flush=True)
    before = time.monotonic()
    last_sync = before
    sync = not options.cache_only and not getattr(options, "stage", False)
    if sync:
        publish(entries)
    with concurrent.futures.ThreadPoolExecutor(max_workers=options.parallel) as pool:
        while waiting or starts:
            now = time.monotonic()
            if waiting and (total >= options.budget * (1 << 20) or stress(options.reserve + .22)):
                print("Storage guard", total, shutil.disk_usage(ROOT).free, flush=True)
                waiting.clear()
            if len(starts) < options.parallel:
                selected = next((i for i in waiting if endpoint(i) not in busy and earliest[endpoint(i)] <= now), None)
                if selected:
                    waiting.remove(selected)
                    busy.add(endpoint(selected))
                    earliest[endpoint(selected)] = now + options.gap
                    starts[pool.submit(fetch, selected, options.cached)] = selected
                    continue
            if not starts:
                if waiting:
                    time.sleep(min(4, max(0.1, min(earliest[endpoint(i)] - now for i in waiting))))
                continue
            for done in concurrent.futures.wait(starts, timeout=1, return_when=concurrent.futures.FIRST_COMPLETED).done:
                item = starts.pop(done)
                name = item["id"]
                venue = endpoint(item)
                busy.remove(venue)
                event = {"time": int(time.time()), "id": name, "url": item["url"]}
                try:
                    code, note, elapsed = done.result()
                    event.update(code=code, detail=note, seconds=elapsed)
                    if code:
                        if code in (401, 403, 429):
                            waiting = collections.deque(x for x in waiting if endpoint(x) != venue)
                        if code in (502, 503, 504):
                            earliest[venue] = time.monotonic() + 60
                        if code in (-6, -7, -18, -28, -35, -52, -55, -56):
                            interrupted[venue] += 1
                            if interrupted[venue] >= 2:
                                earliest[venue] = time.monotonic() + min(120, 15 * interrupted[venue])
                        raise ValueError(f"Transfer {code} {note}")
                    interrupted[venue] = 0
                    path = local(item)
                    event.update(sourceBytes=path.stat().st_size, sha256=hashlib.sha256(path.read_bytes()).hexdigest())
                    if not options.cache_only:
                        created, size = process(path, item, event["sha256"], options.budget * (1 << 20) - total)
                        total += size
                        event.update(webBytes=size, pages=len(created["pages"]))
                        save(marker(item), serial(created))
                        path.unlink(missing_ok=True)
                    stats[item["kind"]] += 1
                    event.update(status="cached" if options.cache_only else "ready")
                except Exception as exc:
                    if isinstance(exc, OverflowError):
                        waiting.clear()
                    stats["failed"] += 1
                    event.update(status="failed", error=f"{type(exc).__name__} {exc}"[:250])
                    append(ERR, event)
                    print("Failed", name, event["error"], flush=True)
                append(EVENTS, event)
                if sum(stats.values()) % 10 == 0 or sum(stats.values()) <= 5:
                    print(name, stats, "MiB", round(total / (1 << 20), 1), "seconds", round(time.monotonic() - before), flush=True)
                if sync and time.monotonic() - last_sync > 120:
                    publish(entries)
                    last_sync = time.monotonic()
    if sync:
        publish(entries)
    print("Finished", dict(stats), "MiB", round(total / (1 << 20), 1), "elapsed", round(time.monotonic() - before), flush=True)

def main():
    ensure()
    FILES.mkdir(exist_ok=True)
    META.mkdir(exist_ok=True)
    ap = argparse.ArgumentParser()
    ap.add_argument("--posters", default=8, type=int)
    ap.add_argument("--slides", default=4, type=int)
    ap.add_argument("--gap", default=4, type=float)
    ap.add_argument("--parallel", default=2, type=int, choices=[1, 2, 3])
    ap.add_argument("--budget", default=1400, type=float)
    ap.add_argument("--reserve", default=12, type=float)
    ap.add_argument("--cache-only", action="store_true")
    ap.add_argument("--cached", action="store_true")
    ap.add_argument("--retry", action="store_true")
    opt = ap.parse_args()
    if opt.gap < 2 or opt.posters < 0 or opt.slides < 0:
        raise ValueError("Expected positive requests and gap >= 2 s")
    prior = set() if opt.retry else {r["id"] for r in rows(ERR)}
    prior.update(x["id"] for x in rows(DATA / "manual.jsonl") if x.get("exclude"))
    jobs = [j for j in rows(DATA / "available.jsonl") if j["id"] not in prior]
    if not all(re.fullmatch(r"talk-[\w-]+-(poster|slides)", j.get(k, j["id"])) for j in jobs for k in ("id", "originalId")):
        raise ValueError("Invalid material identifier")
    if opt.cached:
        jobs = [j for j in jobs if local(j).is_file()]
    run(queue(jobs, opt), opt)

if __name__ == "__main__":
    main()

