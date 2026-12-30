import argparse
import csv
import re
from collections import Counter,defaultdict
from itertools import chain
from pathlib import Path
from index_sources import out,clean,norm,nonpaper,programs,db_conf,ranking,write_csv,names,web
from sources_text import stream,attach_text
from sources_extra import vis_records
from sources_early import early
from sources_fetch import feeds
from sources_scope05_merge import literature,bydoi,oa_info

base=out/"scope05"
targets={(v,y)for v in ("ACL","IEEE VIS","KDD","SIGIR","WWW")for y in range(2024,2027)}
targets.update({("AAAI",2027),("ICLR",2027),("KDD",2027)})
fields=("scanned","out_of_scope","with_abstract")
omit=re.compile(r"^(?:correction:|withdrawn\b|editorial:)|RCR report$| (?:retraction|editorial)$",re.I)

def tab(path):
    with path.open(encoding="utf-8-sig",newline="")as src:
        yield from csv.DictReader(src)

def token(x):
    return x["venue"],int(x["year"]),norm(clean(x["title"]).rstrip("."))

def isscope(x):
    title=clean(x["title"]).rstrip(".")
    return bool(norm(title)and not nonpaper.search(title)and x.get("authors")and not omit.search(title))

def olddata(folder):
    sec={}
    for x in stream(folder/"abstractaudit/cache/cache.gz"):
        if x.get("venue")!="WWW"or not x.get("abstract"):
            continue
        url=x.get("source","")
        if not web(url):
            url=x.get("url","")
        if web(url):
            sec["WWW",norm(x["title"])]=(str(x.get("doi")or"").lower(),{norm(a)for a in names(x.get("authors")or[])},clean(x["abstract"]),url)
    old={}
    counts=defaultdict(Counter)
    tags={k:v for k,v in ranking(folder).items()if (v,2024)in targets}
    notices={x["OriginalPaperDOI"].lower().strip()for x in tab(folder/"doi/retraction_watch.csv")if x["RetractionNature"]=="Retraction"and x.get("OriginalPaperDOI")}
    for x,reason in chain(programs(folder),db_conf(folder,tags),vis_records(),early(folder)):
        group=x["venue"],int(x["year"])
        if group not in targets:
            continue
        k=token(x)
        if k in old:
            continue
        stats=counts[group]
        stats["scanned"]+=1
        if not reason and not isscope(x):
            reason="Non-paper or missing data"
        skip=x.get("doi","").lower()in notices
        if reason:
            stats["out_of_scope"]+=1
        elif skip:
            stats["retracted"]+=1
        raw=bool(clean(x.get("abstract")))
        attach_text(sec,x,clean(x["title"]).rstrip("."))
        abstract=bool(clean(x.get("abstract")))
        counted=abstract and not reason and not skip
        stats["with_abstract"]+=int(counted)
        url=x.get("url","")
        doi=x.get("doi")or(url.split("doi.org/")[-1]if"doi.org/"in url else"")
        old[k]=dict(old_title=x["title"],old_doi=doi,old_track=x.get("track",""),old_reason=reason,old_raw_abstract=int(raw),old_available=int(abstract),old_with_abstract=int(counted),old_reference=x.get("dblp")or x.get("source")or url)
    return old,counts

def audit(folder):
    original={(a["venue"],int(a["year"])):Counter({k:int(a[k])for k in (*fields,"retracted")})for a in tab(out/"coverage.csv")}
    old,totals=olddata(folder)
    diffs=[(g,original.get(g,Counter()),totals[g])for g in sorted(targets)if original.get(g,Counter())!=totals[g]]
    if diffs:
        raise ValueError(diffs)
    docs=bydoi(folder)
    active={token(x):x for x in tab(base/"audit.csv")}
    lookup={(k[0],k[1],x["old_doi"].lower()):k for k,x in old.items()if x["old_doi"]}
    items=[]
    all_keys=set()
    track_totals=defaultdict(Counter)
    year_totals=defaultdict(Counter)
    for x in literature(folder):
        k=token(x)
        v,y,t=k
        entry=active.pop(k)
        if not isscope(x)or entry["state"]=="notice":
            raise ValueError(entry)
        doi=x["doi"].lower()
        hit=lookup.get((v,y,doi))
        if hit and hit!=k:
            raise ValueError((hit,k))
        if k in old and doi and old[k]["old_doi"]and old[k]["old_doi"].lower()!=doi:
            raise ValueError((doi,old[k]["old_doi"]))
        kind="normalized_title"if k in old else"new"
        if k in all_keys:
            raise ValueError(k)
        all_keys.add(k)
        prior=old.get(k,{f:""for f in next(iter(old.values()))})
        info=oa_info(x,docs)
        origin=""
        if clean(x["abstract"]):
            origin=x.get("abstract_source")or entry["source"]
            if v=="SIGIR":
                origin=feeds[f"sigir{y%100}.html"]
            if v in ("WWW","KDD"):
                origin=("dm/WW_listing.json#"if v=="WWW"else"dm/KD_listing.json#")+doi
        elif info and info["abstract"]:
            origin=info["reference"]
        added=int(kind=="new")
        reopened=int(bool(prior["old_reason"]))
        existing=1-added-reopened
        gain=int(bool(origin or prior["old_available"])and not prior["old_with_abstract"])
        inc=dict(examined=1,already_scanned=1-added,already_in_scope=existing,reopened=reopened,scanned_delta=added,out_of_scope_delta=-reopened,with_abstract_delta=gain,added_abstracts=added*gain,reopened_abstracts=reopened*gain,existing_abstracts=existing*gain,new_candidates=int(entry["state"]=="candidate"))
        items.append(dict(**entry,match=kind,**prior,scope05_abstract=origin,**inc))
        track_totals[v,y,entry["track"]].update(inc)
        year_totals[v,y].update(inc)
    if active:
        raise ValueError(len(active))
    aggregate=[]
    for v,y in sorted(targets):
        before=totals[v,y]
        delta=year_totals[v,y]
        now=dict(venue=v,year=y)
        for field in fields:
            now["prior_"+field]=before[field]
            now[field+"_delta"]=delta[field+"_delta"]
            now[field]=before[field]+delta[field+"_delta"]
        for key in inc:
            now[key]=delta[key]
        aggregate.append(now)
        print(v,y,*(delta[f+"_delta"]for f in fields),delta["existing_abstracts"])
    print(Counter(x["match"]for x in items))
    print(Counter((x["venue"],x["year"],x["old_reason"],x["match"])for x in items))
    print({field:sum(x[field]for x in items)for field in inc})
    write_csv(base/"overlay_records.csv",items)
    write_csv(base/"overlay_tracks.csv",[dict(venue=v,year=y,track=t,**counts)for(v,y,t),counts in sorted(track_totals.items())])
    write_csv(base/"overlay.csv",aggregate)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("metadata",type=Path)
    audit(parser.parse_args().metadata)

