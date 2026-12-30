import json
from index_sources import cache, rows
from sources_extra import cross_records, tree
from sources_fetch import feeds

def early(r):
    site = "https://lj2lijia.github.io/publications/"
    announced = {
        "2612.20946": ("AAAI", "Conference", "https://arxiv.org/abs/2612.20946v2"),
        "2606.07591": ("AAAI", "Conference", "https://github.com/InternScience/ResearchClawBench"),
        "2605.05700": ("ICSE", "Conference", site),
        "2604.24222": ("ICSE", "Conference", site),
        "2606.11817": ("ICSE", "Conference", site),
        "2607.02911": ("ICSE", "Conference", site),
        "2511.11019": ("ICSE", "Conference", "https://github.com/bytedance/PatchEval"),
        "2608.03063": ("KDD", "Applied Data Science", "https://github.com/125jx/SeqLLM"),
        "2610.34878": ("KDD", "Conference", "https://github.com/SirryChen/ClinVerse"),
    }
    papers = {
        "2612.20946": ("Keep Feeding: Accelerating AI Agents via Rolling-Horizon Action Speculation","Ziyu Cheng, Chang Han, Songtao Guo, Mingyan Li, Wenhan Yu, Ying Zhou"),
        "2604.24222": ("Learning from Execution: Self-Evolving Memory for Private-Library Code Generation","Mofei Li, Taozhi Chen, Guowei Yang, Jia Li"),
    }
    with (r/"dblp/axwriters.jsonl").open(encoding="utf-8-sig") as stream:
        for line in stream:
            if line[2:12] in announced:
                ident,title,authors = json.loads(line)
                if ident == "2606.07591":
                    authors = authors.replace("Bo Zhang, Lei Bai, Wenlong Zhang","Lei Bai, Bo Zhang, Wenlong Zhang")
                papers.setdefault(ident,(title,authors))
    for ident,(venue,track,announcement) in announced.items():
        title,authors = papers[ident]
        yield dict(venue=venue,year=2027,track=track,publication_year=2000+int(ident[:2]),public_version="author manuscript",arxiv=ident,title=title,authors=authors,url="https://arxiv.org/abs/"+ident,source=announcement,pdf="https://arxiv.org/pdf/"+ident,curated_confidence="high"),""

def vldb(r):
    by_page = {}
    for x in rows(r/"dblp/journals_pvldb.jsonl"):
        page = x["pages"].split("-")[0]
        if not page.isdigit():
            continue
        doi = next((u.split("doi.org/")[1] for u in x["ee"] if "doi.org/" in u),"")
        by_page[int(x["volume"]),int(x["number"]),int(page)] = dict(doi=doi,dblp="https://dblp.org/rec/"+x["key"],publication_year=x["year"])
    for x in cross_records(cache/"vldb2026.json"):
        page = x.get("page","").split("-")[0]
        if not page.isdigit():
            continue
        key = int(x["volume"]),int(x["issue"]),int(page)
        by_page.setdefault(key,{}).update(doi=x["DOI"],publication_year=int(x["published"]["date-parts"][0][0]))
    for v in range(17,21):
        key = "pvldb"+str(v)
        payload = tree(key).xpath('//script[@id="__NEXT_DATA__"]')
        if not payload:
            continue
        issues = json.loads(payload[0].text)["props"]["pageProps"]["groupedIssues"]
        for number,entries in issues.items():
            issue = int(number)
            year = v+2007+int(issue == 13 and v in (17,18))
            evidence = feeds[key+".html"]
            if issue == 13:
                evidence = f"https://www.vldb.org/pvldb/vol{v}/FrontMatterVol{v}No13.pdf#page=2"
            if v == 20:
                evidence = feeds["vldb27.html"]
            for x in entries:
                first = x.get("start_page")
                if not first:
                    continue
                found = by_page.get((v,issue,first),{})
                paper = dict(venue="VLDB",year=year,title=x["title"],authors=x["authors"],volume=str(v),issue=number,track="PVLDB",url=x["pdf"],pdf=x["pdf"],source=evidence,public_version="PVLDB article",**found)
                reason = ""
                if v==19 and issue==13:
                    reason = "Unconfirmed conference year"
                elif year == 2027 and found.get("publication_year") != 2026:
                    reason = "Unconfirmed publication year"
                elif x.get("end_page",first)-first+1 < 8:
                    reason = "Short or incomplete"
                if v == 20 and first in {136,298,410,424,452,594,609,677,811}:
                    paper["curated_confidence"] = "high"
                yield paper,reason

