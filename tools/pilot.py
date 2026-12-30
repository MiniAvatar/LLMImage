import argparse
import itertools
import sys
from pathlib import Path
from collections import Counter, defaultdict
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'src'))
from common import *

targets=re.compile(r'Chatbot Arena:|Eureka: Human|SORRY-Bench:|LatentRouter|AVI-Bench:|self-rag:|swe-agent:|agentbench:|longbench:|swe-bench:|raptor: recursive|quiet-star:|llm2vec:|toolllm:|videollama|llava-?next|mementos:|snapkv:|medusa: simple|^SuRe:|^DeLLMa:|On the Eligibility of LLMs|^IRCAN:|^PEEK:|^Sampling Is Not Curiosity|AutoAgents:',re.I)
relevant=re.compile(r'\b(large (?:multimodal |vision[- ]|vision[- ]and[- ])?language models?|m?llms?|llama|GPT-?[34]|ChatGPT|LLaVA|RLHF|retrieval.augmented generation|chain.of.thought|large multimodal models?)\b', re.I)
groups=defaultdict(list)
seen=set()
def add(r):
    title=r['title']
    if not (relevant.search(title) or targets.search(title)) or not r['pdf'] or 'time series' in title.lower():return
    pid=identifier(title)
    if pid in seen:return
    seen.add(pid)
    row={k:r.get(k,'') for k in ('title','year','venue','doi','forum','virtual','track','abstract')}
    pdfs=[r['pdf']]
    if 'openreview.net/forum?' in row['forum']:
        pdfs.append(row['forum'].replace('/forum?', '/pdf?'))
    if 'ijcai.org/' in r['pdf']:pdfs.insert(0,r['pdf'].replace('://ijcai.org/','://www.ijcai.org/'))
    row.update(id=pid,pdfs=list(dict.fromkeys(pdfs)),authors=r['authors'].split(', '),source=r['url'],record=r['source'])
    groups[r['venue'],r['year']].append(row)
base=Path(sys.argv[1])
for r in read(base/'mlfound/full.json').values():
    if not re.search(r'workshop|withdraw', r['track'],re.I):add(r)
for name,pat in [('AA','AAAI Technical Track'),('IJ','Main Track')]:
    for r in read(base/f'dm/{name}_listing.json'):
        if pat in r['track']:add(r)
for name in ('acl','cvpr'):
    for r in rows(base/f'dblp/conf_{name}.jsonl'):
        if not relevant.search(r['title']):continue
        if r['track']!='conf/'+name+'/'+str(r['year'])+('-1' if name=='acl' else ''):continue
        for url in r['ee']:
            if 'acl-long.' in url:
                url='https://aclanthology.org/'+url.rstrip('/').split('/')[-1]+'/'
                pdf=url[:-1]+'.pdf'
            elif 'openaccess.thecvf.com/content/CVPR' in url:
                pdf=url.replace('/html/','/papers/').replace('.html','.pdf')
            else:continue
            r.update(venue=name.upper(),pdf=pdf,url=url,source='https://dblp.org/rec/'+r['key'])
            add(r)
            break
topics='agent|tool use;retriev|RAG;vision|visual|multimodal|video|mllm;pre-?train|scaling law|corpus;align|preference|reinforcement|fine.tun;reason|math|thought|plann;long.context|long.range|kv.cache;efficien|decoding|compress|quantiz|prun;safe|risk|trust|hallucin|bias|privacy;interpret|represent|neuron|embedding;benchmark|evaluat|assess'.split(';')
batches=[]
for (venue,year),vals in groups.items():
    for r in vals:
        r['stratum']=next((k for k,t in enumerate(topics) if re.search(t,r['title'],re.I)),len(topics))
    selected=[x for x in vals if targets.search(x['title'])]
    used=Counter(x['stratum'] for x in selected)
    sample=sorted([x for x in vals if x not in selected],key=lambda x:(':' not in x['title'],x['id']))
    n={'ACL':10,'NeurIPS':11,'ICLR':11,'ICML':11,'IJCAI':5,'CVPR':5,'AAAI':5}[venue]
    while len(selected)<n and sample:
        item=min(sample,key=lambda x:used[x['stratum']])
        sample.remove(item)
        selected.append(item)
        used[item['stratum']]+=1
    batches.append(selected)
first=[x for group in itertools.zip_longest(*batches) for x in group if x]
write_rows(ROOT/'data/pilot.jsonl',first)
print(len(first),Counter((x['venue'],x['year']) for x in first))
print('\n'.join(f"{x['id']} {x['venue']} {x['year']} {x['title']}" for x in first[:36]))
