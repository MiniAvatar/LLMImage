import re
from semantics import ANCHOR, SUPPORT, flat

STRONG=re.compile(r'\b(?:[\w-]*llms?|agents?|agentic|language models?|coding assistants?|rag|[a-z]+rag|nl.to.sql|text.to.sql|text2sql|chain.of.thought|vlms?|l[rmv]ms?|vision.language|multimodal (?:assistant|reason|models?)|tool (?:use|calling)|function calling|in.context learning|speculative decoding|prompt injection|jailbreak|instruction (?:tuning|following)|preference (?:optimization|tuning|alignment|learning)|alignment|post.training|dpo|rlhf|chatbot|foundation models?|long.context|kv.cache|reasoning|assistant|chat models?|lora|rotary position|natural language generation|seq2seq)\b',re.I)
SECONTEXT=re.compile(r'\b(?:applications? (?:such as|including|like)|such as|including|widely used (?:in|for)|support for|e\.g\.|recent (?:advances|progress)|unlike (?:standard|purely)|compared (?:to|with)|baselines?|optional|among (?:them|others)|off.the.shelf|such (?:systems|models))\b',re.I)
BACKDROP=re.compile(r'(?:vector (?:index|search|databases?)|nearest neighbor|anns\b|hnsw|hybrid search|approximate search|indexing|generative recommend|distributed training|similarity search|graph.based (?:search|index)|accelerator.{0,14}(?:vector|graph)|stochastic (?:bilevel|optimization)|multi.vector (?:retrieval|search)|search engines?|billion.scale|data.stream indexing)',re.I)
FEATURE=re.compile(r'\b(?:qwen\w*|llama\d*|gpt[-. ]?[345]\w*|chatgpt|gemma[ -]?\d|deepseek[\w.-]*|mistral.{0,4}7b|mixtral|llava\w*|claude[ -]?[23]|glm[-. ]?[345]\w*|8b[- ]instruct|[a-z]+-7b[- ]chat|instruction tuned|autoregressive decoding|in.context|prompting|reasoning tokens?|output tokens?|inference serving|chain.of.thought|alpacaeval|mmlu|lmsys|mt.bench)\b',re.I)
BACKGROUND=re.compile(r'\b(?:demonstrated (?:remarkable|impressive)|have (?:recently|become|demonstrated|gained|revolutionized|emerged|transformed|achieved)|recent advances|applications? of|as (?:a )?(?:baseline|judge)|such as|traditional|compared (?:with|to)|are (?:widely|increasingly|rapidly))\b',re.I)

def screen(record):
    p,a=record['paper'],record['audit']
    if a['basis'] in ('title','full_text') or STRONG.search(p['title']):return '',None
    abstract=flat(a['abstract'])
    caps=' '.join(g['caption'] for g in record['images'])
    labels=' '.join(g.get('labels','')[:350] for g in record['images'])
    ah=len(ANCHOR.findall(abstract))
    ah_after=len(ANCHOR.findall(abstract[400:]))
    body=len(ANCHOR.findall(caps))+len(FEATURE.findall(caps))
    specific=len(FEATURE.findall(labels))
    if body>=2 or ah_after>=3 or ah>=6:return '',None
    if ah_after>=1 and ah>=3 and not BACKDROP.search(p['title']):return '',None
    score=2*body+min(specific,4)+min(ah,4)+2*min(ah_after,2)
    if SUPPORT.search(p['title']):score+=2
    if BACKDROP.search(p['title']):score-=5
    if a['basis']=='introduction':score-=2
    lines=[s for s in re.split(r'(?<=[?.!])\s+',abstract) if ANCHOR.search(s)]
    if lines and all(BACKGROUND.search(s) or SECONTEXT.search(s) for s in lines):score-=3
    if score>=5:return '',None
    why=''
    if (score<0 and not body and not specific and (BACKDROP.search(p['title']) or lines and all(SECONTEXT.search(s) for s in lines))) or (not ah and not body and not specific and not SUPPORT.search(p['title'])):why='incidental'
    return why,[p['id'],score,p['venue'],p['year'],why or 'weak_evidence',p['title'],' '.join(lines)[:600],body,specific]
