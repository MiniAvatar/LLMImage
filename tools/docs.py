import csv
import gzip
import html
import json
import shutil
from pathlib import Path
from datetime import datetime,timezone
from collections import Counter

ROOT=Path(__file__).resolve().parents[1]
DATA=ROOT/'catalog'
DOCS=ROOT/'docs'
TARGETS=[
    ('L1f404d1d82','L1f404d1d82-F2','lcr-rag','方法主图','Method overview','ACL 2026 · Fig. 2'),
    ('L0695226e5d','talk-L0695226e5d-poster','chat2svg','Poster','Poster','CVPR 2025'),
    ('L00e58836cf','talk-L00e58836cf-slides','listqa','PPT','Slides','NeurIPS 2026 · p. 6'),
    ('L2a87d49418','L2a87d49418-F4','beaconkv','表征可视化','Representation analysis','ICML 2026 · Fig. 4')
]
def read(path):return json.loads(path.read_bytes())
def write(path,content):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(content.rstrip()+'\n',encoding='utf-8',newline='\n')

def examples():
    dest=DOCS/'previews'
    dest.mkdir(parents=True,exist_ok=True)
    wanted={r[0] for r in TARGETS}
    papers={}
    with gzip.open(DATA/'catalog.jsonl.gz','rt',encoding='utf8') as src:
        for line in src:
            if not any(pid in line for pid in wanted):continue
            d=json.loads(line)
            papers[d['p']['id']]=d
    showcase=[]
    for pid,key,slug,zh,en,venue in TARGETS:
        doc=papers[pid]
        paper=doc['p']
        if key.startswith('talk-'):
            t=next(t for t in doc['talks'] if t['id']==key)
            page=6 if t['kind']=='slides' else 1
            path=ROOT/t['pages'][page-1]['src']
            link=t['url']+'#page='+str(page) if page>1 else t['evidence']
        else:
            g=next(g for g in doc['figs'] if g['id']==key)
            if slug=='lcr-rag' and not g['main']:raise ValueError(key)
            path=ROOT/'media/papers'/pid[1:3]/pid/(key+'.webp')
            link=paper['source']
        dst=dest/(slug+'.webp')
        if not dst.exists() or dst.read_bytes()!=path.read_bytes():shutil.copyfile(path,dst)
        showcase.append((paper['alias'],zh,en,venue,'docs/previews/'+dst.name,html.escape(link,quote=True)))
    return showcase

def table(items,english):
    result=['<table>']
    for start in (0,2):
        pictures=[]
        labels=[]
        for name,zh,en,venue,img,url in items[start:start+2]:
            label=en if english else zh
            pictures.append(f'    <td width="50%" align="center" valign="middle"><a href="{url}"><img src="{img}" width="100%" alt="{name} · {label} · {venue}"></a></td>')
            labels.append(f'    <td align="center"><strong>{label}</strong> · <a href="{url}">{name}</a><br><sub>{venue}</sub></td>')
        for row in (pictures,labels):result+=['  <tr>',*row,'  </tr>']
    return '\n'.join([*result,'</table>'])

def readmes(a,items):
    s=a['stats']
    brand='<img src="web/logo.svg" width="40" height="40" align="absmiddle" alt=""> LLMImage'
    online='https://llmimage.miniavatar.top/'
    origin='[MiniAvatar/TSImage](https://github.com/MiniAvatar/TSImage/tree/80cd253)'
    write(ROOT/'README.md',f"""<div align="center">

# {brand}

**大语言模型论文图库**

**[在线浏览图库]({online})** · [下载离线版](https://github.com/MiniAvatar/LLMImage/releases/latest) · [English](README.en.md) · [收录范围](docs/coverage.md) · [论文清单](catalog/papers.csv) · [构建与发布](docs/publishing.md)

</div>

从 {s['papers']:,} 篇论文里找画法。图库收录 {s['figures']:,} 张插图，其中 {s['methods']:,} 张方法主图，另有 {s['posters']:,} 张 Poster 和 {s['slides']:,} 份 PPT。首页精选 {s['picks']} 张，可以按任务、会刊和年份筛选，也可以直接搜模型、作者或图注。

{table(items,False)}

LCR-RAG 用蓝、绿两条路径区分生成和优化，把校验过程放在下方。BeaconKV 在热图和 PCA 投影中标出同一对查询，方便对照两种表示。点开图片，可以放大、并排比较、取色或回到论文原页。

点 **复制绘图 Prompt**，把提示词和自己的方法或数据交给 Codex。**同篇 +N** 会展开相近插图。频次按出现过这种画法的论文数排序，图数包含折叠项。

离线浏览时，下载所有 `LLMImage-offline-*.zip` 分包，解压到同一个目录，再打开 `site/index.html`。

只想试用源码的话，运行 `python build.py --demo`（Python 3.11+），打开 `dist-demo/index.html`。

代码以 [MIT](LICENSE) 授权。工作流和色卡算法参考 {origin}。论文、图片、海报及演示文稿归原权利人所有，复用前请核对原始许可并注明出处。""")
    write(ROOT/'README.en.md',f"""<div align="center">

# {brand}

**A visual library of large language model papers**

**[Browse the gallery]({online})** · [Download offline](https://github.com/MiniAvatar/LLMImage/releases/latest) · [中文](README.md) · [Coverage](docs/coverage.md) · [Paper index](catalog/papers.csv) · [Build and release](docs/publishing.md)

</div>

Browse {s['figures']:,} figures from {s['papers']:,} papers, including {s['methods']:,} method overviews, alongside {s['posters']:,} posters and {s['slides']:,} slide decks. Start with {s['picks']} selected figures, filter by task, venue or year, or search for a model, author or caption.

{table(items,True)}

LCR-RAG separates generation and optimization with blue and green paths, leaving the lower row for verification. BeaconKV marks the same two queries in a heatmap and a PCA projection. Open an image to zoom in, compare figures, copy colors or visit the source page.

Use **复制绘图 Prompt** to copy a drawing prompt for Codex and supply your own method or data. **同篇 +N** expands similar figures from one paper. Frequency ranks count distinct papers. Figure totals include every member of a group.

For offline browsing, download all the `LLMImage-offline-*.zip` files. Extract them into the same folder and open `site/index.html`.

To try the code with the sample collection, run `python build.py --demo` with Python 3.11+ and open `dist-demo/index.html`.

Code is licensed under [MIT](LICENSE). The workflow and palette extraction draw on {origin}. Papers, figures, posters and slides remain the property of their respective rights holders. Check the original licenses and credit the authors when reusing their work.""")
def coverage(a):
    s=a['stats']
    src=a['source']
    outcomes=a['outcomes']
    def fmt(k):return f"{outcomes.get(k,0):,}"
    with (DATA/'scope.csv').open(encoding='utf-8-sig',newline='') as f:
        groups=list(csv.DictReader(f))
    tally=Counter()
    years={}
    for r in groups:
        v,y=r['venue'],r['year']
        years[v,y]=int(r['papers'])
        for k in ('scanned','candidates','papers','figures','methods','poster','slides','pages'):
            tally[v,k]+=int(r[k] or 0)
    focus=['ACL','NeurIPS','ICML','ICLR','AAAI','IJCAI','KDD','WWW','SIGIR','TPAMI']
    rows=[]
    for v in focus:
        cols=[v]+[f"{years.get((v,y),0):,}" for y in ('2024','2025','2026','2027')]+[f"{tally[v,k]:,}" for k in ('papers','figures','methods','poster','slides')]
        rows.append('| '+' | '.join(cols)+' |')
    tasks=read(DATA/'summary.json')['tasks']
    counts=a['media']['tasks']
    categories=[f'| {tasks[k]} | {counts.get(k,0):,} |' for k in sorted(tasks,key=lambda x:-counts.get(x,0))]
    date=datetime.fromtimestamp((DATA/'audit.json').stat().st_mtime,tz=timezone.utc).date()
    groups_text='\n'.join(rows)
    tasks_text='\n'.join(categories)
    totals=' · '.join(f'{y} 年 {a["years"].get(y,0):,} 篇' for y in ('2024','2025','2026','2027'))
    more=sum(outcomes.get(x,0) for x in ('title_or_author','no_figure','no_accepted_frame'))
    diff=sum(outcomes.get(x,0) for x in ('manual_review','relevance','out_of_domain','withdrawn','duplicate'))
    by_source=a['versions']
    with (DATA/'early_evidence.csv').open(encoding='utf-8-sig') as f:
        early=list(csv.DictReader(f))
    with (DATA/'papers.csv').open(encoding='utf-8-sig') as f:
        assigned={r['id']:r for r in csv.DictReader(f) if r['year']=='2027'}
    if len(early)!=len(assigned) or set(assigned)!={r['id']for r in early} or any(assigned[r['id']][k]!=r[k] for r in early for k in ('title','year','publication_year','venue','source','acquired')):
        raise ValueError('Update catalog/early_evidence.csv for all assigned 2027 papers')
    by_author=sum(r['venue_basis'].startswith(('author ','arXiv ')) for r in early)
    source_counts=f"按实际取图来源计算，出版和会务渠道 {by_source.get('proceedings',0):,} 篇，作者公开稿 {by_source.get('author',0):,} 篇"
    if by_source.get('openreview'):source_counts+=f"，OpenReview {by_source['openreview']:,} 篇"
    if by_source.get('project'):source_counts+=f"，仅有[作者公开图](../catalog/project_figures.json) {by_source['project']:,} 篇。后者标为“作者图”，保留原图与署名页，PDF 页码和图号留空"
    write(DOCS/'coverage.md',f"""# LLMImage 收录与缺口

{date.isoformat()} UTC · {s['papers']:,} 篇论文 · {s['venues']} 个会刊名称 · {s['figures']:,} 张图

{totals}

[全部会刊分年数据](../catalog/scope.csv) · [收录清单与原件校验值](../catalog/papers.csv) · [机器可读统计](../catalog/audit.json) · [采集与复核](workflow.md)

## 收录口径

按 [CCF 目录](https://www.ccf.org.cn/Academic_Evaluation/By_category) 和会刊正式论文集核对 2024–2026 年公开论文。以大语言模型为研究对象，或在方法和评测中实际使用大语言模型的工作进入复核。用题名、作者、DOI、PDF 摘要值及版本信息消除重复，保留论文页面、实际阅读版本及图号页码。作者公开稿与出版稿可能页码不同，图号按所链接的 PDF 标示。

主会目录包括 ACL 的长篇与[短篇](https://aclanthology.org/volumes/2026.acl-short/)、[SIGIR](https://sigir2026.org/program.html) 的短篇、资源论文和低资源方向、[WWW 短篇](https://archives.iw3c2.org/www2026/accepted/short-papers.html)、[KDD Blue Sky Ideas](https://kdd2026.kdd.org/papers/) 和 [IEEE VIS](https://ieeevis.org/year/2026/program/content/) 短篇。[补查记录](../catalog/reviewed_sources.json)保留新增候选与已扫描条目的复核依据，不重复增加扫描数。清单的 `relevance` 标记主题证据所在位置，`full_text` 表示已核对 PDF 指定页面的文字并绑定版本校验值。

跨年记录分开保存公开年份和正式会议年份。[2027 正会逐篇依据](../catalog/early_evidence.csv)列出已核对的 {len(early)} 篇，其中 {len(early)-by_author} 篇可查会议目录或期刊卷期及报告规则，{by_author} 篇依据作者发表页、项目页或公开稿中的明确录用声明。可对照 [SIGMOD 议程](https://2027.sigmodconf.hosting.acm.org/sigmod_papers.shtml)、[VLDB 研究轨规则](https://www.vldb.org/2027/call-for-research-track.html) 和[增补稿件的指定版本](../catalog/early_papers.jsonl)。公开时间保留可核实的精度，只有年份或查阅时间时不推断首发日。

[ICDE 2027 录用页](https://icde2027.github.io/accepted-papers.html)的会名与内文年份不一致。我们比对了[上一届目录](https://icde2026.github.io/accepted-papers.html)和[本届时间表](https://icde2027.github.io/important-dates.html)，再逐篇核对署名、录用信息和公开稿日期。首批 127 个题目中，12 篇符合本库范围且证据齐全，另有 18 条相关线索暂未计入。[查看逐项依据](../catalog/early_screen.csv)。

{source_counts}。

## 重点会刊

年份列和合计均为能在图库中打开的论文数。方法主图列每篇最多计一张，PPT 按份计。

| 会刊 | 2024 | 2025 | 2026 | 2027 | 合计 | 图 | 方法主图 | Poster | PPT |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
{groups_text}

## 尚未覆盖的部分

共检查 {src['scanned']:,} 条书目，得到 {src['candidates']:,} 条候选，含尚未判定为大模型研究的工作。候选量不能用作全部相关论文的分母。逐刊清单同时列出零收录的会期。[逐篇缺口](../catalog/gaps.jsonl.gz) 保留未独立入库条目的题名、出处和处理状态。

| 候选状态 | 条数 |
|---|---:|
| 已收录，含归入其他正式版本 | {outcomes.get('included',0)+outcomes.get('alternate_included',0):,} |
| 等待采集 | {fmt('queued')} |
| 暂无全文地址 | {fmt('no_pdf_link')} |
| 目前只有受限入口 | {fmt('restricted_route')} |
| 全文获取失败 | {fmt('failed_download')} |
| 进入下载或审核队列，尚未归档 | {fmt('awaiting_review')} |
| 题名作者待核或缺可用图 | {more:,} |
| 领域、版本及人工筛选后移出 | {diff:,} |

主会分轨、期刊当年卷期、作者稿和补充材料的公开程度不同。缺摘要、无独立图注、位于表格内的图形，以及图文边界模糊的页面可能漏收。代表图在同篇相近的系列内选择，展开后保留 {s['folded']:,} 张其余图片。频次汇总使用折叠前的原始图数和去重论文数。

## 任务

每篇论文可对应多个任务。图形类型和任务由文本与图像特征初筛，并对部分结果进行人工调整。

| 任务 | 论文数 |
|---|---:|
{tasks_text}

## Sources and counting

We count one record per work and use the figure numbers and pages of the linked PDF. An early public manuscript keeps the assigned conference year when acceptance is documented. Candidate records include unresolved matches and off-topic papers. Missing full text, incomplete venue indexes, absent captions and uncertain page boundaries can leave gaps. Frequencies count distinct papers and all accepted figures before folding. Tasks can overlap.

Primary entry points include [ACL Anthology](https://aclanthology.org/), [PMLR](https://proceedings.mlr.press/), [ICLR](https://proceedings.iclr.cc/), [NeurIPS](https://proceedings.neurips.cc/), [AAAI](https://ojs.aaai.org/index.php/AAAI/issue/archive), [IJCAI](https://www.ijcai.org/proceedings/), [CVF](https://openaccess.thecvf.com/), [OpenReview](https://openreview.net/), [DBLP](https://dblp.org/), [Crossref](https://www.crossref.org/) and author project pages. Presentation records point to the meeting page and the source file.""")
if __name__=='__main__':
    audit=read(DATA/'audit.json')
    readmes(audit,examples())
    coverage(audit)
    print('Documentation',audit['stats']['papers'],'papers')
