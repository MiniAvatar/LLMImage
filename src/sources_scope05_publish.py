import argparse
import csv
import json
import re
from collections import Counter,defaultdict
from pathlib import Path
from urllib.parse import urlsplit
from index_sources import cache,out,root,names,clean,emit,norm,rows,obj,convert,classify,write_csv,nonpaper,ranking
from sources_scope05 import base,parts,index
from sources_scope05_merge import arxiv,literature,bydoi,oa_info,basis,key,overlap,public_link,similarity,people

def withdrawn(folder):
    dois=set()
    titles=set()
    with (folder/"doi/retraction_watch.csv").open(encoding="utf-8-sig")as stream:
        for event in csv.DictReader(stream):
            if event.get("OriginalPaperDOI"):
                dois.add(event["OriginalPaperDOI"].lower())
            if event.get("Title"):
                titles.add(norm(event["Title"]))
    return dois,titles

def duplicate_pairs(candidate,old):
    lookup=defaultdict(list)
    groups={}
    checked=set()
    new={norm(p["title"])for p in candidate}
    for row in old+candidate:
        k=norm(row["title"])
        if k in groups:
            continue
        group=people(row["authors"])
        groups[k]=group
        if k in new:
            shared=Counter((name,addr)for a in group for name,addr in lookup.get(a,()))
            for (title,address),n in shared.items():
                if n<2 or n<.5*max(1,min(len(group),len(groups[norm(title)]))):
                    continue
                score=similarity(row["title"],title)
                same_method=":"in row["title"]and":"in title and norm(title.split(":")[0])==norm(row["title"].split(":")[0])and len(norm(title.split(":")[0]))>=5
                if score>=.63 or same_method:
                    checked.add((k,norm(title)))
                    yield dict(title=row["title"],source=row["source"],other_title=title,other_source=address,authors=n,similarity=round(score,3))
        for author in group:
            lookup[author].append((row["title"],row["source"]))

def publish(folder):
    main,seen,dois,omitted,current,prior,priorids=basis(folder)
    manuscripts={p["arxiv"]:p for p in rows(parts/"manuscripts.jsonl")}
    byname=defaultdict(list)
    for ident,m in manuscripts.items():
        byname[key(m["title"])].append(ident)
    notices,bad_titles=withdrawn(folder)
    look=bydoi(folder)
    packets=[]
    updated=[]
    evidence=[]
    audit=[]
    todo=[]
    reasons={}
    watch=base/"decisions.jsonl"
    if watch.exists():
        reasons={norm(x["title"]):x for x in rows(watch)}
    fresh=literature(folder)
    blank=list(rows(parts/"no_gallery.jsonl"))
    def supplement(p,info):
        choices=set(info.get("urls",[])if info else[])
        for ident in byname[key(p["title"])]:
            choices.add(arxiv+ident)
        additions=[]
        for url in sorted(choices,key=lambda u:(not u.startswith(arxiv),u)):
            if url in prior or url in p["pdfs"]:
                continue
            record=info and url in info["urls"]
            ident=url.removeprefix(arxiv)if url.startswith(arxiv)else""
            variant=manuscripts.get(ident)
            if ident:
                if ident in priorids or not variant:
                    continue
                n,f,g=overlap(p["authors"],variant["authors"])
                title=variant["title"]
                strict=key(p["title"])==key(title)
                if n<min(2,len(p["authors"])) or min(f,g)<.6 and ident!="2402.07909":
                    continue
                if not strict and not record:
                    continue
                if n==1 and (f<1 or g<1):
                    continue
                if not -1<=p["year"]-2000-int(ident[:2])<=4:
                    continue
                proof=info["reference"]if record else "https://arxiv.org/abs/"+ident
                method="Publication DOI and matching author groups"if record else"Exact normalized title and matching authors"
                additions.append((url,dict(pdf=url,method=method,url=proof,matched_authors=n,version_title=title)))
            elif record:
                additions.append((url,dict(pdf=url,method="OA location with matching DOI, title and authors",url=info["reference"],matched_authors=info["shared"],version_title=info["title"])))
        ids=[u for u,x in additions if u.startswith(arxiv)]
        if len(ids)>1:
            additions=[(u,x)for u,x in additions if u not in ids]
        if not additions:
            return []
        p["supplement_evidence"]=list(p.get("supplement_evidence",[]))+[x for u,x in additions]
        urls=[u for u,x in additions]
        if urls[0].startswith(arxiv):
            p["arxiv"]=urls[0].removeprefix(arxiv)
            detail=additions[0][1]
            p["preprint_title"]=detail["version_title"]
            p["preprint_match"]=dict(similarity=round(similarity(detail["version_title"],p["title"]),4),shared_authors=detail["matched_authors"])
        p["pdfs"]=p["pdfs"]+urls if p["venue"]=="ACL"else urls+p["pdfs"]
        return urls
    for j,original in enumerate(fresh+blank):
        p=dict(original)
        update=j>=len(fresh)
        title=p["title"]
        k=norm(title)
        doi=p["doi"].lower()
        group=p["venue"],p["year"],p["track"]
        info=oa_info(p,look)
        if not p["abstract"]and info and info["abstract"]:
            p.update(abstract=info["abstract"],abstract_source=info["reference"])
        kind=classify(title,p["abstract"])
        if p["year"]==2027:
            kind="high"
        manual=reasons.get(k,{})
        if manual:
            kind=manual.get("confidence",kind)
        state=""
        if doi in notices or k in bad_titles or info and info["retracted"]:
            state="notice"
        elif not k or not p["authors"]or nonpaper.search(title)or manual.get("exclude"):
            state="excluded"
        elif not update and (k in seen or doi and doi in dois or k in omitted or any(u in prior for u in p["pdfs"])):
            state="already_known"
        elif not kind:
            state="no_signal"
        else:
            if update:
                p=dict(current.get(k,p))
            else:
                p["confidence"]=kind
            urls=supplement(p,info)
            if update and not urls:
                state="no_new_link"
            else:
                if update:
                    p={field:v for field,v in p.items()if field not in ("id","tier")}
                    p["added_pdfs"]=urls
                    updated.append(p)
                    state="new_route"
                else:
                    packets.append(p)
                    state="candidate"
                    seen.add(k)
                    if doi:
                        dois.add(doi)
                prior.update(p["pdfs"])
                priorids.update(m[1]for u in p["pdfs"]if(m:=public_link.fullmatch(u)))
                basis_sources=p.get("supplement_evidence",[])
                evidence.append(dict(venue=p["venue"],year=p["year"],title=title,authors="; ".join(p["authors"]),track=p["track"],doi=p["doi"],mode=state,source=p["source"],confirmation=p.get("evidence")or p.get("dblp")or p["source"],dblp=p.get("dblp",""),confidence=p["confidence"],pdfs=" ".join(p["pdfs"]if not update else urls),manuscript=p.get("preprint_title",""),shared_authors=p.get("preprint_match",{}).get("shared_authors",""),basis=" | ".join(x["method"]for x in basis_sources),version_evidence=" ".join(x["url"]for x in basis_sources)))
        if not update:
            audit.append(dict(venue=p["venue"],year=p["year"],track=p["track"],title=title,state=state,doi=p["doi"],source=p["source"],confidence=kind,confirmation=p.get("evidence",p["source"])))
    packets.sort(key=lambda p:(p["venue"]!="ACL",p["year"]!=2027,p["confidence"]!="high",p["venue"],-p["year"],p["title"]))
    emit(base/"candidates.jsonl",packets)
    emit(base/"acl_short.jsonl",[p for p in packets if p["venue"]=="ACL"])
    emit(base/"existing_routes.jsonl",updated)
    emit(base/"early.jsonl",[p for p in packets if p["year"]==2027])
    write_csv(base/"evidence.csv",evidence)
    write_csv(base/"audit.csv",audit)
    checks=list(duplicate_pairs(packets,main))
    emit(parts/"similar.jsonl",checks)
    bygroup=defaultdict(Counter)
    for x in audit:
        tg=bygroup[x["venue"],x["year"],x["track"]]
        tg[x["state"]]+=1
        tg["examined"]+=1
    fields=("examined","already_known","excluded","no_signal","notice","candidate")
    coverage=[dict(venue=v,year=y,track=t,**{field:c[field]for field in fields})for (v,y,t),c in sorted(bygroup.items())]
    write_csv(base/"coverage.csv",coverage)
    snap=obj(parts/"initial.json")
    blank_report=[]
    for v in sorted(set(ranking(folder).values())):
        if snap["venues"].get(v,{}).get("papers"):
            continue
        records=[p for p in blank if p["venue"]==v]
        blank_report.append(dict(venue=v,candidates=len(records),high=sum(x["confidence"]=="high"for x in records),prior_arxiv=sum(any("arxiv.org/"in u for u in x["pdfs"])for x in records),new_routes=sum(x["venue"]==v for x in updated),new_candidates=sum(x["venue"]==v for x in packets),new_arxiv=sum(x["venue"]==v and bool(x.get("arxiv"))for x in packets)))
    write_csv(base/"no_gallery.csv",blank_report)
    result=dict(snapshot=snap["index_sha256"],snapshot_papers=snap["catalogued"],scanned=len(audit),new=len(packets),confidence=dict(Counter(p["confidence"]for p in packets)),count=dict(Counter(p["venue"]for p in packets)),new_links=dict(Counter(urlsplit(p["pdfs"][0]).hostname if p["pdfs"]else"none"for p in packets)),early=sum(p["year"]==2027 for p in packets),existing_additions=len(updated),route_count=dict(Counter(x["venue"]for x in updated)),similar=len(checks),total_size=sum(x.stat().st_size for x in base.rglob("*")if x.is_file()))
    (base/"summary.json").write_text(json.dumps(result,indent=2,ensure_ascii=False)+"\n",encoding="utf8")
    print(result)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("metadata",type=Path)
    args=parser.parse_args()
    publish(args.metadata)

