import re
from vision import cleaned, MAIN, FORM_FOR

def expression(pattern):
    return re.compile(pattern,re.I).search

TREES=expression(r'causal (?:graph|structure)|\bdag\b|tree (?:structure|setting|expansion|example|representation|construction)|(?:reasoning|search|dependency|interaction|knowledge|decision|parse|causality) (?:trees?|graphs?)')
CHART=expression(r'\b(?:rates?|auc|perplexit\w*|recalls?|top.k|score[s]?|win[s]?|f1|accuracy|precision|success|diversity|fraction|pass rate|pass@|err(?:or)?s?|lengths?|effectiveness|effects? (?:on|of)|results?|percentag\w*|ratios?|improvement|robustness|quality|reduction|entropy|mse|logit[s]?|distances?|hits?|throughput|latency|memory cost|likelihood|coefficients?|loss|rewards?|metrics?|correlation[s]?|trends?|sparsity|average|evaluat\w*|impact of|distributions?|training steps?|wall.clock|speed.up|proportion|log (?:probability|odds)|efficiency|probability|deviation|scalab\w+|computation time|capacity|attacks? success|reciprocal rank|contamination|execution time|query time|token costs?|normalized|similarit(?:y|ies))\b|%|\bvs\.|\$\/|GB\/s|\(ms\)|\(sec\)|\(s\)|\(gb\)|\(tokens\)')
ABSCISSA=expression(r'number of (?:documents|layers|training|examples|shots|tokens|demonstrations|nodes|steps|samples|iterations|epochs|heads|queries)|varying (?:the |numbers?|levels|values)|(?:increases?|decreases?|grows?|reduces?) (?:as|when|with)|variation of|different (?:lengths|numbers|sizes|values|thresholds|layers)|across (?:time|steps|epochs|layers|iterations)|temperature|model size|layer (?:index|number|id)|batch size|input length|context length|sequence length|time step|training step|wall.time|\brounds?\b|\bepochs?\b|\biter(?:ation)?s?\b|training (?:time|steps|iterations)|steps of training|log.scale|(?:performance|accuracy) vs|learning rate|log \(?tokens|(?:^| · )(?:steps|step|time|layers?|positions?|tokens|budget|examples|shots)(?: · |$)')
METRIC=expression(r'(?:quantitative|experimental) (?:analysis|comparison|study|evaluation)|performance|generation quality|accuracy|win rate|pass@|scores?|hit rate|recall|average (?:reward|performance|score)|\b(?:mmlu|f1|rouge|bleu|mt.bench|humaneval|truthfulqa|alpacaeval|gsm8k|hellaswag|auc|harmbench|accuracy|acc|asr|ndcg|map@|hit@|success rate|attack rate|bias|faithfulness)\b')
COST=expression(r'computational (?:savings|overhead|efficiency|complexity)|cache hit|memory (?:cost|consumption|usage|saving|footprint)|run(?:ning)? time|inference speed|throughput|cost breakdown|speed.?up|time breakdown|latency|efficiency|token usage|decoding speed|tokens? (?:per|\/) (?:second|sec)|time to first token|\bttft\b')
BAR=expression(r'(?:bar|column) (?:plot|graph|chart)|each (?:colored )?bar |striped bars?|stacked bars?|colored bars?|horizontal bars?|\bbars? (?:show|indicate|represent|correspond|are|denote)')
CURVE=expression(r'\b(?:line chart|line plot|curves?|trend lines?|time evolution|training dynamics|scaling behavior|dashed line|solid line|as a function of|(?:error|confidence) bands?)\b')
DIST=expression(r'distributions?|proportions?|percentages? of|frequency of|histogram|box.plots?|violin plots?|density (?:estimat|curv)|\bcdf\b|\bpdf of\b|count of|statistics? (?:of|for)|breakdown of|token frequencies')
TABLE=expression(r'correlation (?:map|heat|matri)|heat.?map|matrix (?:of|for|visual)|similarity (?:maps?|between|of|matrix)|needle.in.a.haystack|confusion matri|transfer matri|score matri|pairwise (?:similarit|distance)|affinity matri')
MAP=expression(r'(?:visualiz\w*|illustrat\w*|comparison|distribution\w*|example) (?:of )?(?:the )?(?:image|word|token)?[- ]?(?:level )?(?:cross.|self.)?attention|attention (?:plots?|matrices|weights?|maps?|values?|heat|distributions?|patterns?|scores?)|token attribution|attention to (?:different|visual|image|context)|salienc[ye]')
PROJECTION=expression(r'\b(?:t[ \-]?sne|umap|pca|principal component|2d projection|cluster plot|representations? in (?:a |the )?(?:latent|feature|embedding)|embedding (?:distribution|visualization|space)|latent space|low.dimensional projection|activation (?:distribution|pattern|space))\b')
DOTS=expression(r'scatter (?:plot|diagram)|scatterplot|each (?:point|dot) (?:shows|represents|denotes|reflects|indicates|is|corresponds)')
PROMPT=expression(r'prompt(?:ing)? (?:structure|design|patterns?|templates?|examples?|for |used|to |of |that)|\b(?:prompts|instructions?|system prompt|dialogue|conversations?|task descriptions?|few.shot examples?) (?:of|for|used|in|to|from|that|with|and)|(?:an? |the )?(?:prompt|task|code) template|template (?:for|of|showing|used)|\b(?:user|assistant|system|question|answer|instruction|message|response|human|prompt|task|chatgpt|input|output)\s*[:：]|you are (?:a|an|to)\b|your task is|you will be given|\bsystem message\b')
EXAMPLE=expression(r'case[s]? (?:from|of|study|analys|in|for)|examples? (?:of|for|in|from|with|on|generated|illustrat|show|by|compar)|\b(?:example|examples|demo|showcase|sample|samples|responses?|answers?)\b|qualitative (?:results?|analys\w*|comparison)|failure modes?|user (?:interface|study)|real.world (?:case|scenario)|sample outputs?')
VISUAL=expression(r'visual understanding|\b(?:images?|videos?|photos?|pixels?|frames?|3D objects?|captioning|vqa|visual outputs?)\b|visual (?:reasoning|generation|results?)|scene generation|text.to.image|segmentation masks?|diagram generation')
MODEL=expression(r'(?:^|\b)(?:design|structure|internals|details|layout|scheme|components?|mechanism|implementation) (?:of|for) (?:the |our |a )?.{0,60}(?:module|network|architecture|block|layers?|model|attention|encoder|decoder|quantizer)|\b(?:encoder|decoder|router|transformer) (?:layer|block|design)\b|network structure|encoder.decoder')
FLOW=expression(r'(?:pipeline|procedure|workflow|end.to.end|schematic|overview|framework|data flow|work flow|architecture|training process|interaction process|construction process|algorithm of|(?:generation|training|inference) (?:phase|steps?|stage|procedure|scheme)|flowchart|execution path|method (?:design|overview)|(?:diagram|scheme|illustration) of (?:our|the proposed)|how (?:our|the proposed)|(?:overall|detailed) (?:design|structure|process)|(?:data|training|inference) (?:flow|construction|loop))')
CONCEPT=expression(r'concept|comparison of (?:different|traditional|conventional|our|existing|previous)|(?:diagram|illustration|idea|intuition|paradigm|difference|demonstration|structure|illustrating|sketch|outline|overview|strategy|taxonomy|design|schematic|motivation|scenario|scheme|principle|mechanism|architecture|process|framework|insight|concept|explanation|visualization of)\b')
ABLATION=expression(r'\bablation|(?:effects?|impact|influence|sensitivity) (?:of|on|to) (?:hyper|different|the number|changing|varying|remov|the value|using|each|varying)|impact of .* (?:size|length|number|threshold)')
AGENT=expression(r'multi.agent|(?:LLM|language|conversational|web|GUI|code|tool) agents?|agent (?:system|loop|collaboration|architecture|interaction|workflow)|function.call|tool invocation|agentic (?:workflow|framework|process)')
TRAIN=expression(r'instruction tuning|training (?:strategy|stage|pipeline|framework|phase|process|method|algorithm|procedure|workflow|steps?)|optimization process|training and inference|\.?fine.tuning (?:method|overview|stage|procedure|framework|process)|training data (?:generation|synthesis|construction)')
DIFF=expression(r'\b(?:illustration|overview|comparison|summary|analysis|performance|table) of .{0,45}(?:results?|metrics?|characters?|datasets?|statistics|evaluations?|scores?|leaderboards?|model performance|experiments?)\b|overview of (?:proprietary|open.source)|distribution of |(?:taxonomy|distributions?|statistics|experimental results?|user study|evaluation results?|scores?|evaluation of|summary of results|benchmark results?|(?:number|fraction|percentage|percentage change) of|performance on|win rate|impact of|ablation|effect of|frequency of|average (?:ratio|time|cost)|speed.up|confusion matrix|throughput|latency|error rates?)\b')
FLOWKEY=expression(r'pipeline|procedur|workflow|framework')
ANTIMAIN=expression(r'^(?:the |an |a |graphical )?(?:overview|illustration|comparison) of (?:the |our |all )?(?:proprietary|(?:different |recent |existing |baseline )?(?:models?|llms?|benchmarks?) (?:on|in|across)|(?:[\w-]+ )?(?:statistics|distribution|results|scores|performance|leaderboard|categories|corpus))|^(?:the |an |a )?(?:performance|accuracy|win.rates?|success rates?|results?|statistics|comparison of results|cost breakdown|throughput|latency|distribution|radar plot|scatter plot|bar plot|ablation|speed.?up|impact of|effect of)\b')
SCALE=expression(r'\bauc\b|\b(?:fpr|tpr|roc|x.axis|y.axis|epoch|time step|trajectories|over time|layer index|layer id|training steps|during training|along training|across layers)\b')
MATRIX=expression(r'\b(?:f1|scores?|accuracy|similarity|recall|error rate|success rate)\b.*\b(?:across|by|for|over|of|between)\b')
def classify(g,p,features):
    kind,form=g['kind'],g['form']
    main=bool(g.get('main'))
    cap=cleaned(g['caption'])
    head=cap[:220]
    lead=cap[:135]
    labels=g.get('labels','')
    text=head+' · '+labels
    viz=g['visual']
    bars=features.get('bars',0)
    area,flats=features.get('area',[0,0])
    thin=features.get('thin',0)
    block=bool(MODEL(lead))
    default=kind in ('analysis','evaluation','concept','distribution','curves','case')
    chart=bool(CHART(text) or ABSCISSA(labels) or kind in ('cost','bars','curves','ablation','evaluation','distribution'))
    curve=bool(CURVE(head) or (ABSCISSA(text) or SCALE(text)) and thin>55 and viz['color']<.27 and viz['ink']<.4)
    bar=bool(BAR(head) or bars>=13 and flats>48 and area>=3 or bars>=33 and area>=6 and chart)
    prompt=bool(PROMPT(text))
    photo=area>18 and flats<44
    if main and not block and not TRAIN(lead) and not FLOWKEY(lead) and (ANTIMAIN(lead) or kind=='pipeline' and (bar and (bars>45 or METRIC(lead)) or CURVE(lead) or TABLE(lead) or PROJECTION(lead)) and not AGENT(lead)):
        kind,form,main='analysis','plot',False
        default=True
    if main:
        if AGENT(lead) and kind=='pipeline':kind='interaction'
        if TRAIN(lead) and kind=='pipeline':kind='training'
        if block and kind=='pipeline':kind,form='model','block'
        if TREES(lead):form='tree'
        return kind,form,True
    if MAP(head) and not FLOW(lead) and not block:
        kind,form='attention','grid' if not curve else 'line'
    elif PROJECTION(head) and not (FLOW(lead) or block):
        kind,form='embedding','dots'
    elif (TABLE(head) or MATRIX(lead) and area>42 and thin<16) and not block:
        kind,form='matrix','grid'
    elif re.search(r'\b(?:radar|spider) (?:chart|graph|plot)',head,re.I):
        kind,form='radar','radial'
    elif TREES(lead) and not METRIC(lead):
        kind,form='trace' if 'reason' in p['tasks'] else 'concept','tree'
    elif (FLOW(lead) or block) and not DIFF(lead[:80]) and not CHART(lead[:32]) and kind in ('analysis','concept','pipeline','model','interaction','training') and not (bar and chart):
        kind='model' if block else 'training' if TRAIN(lead) else 'interaction' if AGENT(lead) else 'pipeline'
        form=FORM_FOR[kind]
    elif default and (VISUAL(lead) and (EXAMPLE(lead) or photo and not METRIC(lead) or not chart) or photo and not chart):
        kind,form='generation','images'
    elif default and (prompt or 'prompts' in lead.lower()) and len(labels)>130 and not CHART(lead[:50]) or kind=='analysis' and PROMPT(lead) and not METRIC(lead):
        kind,form='prompt','dialog'
    elif default and EXAMPLE(lead) and not METRIC(lead):
        kind,form='case','panels'
    elif chart or kind=='analysis' and bar:
        if kind in ('analysis','evaluation','distribution','cost','ablation','bars','curves'):
            if ABLATION(lead):kind='ablation'
            elif COST(lead):kind='cost'
            elif DIST(lead):kind='distribution'
            elif kind=='analysis':
                if bar:kind='bars'
                elif curve:kind='curves'
                elif METRIC(text):kind='evaluation'
                elif CHART(head) and viz['color']<.25:kind='evaluation'
            if DOTS(head):form='dots'
            elif bar:form='bar'
            elif curve:form='line'
            elif form=='plot' and kind=='distribution':form='distribution'
    if kind=='analysis':
        if form=='dots':kind='embedding' if PROJECTION(head) else 'evaluation'
        elif prompt:kind,form='prompt','dialog'
        elif CONCEPT(head) or g['number'] in ('1','2') and not chart:kind,form='concept','diagram'
        elif EXAMPLE(head) or len(labels)>300 and not chart:kind,form='case','panels'
    if kind in ('ablation','evaluation','cost','analysis','distribution','curves','bars') and form=='plot':
        if re.search(r'\([a-c]\)|\b(?:left|top) (?:plot|panel)|\b(?:left|top):',cap,re.I):form='panels'
        elif DOTS(head):form='dots'
    return kind,form,False
