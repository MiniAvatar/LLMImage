import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from urllib.parse import urlsplit
from index_sources import obj,rows,norm,classify,write_csv,emit,root,out
from sources_scope05 import base,parts,index
from sources_scope05_fetch import manifests
from sources_routes04_pages import pages

def audit(folder):
    added=list(rows(base/"candidates.jsonl"))
    revised=list(rows(base/"existing_routes.jsonl"))
    papers=list(rows(index))
    known={norm(p["title"])for p in papers}
    doi={p["doi"].lower()for p in papers if p["doi"]}
    existing={u for p in papers for u in p["pdfs"]}
    new_titles=[norm(p["title"])for p in added]
    new_dois=[p["doi"].lower()for p in added if p["doi"]]
    urls=[u for p in added for u in p["pdfs"]]+[u for p in revised for u in p["added_pdfs"]]
    def repeats(items):
        return [k for k,n in Counter(items).items()if n>1]
    def report(values,prior):
        return dict(duplicates=repeats(values),known=sorted(set(values)&prior))
    detail=dict(baseline_sha256=hashlib.sha256(index.read_bytes()).hexdigest(),title=report(new_titles,known),doi=report(new_dois,doi),url=report(urls,existing),missing_fields=[p["title"]for p in added if not all(p[k]for k in ["title","source","authors","track","year","venue","confidence"])],unverified_routes=[p["title"]for p in revised if norm(p["title"])not in known])
    raw=obj(folder/"dm/IJ_listing.json")
    counts=[]
    for year in (2024,2025,2026):
        annual=[p for p in raw if p["year"]==year]
        research=[p for p in annual if not re.search("Demo|Sister|Journal|Doctoral|Early Career",p.get("track",""))]
        main=[p for p in research if p.get("track")=="Main Track"]
        missing=[p["title"]for p in research if classify(p["title"],p.get("abstract")or"")=="high"and norm(p["title"])not in known]
        counts.append(dict(venue="IJCAI",year=year,all_tracks=len(annual),main_track=len(main),included_tracks=len(research),indexed=sum(p["venue"]=="IJCAI"and p["year"]==year for p in papers),high_not_indexed=len(missing),evidence=f"https://www.ijcai.org/proceedings/{year}/"))
    write_csv(base/"ijcai.csv",counts)
    bad=[]
    for p in papers:
        if p["doi"].lower() in {"10.1109/lics65433.2025.00023","10.1016/j.ic.2025.105380"}:
            proof="https://ieeexplore.ieee.org/abstract/document/11186301/"if p["venue"]=="LICS"else "https://scholarsmine.mst.edu/comsci_facwork/2025/"
            reason="DPO is double-pushout rewriting in the theory of e-graphs"if p["venue"]=="LICS"else"Mobile agents with pebbles explore graph vertices"
            bad.append(dict(venue=p["venue"],year=p["year"],title=p["title"],doi=p["doi"],action="exclude",reason=reason,url="",evidence=proof))
        if p["doi"]=="10.1145/3696410.3714536":
            bad.append(dict(venue="WWW",year=2025,title=p["title"],doi=p["doi"],action="block_url",reason="The linked PDF is a different article, the author project lists only ACM",url="https://fi.ee.tsinghua.edu.cn/public/publications/bc3a5f86-f04a-11f0-b382-2aaffa21d846.pdf",evidence="https://github.com/tsinghua-fib-lab/UI-CoT"))
    write_csv(base/"corrections.csv",bad)
    held=[
        ("ICLR","Video Understanding at a Glance: What Remains at Two Tokens per Frame?",manifests["video"],"Author lists ICLR 2027, no independently dated 2026 manuscript in cache"),
        ("ICLR","Spurious Policy Shift: Do Not Be Too Conservative for Your Policy Optimization.",manifests["feng"]+"#paper-141","Unconfirmed language model relevance and publication date"),
        ("AAAI","COBIR: Adaptive Intervention-Mode Routing for Cost-Efficient Reasoning.",manifests["feng"]+"#paper-136","No dated author manuscript in cache"),
        ("KDD","MacroMind: Macro Placement via Multi-Agent Structural Reasoning.",manifests["feng"]+"#paper-134","Unconfirmed language model relevance and manuscript"),
        ("KDD","Agentic-GraphLLM: A Graph Learning Agent for Out-of-Distribution Generalized Drug–Target Interaction Prediction",pages["wang"],"Author lists KDD 2027, no dated author manuscript in cache"),
        ("KDD","AutonomousAgent: A Graph-Grounded Autonomous Multi-channel Reasoning Agent for Interpretable Open-World Drug Synergy Prediction",pages["wang"],"Author lists KDD 2027, no dated author manuscript in cache")
    ]
    write_csv(base/"pending_2027.csv",[dict(venue=v,year=2027,title=t,evidence=e,reason=note)for v,t,e,note in held])
    detail.update(prior=len(papers),prior_2027=sum(p["year"]==2027 for p in papers),new=len(added),new_routes=len(revised),links=len(urls),new_2027=sum(p["year"]==2027 for p in added),acl_by_year=dict(Counter(p["year"]for p in added if p["venue"]=="ACL")),non_acm=sum(any(urlsplit(u).hostname!="dl.acm.org"for u in p["pdfs"])for p in added),new_arxiv=sum(any("arxiv.org/"in u for u in p["pdfs"])for p in added),new_hosts=dict(Counter(urlsplit(u).hostname for u in urls)),corrections=len(bad))
    (base/"audit_summary.json").write_text(json.dumps(detail,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
    print(detail,counts)

if __name__=="__main__":
    arg=argparse.ArgumentParser()
    arg.add_argument("metadata",type=Path)
    audit(arg.parse_args().metadata)

