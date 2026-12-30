import csv
import hashlib
import json
from collections import Counter, defaultdict
from urllib.parse import urlsplit
from index_sources import cache, emit, norm, out, rows, write_csv
from sources_extra import article_links
from sources_reconcile import confirmed_preprints

def stages():
    stage = cache / "stage"
    items = list(rows(stage / "candidates.jsonl"))
    info = list(rows(stage / "duplicates.jsonl"))
    with (stage / "coverage.csv").open(encoding="utf-8-sig",newline="") as f:
        coverage = list(csv.DictReader(f))
    return items, info, coverage

def inspect(items,dups,coverage):
    by_venue = defaultdict(list)
    keys = Counter()
    doi = Counter()
    links = Counter()
    for p in items:
        if not p["title"] or not any(p["authors"]) or p["confidence"] not in {"high","medium","review"}:
            raise ValueError(("metadata",p["title"]))
        if p["year"] not in {2024,2025,2026,2027}:
            raise ValueError(("year",p["title"]))
        if p["year"] == 2027 and (p.get("publication_year") not in (2024,2025,2026) or not p.get("evidence") or not p.get("public_version")):
            raise ValueError(("early",p["title"]))
        article_links(p)
        for url in [p["source"],*p["pdfs"]]:
            addr = urlsplit(url)
            if addr.scheme != "https" or not addr.hostname or addr.username or addr.password:
                raise ValueError(("bad address",url))
        keys[norm(p["title"])] += 1
        if p["doi"]:
            doi[p["doi"].lower()] += 1
        links.update(p["pdfs"])
        by_venue[p["venue"],p["year"]].append(p)
    for kind,lookup in (("title",keys),("DOI",doi),("PDF",links)):
        repeated = [(k,n)for k,n in lookup.items() if n>1]
        if repeated:
            raise ValueError((kind,repeated[:4]))
    seen = set()
    for row in coverage:
        v,y = row["venue"],int(row["year"])
        if (v,y) in seen:
            raise ValueError(("repeated venue",v,y))
        seen.add((v,y))
        papers = by_venue[v,y]
        counts = Counter(x["confidence"] for x in papers)
        if any(counts[k]!=int(row[k]) for k in ("high","medium","review")):
            raise ValueError(("count",v,y))
        row["with_link"] = sum(bool(x["pdfs"]) for x in papers)
        row["with_arxiv"] = sum(any("arxiv.org/pdf/" in u for u in x["pdfs"]) for x in papers)
        row["candidate_abstracts"] = sum(bool(x.get("abstract")) for x in papers)
        row["absent_pdf"] = len(papers) - row["with_link"]
        row["preprint_only"] = sum(bool(x["pdfs"]) and all("arxiv.org/pdf/" in u for u in x["pdfs"]) for x in papers)
        row["with_doi"] = sum(bool(x["doi"]) for x in papers)
        row["source_hosts"] = " ".join(sorted({urlsplit(x["source"]).hostname for x in papers}))
        row["supplemental_abstracts"] = sum(bool(x.get("match_index") or x.get("abstract_source")) and bool(x["abstract"]) for x in papers)
        row["scope"] = scope(v,y,row)
    if set(by_venue)-seen:
        raise ValueError(("unknown venue",set(by_venue)-seen))
    early = [x for x in items if x["year"]==2027]
    return dict(
        scanned=sum(int(x["scanned"]) for x in coverage),
        scope_exclusions=sum(int(x["out_of_scope"]) for x in coverage),
        retractions=sum(int(x["retracted"]) for x in coverage),
        catalog_series=len({x["directory"] for x in coverage}),
        no_index_years=[f'{x["venue"]} {x["year"]}' for x in coverage if not int(x["scanned"]) and x["scope"]!="off year"],
        candidates=len(items),
        confidence=dict(Counter(x["confidence"] for x in items)),
        with_pdf_link=sum(bool(p["pdfs"])for p in items),
        without_pdf_link=sum(not p["pdfs"] for p in items),
        with_doi=sum(bool(p["doi"]) for p in items),
        with_abstract=sum(bool(p["abstract"])for p in items),
        duplicate_decisions=len(dups),
        publication_2026_conference_2027=sum(x["publication_year"]==2026 for x in early),
        public_by_2026_conference_2027=len(early),
        early_sources=dict(Counter(x["public_version"] for x in early)),
        with_preprint_link=sum(x["with_arxiv"] for x in coverage),
        preprint_title_variants=sum(bool(x.get("preprint_match"))for x in items),
        preprint_only=sum(x["preprint_only"] for x in coverage),
        venues=sorted({x["venue"]for x in items}),
        years=dict(Counter(x["year"] for x in items)),
    )

def scope(v,y,row):
    if (v,y) in {("FM",2025),("ICCV",2024),("ICCV",2026)}:
        return "off year"
    if y==2027:
        return "early public records with dated evidence"
    if not int(row["scanned"]):
        return "unavailable"
    if v in {"SIGMOD","UbiComp"}:
        return "title or DOI matched to conference program"
    if v=="VLDB":
        return "PVLDB volume and issue"
    if v=="ACL":
        return "Anthology long papers"
    if v=="NeurIPS" and y==2026:
        return "conference program"
    if v in {"AAAI","IJCAI","ICLR","ICML","NeurIPS","JMLR"}:
        return "proceedings or journal index"
    if row["kind"]=="journal":
        return "journal volume snapshot"
    return "partial abstract or track evidence"

def media_summary(items):
    counts = Counter()
    for p in items:
        for url in p["pdfs"]:
            counts[urlsplit(url).hostname] += 1
    return dict(sorted(counts.items()))

def publish():
    items,dups,coverage = stages()
    confirmed_preprints(items)
    items.sort(key=lambda p:(["high","medium","review"].index(p["confidence"]),not bool(p["pdfs"]),p["venue"],-p["year"],p["title"]))
    summary = inspect(items,dups,coverage)
    summary["pdf_hosts"] = media_summary(items)
    out.mkdir(parents=True,exist_ok=True)
    emit(out/"duplicates.jsonl",dups)
    write_csv(out/"coverage.csv",coverage)
    early = [dict(venue=p["venue"],conference_year=p["year"],public_year=p["publication_year"],version=p["public_version"],title=p["title"],source=p["source"],evidence=p["evidence"],pdf_links=" ".join(p["pdfs"]))for p in items if p["year"]==2027]
    if early:
        write_csv(out/"early.csv",early)
    emit(out/"candidates.jsonl",items)
    summary["index_sha256"] = hashlib.sha256((out/"candidates.jsonl").read_bytes()).hexdigest()
    text = json.dumps(summary,ensure_ascii=False,indent=2)
    temp = out/"summary.json.part"
    temp.write_text(text+"\n",encoding="utf8")
    temp.replace(out/"summary.json")
    print({k:v for k,v in summary.items() if k not in ("venues","pdf_hosts")})

if __name__ == "__main__":
    publish()
