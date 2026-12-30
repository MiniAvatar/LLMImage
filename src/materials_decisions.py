import hashlib
import json
import re
import pymupdf
from materials_index import DATA, LOGS, rows, save, serial
from materials_fetch import local, marker

def arguments(parser):
    parser.add_argument("--cover", nargs="+", default=[], metavar="PAPER=PAGE", help="Use a manually reviewed slide, numbered from one")
    parser.add_argument("--approve", nargs="+", default=[], metavar="PAPER", help="Confirm a title warning after checking the original deck")
    parser.add_argument("--alternate", nargs="+", default=[], metavar="PAPER", help="Keep a visually identical one-page PDF as an extra poster source")
    parser.add_argument("--as-poster", nargs="+", default=[], metavar="PAPER", help="Use a verified one-page PDF in place of a missing poster")
    parser.add_argument("--exclude", nargs="+", default=[], metavar="PAPER-KIND=REASON", help="Withhold an unsuitable source and keep its URL and hash")
    parser.add_argument("--rank", nargs="+", default=[], metavar="PAPER-KIND=POSITION", help="Set the sorting preference of a reviewed poster or deck")

def requested(opts):
    return any((opts.cover,opts.approve,opts.alternate,opts.as_poster,opts.exclude,opts.rank))

def decide(opts):
    plan = {r["id"]:r for r in rows(DATA / "available.jsonl")}
    notes = {r["id"]:r for r in rows(DATA / "manual.jsonl")}
    provenance = {(r["id"],r.get("url"),r.get("sha256")) for r in rows(LOGS / "jobs.jsonl") if r.get("sha256")}
    changed = set()

    def target(token, kind=""):
        suffix = "-" + kind if kind else ""
        key = "talk-" + token + suffix
        if key not in plan or not re.fullmatch(r"talk-[\w-]+-(poster|slides)",key):
            raise ValueError("No source in the selected snapshot for " + key)
        return plan[key]

    def inspected(job):
        data = json.loads(marker(job).read_bytes())
        if data["url"] != job["url"] or (data["id"],data["url"],data["sha256"]) not in provenance:
            raise ValueError("Source changed since inspection for " + job["id"])
        return data

    def checked(job, single=False):
        raw = local(job)
        if raw.is_file():
            digest = hashlib.sha256(raw.read_bytes()).hexdigest()
            if (job["id"],job["url"],digest) not in provenance:
                raise ValueError("Unverified source for " + job["id"])
            if single:
                with pymupdf.open(raw) as source:
                    if len(source) != 1:
                        raise ValueError("Expected one page for " + job["id"])
            return digest
        if single:
            raise ValueError("Single-page PDF not available for " + job["id"])
        return inspected(job)["sha256"]

    def set_note(job, **fields):
        key = job["id"]
        note = notes.setdefault(key,dict(id=key))
        note.update(fields)
        changed.add(key)

    if set(opts.alternate) & set(opts.as_poster):
        raise ValueError("Only one use is allowed for a single-page PDF")
    for token in opts.alternate + opts.as_poster:
        poster_id = f"talk-{token}-poster"
        slide_id = f"talk-{token}-slides"
        prior = notes.get(slide_id, {})
        if slide_id not in plan and poster_id in plan and (slide_id, prior.get("url"), prior.get("sha256")) in provenance:
            if token in opts.alternate and prior.get("alternateFor") == poster_id:
                continue
            if token in opts.as_poster and prior.get("asPoster") and plan[poster_id].get("verifiedHash") == prior["sha256"]:
                continue
        item = target(token, "slides")
        digest = checked(item, True)
        if token in opts.alternate:
            poster = inspected(target(token, "poster"))
            if poster["pid"] != item["pid"]:
                raise ValueError("Different papers")
            set_note(item, exclude="Same poster as the PNG", alternateFor=poster_id, sha256=digest, url=item["url"])
        else:
            if poster_id in plan:
                raise ValueError("Poster already listed for " + token)
            set_note(item, asPoster=True, sha256=digest, url=item["url"])
    for token in opts.approve:
        item = target(token, "slides")
        deck = inspected(item)
        set_note(item, approved=True, sha256=deck["sha256"], url=deck["url"])
    for arg in opts.cover:
        token, value = arg.split("=",1)
        item = target(token, "slides")
        deck = inspected(item)
        if not 1 <= int(value) <= len(deck["pages"]):
            raise ValueError("Page outside the deck for " + item["id"])
        set_note(item, cover=int(value))
    for arg in opts.rank:
        token, value = arg.split("=",1)
        item = target(token)
        checked(item)
        set_note(item, rank=int(value))
    for arg in opts.exclude:
        token, reason = arg.split("=",1)
        if "talk-" + token not in plan and notes.get("talk-" + token, {}).get("exclude") == reason.strip():
            continue
        item = target(token)
        if not reason.strip() or item["id"] in changed:
            raise ValueError("Missing reason or conflicting decision for " + token)
        if not local(item).is_file() and not marker(item).is_file():
            sibling = target(item["pid"], "slides" if item["kind"] == "poster" else "poster")
            checked(sibling)
            set_note(item, exclude=reason.strip(), evidence=item["evidence"], url=item["url"])
        else:
            set_note(item, exclude=reason.strip(), sha256=checked(item), url=item["url"])
    save(DATA / "manual.jsonl", "".join(serial(n) + "\n" for n in notes.values()))
    print("Reviewed", len(changed), "material records", flush=True)

