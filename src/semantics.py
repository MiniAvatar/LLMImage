import re
import math
import unicodedata
from collections import Counter
from common import normalize

TASKS = {
    'pretrain':'预训练与数据', 'architecture':'模型架构', 'align':'偏好对齐', 'post':'后训练与微调',
    'reason':'推理与规划', 'rag':'检索增强', 'agent':'智能体', 'tool':'工具调用',
    'context':'长上下文与记忆', 'multi':'多模态大模型', 'compress':'模型压缩', 'infer':'推理加速',
    'eval':'评测与基准', 'safety':'安全与可信', 'interpret':'可解释性', 'code':'代码生成',
    'language':'语言理解与生成', 'knowledge':'知识编辑与遗忘', 'response':'提示与上下文学习',
    'applications':'领域应用'
}
WORDS = {
    'pretrain':r'pre[ -]?train(?:ing)?\b|training (?:corpus|data|mixture)|scaling law|data (?:curation|mixing|filtering|selection|synthesis|contamination|quality|attribution)|synthetic (?:training )?data|data-centric|data recipe|tokeniz(?:ation|er)|language model training|continual training|train(?:ing)? (?:llms?|language models?) (?:from scratch|at scale)',
    'architecture':r'mixture.of.experts?|expert routing|(?:sparse|linear|multi.head|grouped.query|differential|latent|local|sliding.window|self).attention|\bmoe\b|state.space (?:model|layer)|\bmamba\b|architectur(?:e|al)|(?:language )?model design|diffusion (?:language model|llm)|transformer (?:variant|layer|block)',
    'align':r'align(?:ment|ing|ed)?\b|preference (?:data|learning|model|align|optim|pair)|reward (?:model|hack|learning)|\b(?:dpo|kto|rlhf|rlaif)\b|human feedback|human values',
    'post':r'post.training|posttraining|instruction (?:tun|follow|data)|fine[ -]?tun|supervised tun|\bsft\b|parameter.efficient|\b(?:lora|peft|grpo|ppo|rlvr)\b|reinforcement learning|adapter tuning|model merg|continua(?:l|lly) learn|test.time (?:training|adaptation)|self.improve',
    'reason':r'reasoning|reasoner|planning|chain.of.thought|\bcot\b|tree.of.thought|self.consisten|test.time (?:scal|compute)|mathematical (?:ability|problem|proof)|math (?:problem|olympiad)|thought (?:process|trace)|theorem prov|logic(?:al)? (?:puzzle|deduct)',
    'rag':r'retrieval.augmented|\b(?:rag|graphrag|self.rag|lightRAG|kg.rag)\b|retriev(?:al|er|ing)|document ranking|passage ranking|rerank|re-ranking|information retrieval|dense passage|search.engine|open.domain (?:question|qa)',
    'agent':r'\b(?:\w*agent(?:s|ic)?|agentbench|webshop|osworld|webarena|autogpt|autogen)\b|web navigat|computer use|gui (?:navigation|grounding)|agent.based|environment interaction|autonomous (?:web|language|system)',
    'tool':r'tool (?:use|usage|using|call|learning|integrat|augmen|retriev|invocation|selection|utili)|function.call|tool.llm|\btool(?:llm|bench|former)\b|api (?:use|call|retriev|recommend)|model context protocol|mcp.agent|mcp server|external tools?',
    'context':r'long.(?:context|sequence|document|input|text|range|form|horizon)|context (?:length|extension|window|compression|scaling)|(?:external|episodic|persistent|agent|long.term|conversational) memor|lost in the middle|needle.in.a.haystack|longbench|position interpolation|extending.*context',
    'multi':r'(?:multi.modal|multimodal|vision.language|video.language|image.language|language.vision|visual.language|visual question|visual instruc|vision.llm|large vision|audio.language|speech.language|speech.llm|audio.llm|video.llm|visual reason|visual chain|visual understand|visual tokens?)|\b(?:[mov]+llms?|lmm[s]?|lv[lm]+s?|vlms?|llava\w*|qwen.vl|gpt.4v|videollama|blip.2|flamingo|omni.llms?)\b|text.to.image|image caption',
    'compress':r'quantiz|quantis|low.bit|compression|compressing|compact (?:model|llm)|prun(?:e|ing|ed)|sparsif|distill|tinyllm|\b(?:int[248]|fp[48]|gptq|awq|w4a16)\b|weight sharing|binariz',
    'infer':r'inference (?:speed|acceleration|efficien|latency|optimization|cost|serving)|accelerat|fast(?:er)? (?:llm|language model|decoding|generation|inference)|efficien\w* (?:llm|inference|generation|decoding|serving)|llm serving|serving llm|\bkv.cache|key.value cach|speculative|decoding|early.exit|prefill|llm inference|high.throughput|latency|parallel generation|token skipping|token merging|flashattention',
    'eval':r'benchmark|\b\w*bench(?:es)?\b|evaluat(?:ing|ion|e)|assessment|leaderboard|as.a.judge|judges?\b|measuring|(?<!retri)evals?\b|test suite|metric design|large.scale study|probing (?:the|large)|diagnos(?:ing|tic)|\barena\b',
    'safety':r'safety|safe (?:align|llm|generation|response)|safeguard|trustworth|reliability|hallucinat|robustness|toxicity|toxic (?:output|response)|harmful|refusal|fact.check|factuality|truthful|misinformation|bias(?:es|ed)?\b|fairness|jailbreak|red.team|privacy|private data|membership inference|prompt injection|backdoor|adversarial|\battack|detecting (?:ai|llm|machine)|watermark|ethic|security|guardrail|copyright|uncertainty|calibration',
    'interpret':r'interpret(?:ab|ing)|explainab|explanation|mechanistic|dissect|neuron|circuit|attribution|probing|latent space|representation (?:space|geometry|analysis|engineering|learning)|internal representation|hidden state|sparse autoencoder|attention (?:pattern|map|analysis|head)|activation (?:patching|steering|space)|logit lens|causal trac|memorization|understanding (?:llms?|large language)',
    'code':r'code (?:generation|completion|repair|models?|llm|intelligence|editing|reasoning|review|translation|summarization|synthesis|agent|search)|generating code|program (?:repair|synthesis|generation)|programming|software engineering|software development|software testing|automated .*repair|bug (?:fix|detect)|swe.bench|repo.bench|codellama|codegen|text.to.sql|sql generation',
    'language':r'multilingual|translation|summari[sz]|question answering|\bqa\b|open.ended generation|text generation|language generation|information extraction|text classification|dialog(?:ue)?|chatbot|sentiment|machine reading|low.resource|writing|conversation|cross.lingual|named entity|linguistic|language understanding|text simplification|paraphras|relation extraction|controlled generation|event extraction|grammatical',
    'knowledge':r'knowledge edit|model edit|unlearn|forgetting|knowledge updat|parametric knowledge|factual knowledge|memory edit|knowledge (?:erasure|locali[sz]|neurons?|injection|conflict|boundary)|editing (?:llms?|language models?)',
    'response':r'prompt(?:ing|s)?\b|in.context learning|\bicl\b|few.shot|zero.shot|demonstration selection|contextual learning|chain.of.examples',
    'applications':r'healthcare|clinical|medical|medicin|patient|diagnos[ie]s|financ|legal|lawyer|robot|embodied|e.commerce|recommen|personaliz|personalisation|social (?:science|network|media)|education|teaching|scientific|science|biology|chemistry|molecule|materials discovery|graph learning|graph neural|database|autonomous driving|transportation|psycholog|economics|industrial|drug discovery|user modeling|game playing|geographical|music'
}
WORDS['multi']+=r'|\b(?:[a-z]*mllms?|vlms?|vllms?|lvm[s]?|image diffusion|3d (?:modeling|generation)|text.to.(?:svg|video|3d|audio|speech|motion)|vector graphics|long videos?|image understanding|video understanding|gui agents?|video question answering|document understanding|visual perception|visual grounding|ocr|visual agent|spoken language|large audio|audio understanding|multisensory|text.image pairs?)\b'
WORDS['tool']+=r'|\b(?:agent.computer interface|computer.use agent|toolbox|api invocation|mcp.bench|api.bench|tool augmented|tool learning|tools? for (?:llms?|language models?)|tool.using|tool agents?|tool calling|using external tools?)\b'
WORDS['reason']+=r'|\b(?:plan.execute|self.reward(?:ing)?|decision.making|solve math|math reasoning|reason and|mathematical (?:reasoning|solutions?)|automatic theorem proving)\b'
WORDS['context']+=r'|\b(?:long.term|context extended|rotary position|agent memory|persistent context|memorizing transformer|multi.session|long videos?)\b'
WORDS['code']+=r'|\b(?:code.llms?|code editing|code repair|text.to.svg|code translation|code understanding|issue resolving|software agents?|code completion|program synthesis|coding assistant|code models?|text.to.code|code repository)\b'
WORDS['agent']+=r'|\b(?:mcp.agentbench|webarena|swe.agent|gui grounding|web.agent|browser.use|computer.use|embodied task|agentbench|tool learning|tool planning)\b'
WORDS['rag']+=r'|\b(?:retrieval systems?|retrieval pipeline|search engine|tree.organized retrieval|knowledge.graph reasoning|knowledge.graph.augmented|retrieving evidence|(?:x|hyp|kg|med|tab|multi|agent|video|long|graph|adaptive|mini|light|hyper|vis|deep|simple)rag\b)'
WORDS['applications']+=r'|\b(?:bio.sequences?|genomic|chemistry|math education|tutoring|automated data science|information systems|drug design|scientific discovery|financial|smart contracts?|law and|social simulation)\b'
WORDS['architecture']+=r'|rotary position|position embeddings|multi.token prediction|hybrid attention|test.time memory'
WORDS['safety']+=r'|\baccess control\b|model theft|refusals?|safety alignment|defen[sc]e|risks? of|safety policies'
PATTERNS={k:re.compile(v,re.I) for k,v in WORDS.items()}
ANCHOR = re.compile(r'\b(?:[moav]*llms?|l[lvm]ms?|large (?:multi.modal |multimodal |vision[- ]|vision.and.language |audio[- ]|pre.?trained |code |reasoning )?(?:language|multimodal|reasoning|vision.language|generative) models?|(?:multi.modal|multimodal|vision.language|vision.and.language|large.scale|autoregressive|generative|foundation|instruction.tuned|decoder.only|code|reasoning|diffusion) language models?|ChatGPT|GPT[- ]?[34](?:o|\.5)?|GPT[- ]?5|LLaMA[- ]?\d*|LLaVA\w*|Qwen\w*|DeepSeek\w*|Gemini [12]|Claude [23]|mixtral|pal[mM] 2|Mistral.7B|InstructGPT|RLHF|chain.of.thought|retrieval.augmented generation|language model agents?|instruction.tuned models?|swe.bench|llm.as.a.judge|language agents?)\b',re.I)
SUPPORT = re.compile(r'language model|autoregressive|text generation|generative ai|tool (?:use|call)|dialogue agent|chatbot|in.context learning|chain.of.thought|vision.language model|prompting|model align|instruction tuning|preference optim|prompt injection|llama|gpt4|huggingface|\b[0-9]{1,3}b(?:\b|[-_])',re.I)
def flat(t):
    return re.sub(r'\s+',' ',unicodedata.normalize('NFKC',t or '').replace('\u00ad','')).strip()

def display_title(value):
    value=re.sub(r'(?<=\w):(?=[A-Z])',': ',re.sub(r'\s+:(?=\s)',':',value))
    name,sep,body=value.partition(':')
    spelling={'E rror LLM':'ErrorLLM','UIC opilot':'UICopilot','L umos':'Lumos','Med-R 2':'Med-R2','SC- Tune':'SC-Tune'}
    if name in spelling:value=spelling[name]+sep+body
    if name=='GPT4Video':value=value.replace('lnstruction-Followed','Instruction-Followed')
    if name=='From Memorization to Creation':value=value.replace('LLM?Generated','LLM-Generated')
    if value.startswith('Junk DNA Hypothesis:'):
        value=value.replace(r'$\textitIrreversibly$','Irreversibly').replace(r'$\textitMonotonically$','Monotonically').replace('“Difficult"','“Difficult”')
    if '\\' not in value and '$' not in value:return value
    symbols={r'\infty':'∞',r'\gamma':'γ',r'\beta':'β',r'\alpha':'α',r'\delta':'δ',r'\lambda':'λ',r'\sigma':'σ',r'\pi':'π',r'\epsilon':'ε',r'\sharp':'♯',r'\times':'×',r'\&':'&'}
    def decode(m):
        part=m[1]
        for name,letter in symbols.items():part=part.replace(name,letter)
        part=re.sub(r'\\(?:mathcal|mathsf|textit|textsc|textbf|texttt|mathrm|mathbf|mathbb|text)\{([^{}]+)\}',r'\1',part)
        part=re.sub(r'\\texttt(?=[A-Z])','',part)
        part=re.sub(r'\\mathcal(?=[A-Z])','',part)
        part=re.sub(r'\^\{?([0-9])\}?',lambda n:'⁰¹²³⁴⁵⁶⁷⁸⁹'[int(n[1])],part)
        part=re.sub(r'_\{?([0-9])\}?',lambda n:'₀₁₂₃₄₅₆₇₈₉'[int(n[1])],part)
        return part if not re.search(r'[\\{}^_]',part) else m[0]
    return re.sub(r'\$([^$]+)\$',decode,value).replace(r'\inftyBench','∞Bench').replace(r'\Delta','Δ')

def relevant(title, abstract, lead):
    title,abstract,lead=map(flat,(title,abstract,lead))
    head=ANCHOR.findall(title)
    abs_hits=ANCHOR.findall(abstract)
    intro=ANCHOR.findall(lead)
    if head:
        return 'title',head[0]
    if abs_hits and (len(abs_hits)>=2 or ANCHOR.search(abstract[:500]) or SUPPORT.search(title)):
        return 'abstract',abs_hits[0]
    if len(intro)>=3 and re.search(r'\b(?:web|computer.use|software|GUI|browser|conversational|autonomous|coding|tool.using) agents?\b',title,re.I):
        return 'introduction',intro[0]
    if (len(intro)>=3 and (SUPPORT.search(title+' '+abstract) or len(intro)>=6)) or (SUPPORT.search(title) and len(intro)>=2):
        return 'introduction',intro[0]
    return 'review', ''

def tasks(title, abstract):
    scores={}
    weak={}
    title=flat(title)
    abstract=flat(abstract)
    document=title+' '+abstract
    serving=re.compile(r'\b(?:vLLM|vllm)s?\b')
    multilingual=re.search(r'\bmulti[- ]?lingual (?:large language models?|LLMs?)\b',document,re.I)
    for k,pattern in PATTERNS.items():
        subject,summary=title,abstract
        if k=='multi':
            subject,summary=serving.sub('',subject),serving.sub('',summary)
            if multilingual:
                subject,summary=(re.sub(r'\bmllms?\b','',v,flags=re.I) for v in (subject,summary))
        heads=len(pattern.findall(subject))
        intro=len(pattern.findall(summary[:550]))
        rest=len(pattern.findall(summary[550:]))
        score=10*min(2,heads)+min(4,intro)*2.6+min(3,rest)*1.6
        if k=='eval' and not heads and not re.search(r'(?:introduc|construct|creat|propos|present|releas|build|develop)\w* .{0,58}(?:benchmark|evaluation (?:platform|suite|framework|protocol|dataset|method|methodology))|\b(?:our|a new|a novel|the first) benchmark',abstract,re.I):
            score=0
        if k=='align' and not re.search(r'(?:preference|human (?:value|feedback|intent)|instruction.follow|\bdpo\b|rlhf|rlaif|reward (?:model|learning)|alignment (?:learning|tax|tuning|training)|safety alignment|model alignment|align(?:ing|ment of) (?:large )?(?:llm|language model))',document,re.I):
            if not heads or re.search(r'(?:cross.modal|feature|modalit\w+|vision.language|visual|token.image|spatial) align',document,re.I):score=0
        if k=='interpret' and not heads and not re.search(r'(?:interpretability|explainability|mechanistic|neurons?|circuits?|attribution|probing|activation|hidden states?|embedding space|attention (?:patterns?|maps?|heads?)|representation (?:geometry|space|engineering))',document,re.I):
            score=0
        if k=='post' and re.search(r'post.training quanti',title,re.I) and not re.search(r'(?:fine.tuning|post.training (?!quanti)|training stage|sft|reinforcement learning)',title,re.I):
            score=0
        if k=='agent' and not heads and re.search(r'\b(?:biological|chemical|re)agents?\b',document,re.I):
            score=0
        if k=='applications' and not heads:
            score-=1.8
        if k=='language' and not heads:
            score-=1.2
        if not heads and score>0:weak[k]=1.0
        if heads and score>0 or score>=4:
            scores[k]=score
    if not scores:scores=weak
    return sorted(scores,key=lambda k:-scores[k])[:4] or ['language']

def alias(title):
    lead=re.split(r'[:：]|\s[–—]\s',title)[0].strip()
    if lead!=title and 2<=len(lead)<=33 and lead.lower() not in ('position','position paper','survey','a survey','benchmark','a position paper','analysis','dataset'):
        return lead
    return title

def identity_score(title,page):
    name=normalize(title)
    text=normalize(page[:1600])
    if not name:return 0
    if name in text:return 1
    if len(name)<14:return 0
    from difflib import SequenceMatcher
    chunks=SequenceMatcher(None,name,text,autojunk=False).get_matching_blocks()
    return round(sum(x.size for x in chunks if x.size>=3)/len(name),3)
