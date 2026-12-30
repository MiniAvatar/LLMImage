# LLMImage 收录与缺口

2026-12-30 UTC · 5,635 篇论文 · 86 个会刊名称 · 45,628 张图

2024 年 1,171 篇 · 2025 年 1,912 篇 · 2026 年 2,452 篇 · 2027 年 100 篇

[全部会刊分年数据](../catalog/scope.csv) · [收录清单与原件校验值](../catalog/papers.csv) · [机器可读统计](../catalog/audit.json) · [采集与复核](workflow.md)

## 收录口径

按 [CCF 目录](https://www.ccf.org.cn/Academic_Evaluation/By_category) 和会刊正式论文集核对 2024–2026 年公开论文。以大语言模型为研究对象，或在方法和评测中实际使用大语言模型的工作进入复核。用题名、作者、DOI、PDF 摘要值及版本信息消除重复，保留论文页面、实际阅读版本及图号页码。作者公开稿与出版稿可能页码不同，图号按所链接的 PDF 标示。

主会目录包括 ACL 的长篇与[短篇](https://aclanthology.org/volumes/2026.acl-short/)、[SIGIR](https://sigir2026.org/program.html) 的短篇、资源论文和低资源方向、[WWW 短篇](https://archives.iw3c2.org/www2026/accepted/short-papers.html)、[KDD Blue Sky Ideas](https://kdd2026.kdd.org/papers/) 和 [IEEE VIS](https://ieeevis.org/year/2026/program/content/) 短篇。[补查记录](../catalog/reviewed_sources.json)保留新增候选与已扫描条目的复核依据，不重复增加扫描数。清单的 `relevance` 标记主题证据所在位置，`full_text` 表示已核对 PDF 指定页面的文字并绑定版本校验值。

跨年记录分开保存公开年份和正式会议年份。[2027 正会逐篇依据](../catalog/early_evidence.csv)列出已核对的 100 篇，其中 40 篇可查会议目录或期刊卷期及报告规则，60 篇依据作者发表页、项目页或公开稿中的明确录用声明。可对照 [SIGMOD 议程](https://2027.sigmodconf.hosting.acm.org/sigmod_papers.shtml)、[VLDB 研究轨规则](https://www.vldb.org/2027/call-for-research-track.html) 和[增补稿件的指定版本](../catalog/early_papers.jsonl)。公开时间保留可核实的精度，只有年份或查阅时间时不推断首发日。

[ICDE 2027 录用页](https://icde2027.github.io/accepted-papers.html)的会名与内文年份不一致。我们比对了[上一届目录](https://icde2026.github.io/accepted-papers.html)和[本届时间表](https://icde2027.github.io/important-dates.html)，再逐篇核对署名、录用信息和公开稿日期。首批 127 个题目中，12 篇符合本库范围且证据齐全，另有 18 条相关线索暂未计入。[查看逐项依据](../catalog/early_screen.csv)。

按实际取图来源计算，出版和会务渠道 3,899 篇，作者公开稿 1,735 篇，仅有[作者公开图](../catalog/project_figures.json) 1 篇。后者标为“作者图”，保留原图与署名页，PDF 页码和图号留空。

## 重点会刊

年份列和合计均为能在图库中打开的论文数。方法主图列每篇最多计一张，PPT 按份计。

| 会刊 | 2024 | 2025 | 2026 | 2027 | 合计 | 图 | 方法主图 | Poster | PPT |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| ACL | 193 | 269 | 300 | 0 | 762 | 6,472 | 576 | 3 | 1 |
| NeurIPS | 210 | 274 | 163 | 0 | 647 | 6,382 | 436 | 172 | 68 |
| ICML | 156 | 202 | 316 | 0 | 674 | 6,897 | 438 | 192 | 31 |
| ICLR | 120 | 174 | 217 | 26 | 537 | 5,636 | 362 | 165 | 40 |
| AAAI | 140 | 275 | 410 | 18 | 843 | 3,773 | 681 | 1 | 1 |
| IJCAI | 66 | 162 | 165 | 0 | 393 | 1,739 | 312 | 3 | 2 |
| KDD | 43 | 74 | 181 | 8 | 306 | 2,352 | 272 | 0 | 1 |
| WWW | 32 | 57 | 148 | 0 | 237 | 1,526 | 205 | 1 | 0 |
| SIGIR | 47 | 74 | 89 | 0 | 210 | 918 | 141 | 0 | 1 |
| TPAMI | 5 | 23 | 39 | 0 | 67 | 698 | 56 | 0 | 0 |

## 尚未覆盖的部分

共检查 160,448 条书目，得到 34,311 条候选，含尚未判定为大模型研究的工作。候选量不能用作全部相关论文的分母。逐刊清单同时列出零收录的会期。[逐篇缺口](../catalog/gaps.jsonl.gz) 保留未独立入库条目的题名、出处和处理状态。

| 候选状态 | 条数 |
|---|---:|
| 已收录，含归入其他正式版本 | 5,635 |
| 等待采集 | 23,368 |
| 暂无全文地址 | 1,389 |
| 目前只有受限入口 | 3,452 |
| 全文获取失败 | 42 |
| 进入下载或审核队列，尚未归档 | 0 |
| 题名作者待核或缺可用图 | 31 |
| 领域、版本及人工筛选后移出 | 394 |

主会分轨、期刊当年卷期、作者稿和补充材料的公开程度不同。缺摘要、无独立图注、位于表格内的图形，以及图文边界模糊的页面可能漏收。代表图在同篇相近的系列内选择，展开后保留 3,946 张其余图片。频次汇总使用折叠前的原始图数和去重论文数。

## 任务

每篇论文可对应多个任务。图形类型和任务由文本与图像特征初筛，并对部分结果进行人工调整。

| 任务 | 论文数 |
|---|---:|
| 推理与规划 | 1,436 |
| 安全与可信 | 1,119 |
| 多模态大模型 | 1,111 |
| 评测与基准 | 1,023 |
| 后训练与微调 | 1,005 |
| 领域应用 | 968 |
| 智能体 | 743 |
| 推理加速 | 674 |
| 检索增强 | 652 |
| 语言理解与生成 | 552 |
| 提示与上下文学习 | 525 |
| 偏好对齐 | 510 |
| 长上下文与记忆 | 425 |
| 可解释性 | 376 |
| 模型压缩 | 373 |
| 预训练与数据 | 357 |
| 代码生成 | 344 |
| 模型架构 | 286 |
| 工具调用 | 164 |
| 知识编辑与遗忘 | 155 |

## Sources and counting

We count one record per work and use the figure numbers and pages of the linked PDF. An early public manuscript keeps the assigned conference year when acceptance is documented. Candidate records include unresolved matches and off-topic papers. Missing full text, incomplete venue indexes, absent captions and uncertain page boundaries can leave gaps. Frequencies count distinct papers and all accepted figures before folding. Tasks can overlap.

Primary entry points include [ACL Anthology](https://aclanthology.org/), [PMLR](https://proceedings.mlr.press/), [ICLR](https://proceedings.iclr.cc/), [NeurIPS](https://proceedings.neurips.cc/), [AAAI](https://ojs.aaai.org/index.php/AAAI/issue/archive), [IJCAI](https://www.ijcai.org/proceedings/), [CVF](https://openaccess.thecvf.com/), [OpenReview](https://openreview.net/), [DBLP](https://dblp.org/), [Crossref](https://www.crossref.org/) and author project pages. Presentation records point to the meeting page and the source file.
