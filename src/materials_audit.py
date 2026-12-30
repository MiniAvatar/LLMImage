import argparse
import collections
import hashlib
import json
import re
from pathlib import Path
from PIL import Image
from materials_index import DATA, LOGS, ROOT, rows, save

def audit(papers, manifest=DATA / "talks.jsonl", report=LOGS / "audit.json"):
    manifest_sha = hashlib.sha256(manifest.read_bytes()).hexdigest()
    by_paper = {p["id"]: p for p in rows(papers)} if papers else None
    jobs = [r for r in rows(LOGS / "jobs.jsonl") if r.get("sha256")]
    status = {(r["url"], r["sha256"]) for r in jobs}
    lengths = {(r["id"], r["url"], r["sha256"]):r["pages"] for r in jobs if r.get("status") == "ready" and r.get("pages")}
    refs = {r["id"]: r for r in rows(DATA / "available.jsonl")}
    seen = set()
    files = {}
    per_kind = collections.defaultdict(collections.Counter)
    per_meeting = collections.defaultdict(collections.Counter)
    per_paper = set()
    issues = []
    for item in rows(manifest):
        source = refs.get(item["id"])
        if not source or any(source[field] != item.get(field) for field in ("url","pid","evidence","listing","kind")):
            issues.append([item["id"], "source"])
        if lengths.get((item["id"], item["url"], item["sha256"])) != len(item["pages"]):
            issues.append([item["id"], "page count"])
        if by_paper is not None:
            record = by_paper.get(item["pid"], {})
            if any(record.get(field) != item[field] for field in ("venue", "year")):
                issues.append([item["id"], "paper"])
        if item["sha256"] in seen or (item["url"], item["sha256"]) not in status:
            issues.append([item["id"], "origin"])
        if "alternate" in item and (item["alternate"], item["alternateSha256"]) not in status:
            issues.append([item["id"], "alternate"])
        seen.add(item["sha256"])
        per_paper.add(item["pid"])
        kind = item["kind"]
        if not 1 <= item["cover"] <= len(item["pages"]) or (kind == "poster") != (len(item["pages"]) == 1):
            issues.append([item["id"], "cover"])
        counter = per_kind[kind]
        counter["records"] += 1
        per_meeting[f"{item['venue']} {item['year']}"][kind] += 1
        for num, page in enumerate(item["pages"], 1):
            counter["pages"] += 1
            try:
                if not page["palette"] or any(not re.fullmatch(r"#[0-9a-f]{6}", c) for c in page["palette"]):
                    raise ValueError("palette")
                parts = []
                for key in ("src", "thumb"):
                    filename = page[key]
                    if not re.fullmatch(r"media/talks/[0-9a-f]{2}/[0-9a-f]{20}t?\.webp", filename):
                        raise ValueError("path")
                    path = ROOT / filename
                    parts.append(path.read_bytes())
                    if filename not in files:
                        with Image.open(path) as img:
                            if img.format != "WEBP":
                                raise ValueError("WebP")
                            img.load()
                            if key == "src" and img.size != (page["w"], page["h"]):
                                raise ValueError("dimensions")
                            if key == "thumb" and max(img.size) > 576:
                                raise ValueError("thumbnail")
                        files[filename] = len(parts[-1])
                        counter[key + "Bytes"] += files[filename]
                expected = hashlib.sha256(parts[0] + b"/" + parts[1]).hexdigest()[:20]
                if not page["src"].endswith(f"/{expected}.webp") or not page["thumb"].endswith(f"/{expected}t.webp"):
                    raise ValueError("checksum")
            except Exception as e:
                issues.append([item["id"], num, str(e)])
    if hashlib.sha256(manifest.read_bytes()).hexdigest() != manifest_sha:
        raise ValueError("Material inventory changed during review")
    summary = dict(papers=len(per_paper), files=len(files), bytes=sum(files.values()), metrics=per_kind, events=per_meeting, issues=issues, manifestSHA256=manifest_sha)
    save(report, json.dumps(summary, indent=2, sort_keys=True))
    print(json.dumps(summary, ensure_ascii=False))
    if issues:
        raise SystemExit(2)

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--papers", type=Path)
    opts = ap.parse_args()
    audit(opts.papers)

