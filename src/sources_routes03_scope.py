import argparse
import csv
import json
import re
from collections import Counter
from pathlib import Path
from index_sources import emit,norm,obj,out,rows,write_csv
from sources_routes03_fetch import results,prepare

tutorials={
    2024:{3671463:7,3671458:5,3671474:16,3671466:3,3671452:19,3671470:18,3671467:12,3671456:10,3671473:17,3671465:14,3671460:15,3671453:25,3671469:4,3671450:6},
    2025:{3736564:44,3736557:18,3736552:10,3736553:12,3736569:52,3736570:56,3736555:14,3736572:59,3736563:37,3736556:15,3736561:32,3736573:63},
}
conference_book={2024:"10.1145/3637528.",2025:"10.1145/3711896."}
program={2024:"https://kdd.org/kdd2024/tutorials/",2025:"https://www.kdd.org/kdd2025/tutorials/"}

def exclude(metadata,base):
    listings={x["doi"]:x for x in obj(metadata/"dm/KD_listing.json") if x.get("doi")}
    for paper in base:
        year=paper["year"]
        doi=paper["doi"]
        if paper["venue"]!="KDD" or year not in tutorials or not doi.startswith(conference_book[year]):
            continue
        ident=int(doi.split(".")[-1])
        if ident not in tutorials[year] or doi not in listings or norm(listings[doi]["title"])!=norm(paper["title"]):
            continue
        number=tutorials[year][ident]
        code="LS-"+str(number) if year==2024 else str(number)
        first,last,_=listings[doi]["pages"]
        yield dict(title=paper["title"],venue="KDD",year=year,doi=doi,source=paper["source"],type="Lecture-style tutorial survey",decision="exclude from main conference",session=code,pages=str(first)+"-"+str(last),evidence=program[year],policy=f"https://kdd.org/kdd{year}/call-for-lecture-style-tutorials/")

def audit(metadata):
    prepare()
    base=list(rows(out/"candidates.jsonl"))
    blacklist=list(exclude(metadata,base))
    emit(results/"exclude.jsonl",blacklist)
    write_csv(results/"exclude.csv",blacklist)
    original={p["doi"].lower():p for p in base if p["doi"]}
    indexed={norm(p["title"]):p for p in base}
    matched=[]
    n=0
    with (metadata/"doi/retraction_watch.csv").open(encoding="utf-8-sig")as f:
        for row in csv.DictReader(f):
            n+=1
            if row["OriginalPaperDOI"].lower().strip() in original or norm(row["Title"]) in indexed:
                matched.append(dict(doi=row["OriginalPaperDOI"],title=row["Title"],notice=row["RetractionDOI"],nature=row["RetractionNature"]))
    wrong_track=[]
    for p in base:
        if re.search(r"workshop|doctoral|demo\b|tutorial|poster session|short paper|withdrawn",p["track"],re.I):
            wrong_track.append(p["title"])
        elif p["venue"] in ("CVPR","ICCV") and re.search(r"content/(?:CVPR|ICCV)20\d\d(?:W|_workshops)",p["source"],re.I):
            wrong_track.append(p["title"])
        elif p["venue"]=="ACL" and ".acl-long." not in p["source"]:
            wrong_track.append(p["title"])
    rows26=[x for x in base if x["year"]==2026 and x["venue"]=="NeurIPS"]
    official=obj(metadata/"ml/raw/NP2026.json")["results"]
    allowed={f"https://openreview.net/group?id=NeurIPS.cc/2026/{track}" for track in ("Conference","Position_Paper_Track","Evaluations_and_Datasets_Track")}
    forums={x.get("paper_url")for x in official if (x.get("decision")or"").lower().startswith("accept") and x.get("sourceurl")in allowed}
    missing=[x["title"]for x in rows26 if x.get("forum")not in forums]
    summary=dict(examined=len(base),lecture_style_tutorials=dict(Counter(x["year"]for x in blacklist)),track_label_anomalies=wrong_track,neurips_2026_checked=len(rows26),neurips_2026_accepted_forum_mismatches=missing,retraction_watch_records=n,notice_matches=matched)
    (results/"scope.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print({k:len(v) if isinstance(v,list) else v for k,v in summary.items()})

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("metadata",type=Path)
    audit(parser.parse_args().metadata)

