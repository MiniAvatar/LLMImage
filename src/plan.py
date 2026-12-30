import argparse
import math
from collections import Counter, defaultdict
from common import *
from semantics import ANCHOR, SUPPORT
from download import domain

PRIORITY = {'ACL','ICML','NeurIPS','ICLR','AAAI','IJCAI','KDD','WWW','SIGIR','TPAMI'}
FOCUS = re.compile(r'\b(?:tool (?:use|calling)|language agents?|multimodal (?:large |language)|reasoning (?:models?|agents?)|data curation|mixture of experts|agentic|speculative decoding|LLM serving|pre.train(?:ing|ed) (?:an?|large)|RLHF|self.rewarding|post.training|retrieval.augmented|prompt injection|preference (?:learning|optimization)|long.context|mechanistic interpretability|kv.cache|KV quantization|chain.of.thought)\b',re.I)
KNOWN = re.compile(r'^(?:AutoGen|Visual ChatGPT|GraphRAG|ToolBench|LongBench|Tree of Thoughts|Reflexion|KIVI|ColPali|AgentTuning|AutoGPT|TextGrad|DPO|SWE.Bench|WizardLM|LLM.int8|ORPO|SimPO|AlpacaEval|Qwen.VL|Gorilla|MiniGPT|FlashAttention|Mamba|LLaVA|Gemini|Video.LLaVA|LoRA\+|DoRA|RAFT|AgentBoard|Eagle|vLLM|AWQ|WildChat|Language Agent Tree Search|LLaMA.Factory|Direct Preference Optimization|RAGAS|Multimodal Chain|ViperGPT|LLM.Blender|Visual Instruction Tuning)\b',re.I)
def allowed(url):
    try:
        return domain(url)
    except ValueError:
        return ''

def plan(source,target):
    counts=Counter()
    links=Counter()
    queues=defaultdict(list)
    blocked={'openaccess.thecvf.com','openreview.net'}
    for row in rows(source):
        title=row['title']
        if re.search(r'time[- ]series|temporal forecasting',title,re.I):
            counts['domain_excluded']+=1
            continue
        y=row['year']
        if y not in (2024,2025,2026) and not (y==2027 and row.get('publication_year') in (2024,2025,2026) and row.get('evidence')):continue
        corp=row.get('abstract','')
        hits=ANCHOR.findall(corp)
        hit=ANCHOR.search(title)
        conf=row.get('confidence')
        tier=0 if hit or len(hits)>=2 or conf=='high' else 1 if hits or SUPPORT.search(title) or conf=='medium' else 2
        if not tier and not (hit or hits or SUPPORT.search(title)):tier=1
        if tier>0 and y==2027:tier=0
        pid=identifier(title)
        urls={}
        for url in row.get('pdfs') or []:
            host=allowed(url)
            if not host or host in blocked:continue
            if host=='ijcai.org':url=url.replace('https://ijcai.org/','https://www.ijcai.org/')
            urls.setdefault(host,url)
        if not urls:
            counts['no_route_'+str(tier)]+=1
            continue
        places=sorted(urls,key=lambda k: 2 if k=='dl.acm.org' else 1 if k=='arxiv.org' else 0)
        row.update(id=pid,pdfs=[urls[k] for k in places],tier=tier)
        venue=row['venue']
        supplemental=row.get('track','') in ('Short Papers','Short Research Papers','Short','Resource','Blue Sky Ideas')
        rank = (-int(y==2027), -int(bool(KNOWN.search(title))), -int(bool(FOCUS.search(title))), -int(supplemental),-int(bool(hit)), -int(len(hits)>=2),pid)
        queues[tier,venue,y,places[0]].append((rank,row))
        counts[tier]+=1
        links[places[0]]+=1
    ordered=[]
    for (tier,venue,y,host),items in queues.items():
        factor=1.8 if venue in PRIORITY else .8
        if host=='arxiv.org':
            if venue in ('SIGIR','KDD','WWW','TPAMI'):factor=8.5
            if venue=='NeurIPS' and y==2026:factor=7
            if venue in ('ICCV','CVPR','ACM MM'):factor=1.6
            if venue in ('AI','CAV','FM','FOCS','IEEE VIS','IJHCS','PLDI','POPL','PPoPP','Proc. IEEE','RTSS','TACO','TIT','TOCS','TOG','TPDS','VLDBJ','VR'):factor=4.2
        weight=factor*len(items)**.42
        for i,(rank,row) in enumerate(sorted(items)):
            order= -1 if y==2027 else (i+.05)/weight
            ordered.append(((tier,order,rank),row))
    write_rows(target,(r for _,r in sorted(ordered,key=lambda i:i[0])))
    print(len(ordered),dict(counts),dict(links),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--source',type=Path,default=ROOT/'data/sources/candidates.jsonl')
    p.add_argument('--dest',type=Path,default=ROOT/'data/work.jsonl')
    args=p.parse_args()
    plan(args.source,args.dest)
