import argparse
import collections
import html
import itertools
import json
import os
import re
import subprocess
import time
import unicodedata
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "cache/materials"
DATA = ROOT / "data/materials"
LOGS = ROOT / "logs/materials"
MEDIA = ROOT / "media/talks"
SOURCES = {
    "IL": ("ICLR", "iclr.cc"),
    "MC": ("ICML", "icml.cc"),
    "NP": ("NeurIPS", "neurips.cc"),
    "CV": ("CVPR", "cvpr.thecvf.com"),
    "IV": ("ICCV", "iccv.thecvf.com"),
}

def ensure():
    for directory in (CACHE, DATA, LOGS, MEDIA):
        directory.mkdir(parents=True, exist_ok=True)

def serial(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))

def save(path, text):
    temp = path.with_name(path.name + f".{os.getpid()}.part")
    temp.write_text(text, encoding="utf-8")
    for i in range(6):
        try:
            temp.replace(path)
            return
        except PermissionError:
            if i == 5:
                raise
            time.sleep(.2 * (1 + i))

def rows(path):
    if path.is_file():
        with path.open(encoding="utf-8-sig") as reader:
            for line in reader:
                if line.strip():
                    yield json.loads(line)

def normalized(text):
    return "".join(c for c in unicodedata.normalize("NFKD", html.unescape(str(text))).casefold() if c.isalnum())

def address(code, year):
    venue, host = SOURCES[code]
    return f"https://{host}/static/virtual/data/{venue.lower()}-{year}-orals-posters.json"

def fetch_index(code, year):
    name = f"{code}{year}"
    venue, host = SOURCES[code]
    url = address(code, year)
    for offset in range(60):
        path = CACHE / (name + (f"-{offset}" if offset else "") + ".json")
        if not path.is_file():
            print(venue, year, url, flush=True)
            target = path.with_suffix(".part")
            subprocess.run(["curl", "-fsS", "--compressed", "--max-filesize", "64000000", "--max-time", "100", "--connect-timeout", "15", "-A", "LLMImage/1.0 (academic figure index)", "-o", str(target), url], check=True)
            json.loads(target.read_bytes())
            target.replace(path)
            time.sleep(4)
        batch = json.loads(path.read_bytes())
        if not batch.get("next"):
            break
        next_page = urlparse(batch["next"])
        if next_page.hostname != host or next_page.path != "/api/miniconf/events" or "visible=true" not in next_page.query or "offset=" not in next_page.query:
            raise ValueError("Unexpected conference index link")
        url = "https://" + host + next_page.path + "?" + next_page.query

def conference_index(directory):
    for code in SOURCES:
        for year in (2024, 2025, 2026):
            name = f"{code}{year}"
            found = next((root / (name + ".json") for root in [CACHE, *directory] if (root / (name + ".json")).is_file()), None)
            if found:
                yield code, year, found

def assets(event, host):
    found = {}
    for item in sorted(event.get("eventmedia") or [], key=lambda e: e.get("modified") or ""):
        if not item.get("visible") or item.get("detailed_kind") == "thumb":
            continue
        kind = str(item.get("name", "")).lower()
        path = item.get("file") or item.get("uri") or ""
        if kind == "poster" and re.fullmatch(r"/media/PosterPDFs/[\w%.-]+/[\w.-]+\.png", path):
            found["poster"] = "https://" + host + path
        if kind == "slides" and re.fullmatch(r"/media/[\w-]+/Slides/[\w.-]+\.pdf", path):
            found["slides"] = "https://" + host + path
    return found

def metadata(directory):
    counts = []
    records = []
    for code, year, path in conference_index(directory):
        venue, host = SOURCES[code]
        initial = json.loads(path.read_bytes())
        total = initial.get("count")
        batch = initial["results"]
        for n in range(1, 60):
            continuation = path.with_name(path.stem + f"-{n}.json")
            if not continuation.is_file():
                break
            batch.extend(json.loads(continuation.read_bytes())["results"])
        keys = set()
        count = collections.Counter()
        for event in batch:
            eid = event["id"]
            if eid in keys:
                continue
            keys.add(eid)
            available = assets(event, host)
            virtual = event.get("virtualsite_url") or ""
            if not virtual.startswith(f"/virtual/{year}/"):
                continue
            names = [a["fullname"] for a in event.get("authors") or [] if a.get("fullname")]
            linked = {event.get("paper_url"), event.get("paper_pdf_url")}
            linked.update(e.get("uri") for e in event.get("eventmedia") or [] if e.get("name") in ("OpenReview", "Paper PDF", "Paper"))
            records.append(dict(title=event["name"], venue=venue, year=year, authors=names, event=eid, links=sorted(x for x in linked if x), evidence="https://" + host + virtual, assets=available, listing=address(code, year), modified=max((x.get("modified") or "" for x in event.get("eventmedia") or []), default="")))
            count.update(available.keys())
        counts.append(dict(venue=venue, year=year, expected=total, indexed=len(keys), **count))
    save(CACHE / "events.jsonl", "".join(serial(r) + "\n" for r in records))
    save(LOGS / "indexes.json", json.dumps(counts, indent=2))
    return records

def author_match(authors, committee):
    if not authors or not committee:
        return False
    sequence = normalized(" ".join(map(str, authors)) if isinstance(authors, list) else authors)
    return any(len(normalized(name)) > 3 and normalized(name) in sequence for name in committee)

def schedule(records, papers):
    papers = list(papers)
    wanted = {(p["venue"].lower(), int(p["year"]), normalized(p["title"])) for p in papers}
    corrections = {row["id"]: row for row in rows(DATA / "manual.jsonl")}
    by_title = collections.defaultdict(list)
    by_link = collections.defaultdict(list)
    venues = {a.lower() for a, b in SOURCES.values()}
    for event in itertools.chain(records, rows(DATA / "usenix.jsonl"), rows(DATA / "verified-links.jsonl")):
        group = (event["venue"].lower(), int(event["year"]))
        venues.add(group[0])
        clean = normalized(event["title"])
        if (*group, clean) not in wanted:
            continue
        by_title[group, clean].append(event)
        for url in event["links"] + [event["evidence"]]:
            by_link[group, url].append(event)
    items, misses = [], []
    tally = collections.defaultdict(collections.Counter)
    seen = set()
    for p in papers:
        venue, year = p["venue"], int(p["year"])
        if venue.lower() not in venues:
            continue
        pid = str(p["id"])
        if pid in seen:
            continue
        seen.add(pid)
        if not re.fullmatch(r"[\w-]{1,75}", pid):
            raise ValueError(pid)
        title = normalized(p["title"])
        group = (venue.lower(), year)
        stats = tally[f"{venue} {year}"]
        stats["papers"] += 1
        links = set(p.get(k) for k in ("source", "url", "pdf", "forum", "virtual") if isinstance(p.get(k), str))
        linked = {event["event"] for link in links for event in by_link[group, link]}
        reasons = []
        matches = {}
        for ev in by_title[group, title]:
            people_match = author_match(p.get("authors"), ev["authors"])
            exact_link = ev["event"] in linked
            if not (people_match or exact_link):
                reasons.append("author_mismatch")
                continue
            stats_key = (int(exact_link), int(people_match), ev.get("modified", ""))
            for kind, url in ev["assets"].items():
                if kind not in matches or stats_key > matches[kind][0]:
                    matches[kind] = (stats_key, ev, url)
            reasons.append("no_media")
        if not matches:
            reason = min(reasons) if reasons else "title_missing"
            stats[reason] += 1
            misses.append(dict(pid=pid, reason=reason, venue=venue, year=year, title=p["title"]))
            continue
        stats["with_media"] += 1
        for kind, (score, ev, url) in matches.items():
            key = f"talk-{pid}-{kind}"
            manual = corrections.get(key, {})
            if manual.get("exclude") and manual.get("url") == url:
                stats["duplicate_source" if manual.get("alternateFor") else "excluded"] += 1
                continue
            extra = {}
            if kind == "slides" and manual.get("asPoster") and manual["url"] == url and "poster" not in matches:
                extra = dict(originalId=key, verifiedHash=manual["sha256"])
                kind = "poster"
                key = f"talk-{pid}-{kind}"
            items.append(dict(id=key, pid=pid, kind=kind, title=ev["title"], venue=venue, year=year, url=url, evidence=ev["evidence"], listing=ev.get("listing", ev["evidence"]), matched="title+link" if score[0] else "title+author", **extra))
            stats[kind] += 1
    save(DATA / "available.jsonl", "".join(serial(row) + "\n" for row in items))
    save(LOGS / "unmatched.jsonl", "".join(serial(row) + "\n" for row in misses))
    save(LOGS / "coverage.json", json.dumps(tally, indent=2, sort_keys=True))
    print("Selected", len(seen), "papers", "available", collections.Counter(x["kind"] for x in items), "missing", collections.Counter(x["reason"] for x in misses), flush=True)
    return items

def main():
    ensure()
    ap = argparse.ArgumentParser()
    ap.add_argument("--fetch", nargs="*")
    ap.add_argument("--indexes", nargs="*", type=Path)
    ap.add_argument("--papers", type=Path)
    ap.add_argument("--verified", type=Path)
    options = ap.parse_args()
    for key in options.fetch or []:
        if not re.fullmatch(r"(IL|MC|NP|CV|IV)202[456]", key):
            raise ValueError(key)
        fetch_index(key[:2], int(key[2:]))
    if options.indexes is not None:
        records = metadata(options.indexes)
        print(len(records), "conference events")
    else:
        if options.papers and not (CACHE / "events.jsonl").is_file():
            raise FileNotFoundError("No event cache. Pass --indexes with the official event directories")
        records = rows(CACHE / "events.jsonl")
    if options.papers:
        if not options.papers.is_file():
            raise FileNotFoundError(options.papers)
        papers = rows(options.papers)
        if options.verified:
            verified = {f.stem for f in options.verified.glob("*.json")}
            if not verified:
                raise ValueError("No verified papers")
            papers = (paper for paper in papers if paper["id"] in verified)
        schedule(records, papers)

if __name__ == "__main__":
    main()

