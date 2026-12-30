import argparse
import hashlib
import json
import re
from materials_batch import compact, exclusive
from materials_index import DATA, LOGS, MEDIA, ROOT, rows, save, serial

def confirm(name, expected):
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", name) or not re.fullmatch("[a-f0-9]{64}", expected):
        raise ValueError("Invalid batch name or SHA256")
    baseline = json.loads((LOGS / f"batch-{name}.json").read_bytes())
    report = json.loads((LOGS / f"audit-{name}.json").read_bytes())
    path = LOGS / f"stage-{name}.jsonl"
    body = path.read_bytes()
    if report["issues"] or report["snapshot"] != baseline["snapshot"]:
        raise ValueError("Staged materials need a clean audit on the same snapshot")
    if hashlib.sha256(body).hexdigest() != expected or report["manifestSHA256"] != expected:
        raise ValueError("Manifest changed since review")
    summary = json.loads((LOGS / f"published-{name}.json").read_bytes())
    if summary["review"] or summary["changed"] or summary["duplicates"]:
        raise ValueError("Unresolved material checks")
    items = [json.loads(line) for line in body.splitlines() if line]
    selected = {item["id"]: item for item in items}
    if len(items) != len(selected):
        raise ValueError("Duplicate material ID")
    previous = {item["id"]: item for item in rows(DATA / "talks.jsonl")}
    if any(selected.get(k) != v for k, v in previous.items()):
        raise ValueError("Earlier materials or cover pages would change")
    current = {item["id"] for item in rows(ROOT / "data/papers.jsonl")}
    reviewed = {r["id"]:r for r in rows(LOGS / f"review-{name}.jsonl")}
    active = set()
    for item in items:
        key = item["id"]
        if key not in previous:
            check = reviewed.get(key, {})
            if not check.get("visible") or check.get("sha256") != item["sha256"] or check.get("cover") != item["cover"]:
                raise ValueError("Stale review for " + key)
            if item["kind"] == "slides" and not check.get("coverReviewed"):
                raise ValueError("Unconfirmed slide cover for " + key)
            if item["pid"] not in current or item.get("notices"):
                raise ValueError("Revisit subject or rights for " + key)
        for page in item["pages"]:
            active.update((page["src"], page["thumb"]))
    if len(active) != report["files"] or sum((ROOT / file).stat().st_size for file in active) != report["bytes"]:
        raise ValueError("Media files changed since audit")
    report["notForPublication"] = sorted({f.relative_to(ROOT).as_posix() for f in MEDIA.rglob("*.webp")} - active)
    save(LOGS / f"audit-{name}.json", serial(report))
    text = body.decode("utf8").replace("\r\n", "\n")
    save(DATA / "talks.jsonl", text)
    save(LOGS / "published.json", json.dumps(summary, indent=2))
    save(LOGS / "audit.json", json.dumps(report, sort_keys=True, indent=2))
    compact()
    print("Confirmed", name, "records", len(selected), "files", len(active), "SHA256", expected)

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--batch", required=True)
    parser.add_argument("--sha256", required=True, help="Digest of the batch manifest checked against the reviewed contact sheets")
    args = parser.parse_args()
    with exclusive():
        confirm(args.batch, args.sha256)
