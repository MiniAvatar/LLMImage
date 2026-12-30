# 采集与复核

完整静态站的构建见[发布说明](publishing.md)。下列步骤供持有本地采集工作区的维护者使用。源码包包含目录和演示数据，原始书目快照、下载缓存、内部审查记录和完整媒体单独保留。

## 书目与版本

第一批按会议、年份和任务分层，跑通 7 个会场的 155 篇论文、1,514 张图、18 张海报和 6 套幻灯片。扩展时先汇集正式出版目录，再补主会分轨、期刊卷期和提前公开的正会录用记录。会议年份与公开年份分开。初筛抓取题名和摘要中的模型与任务线索，跨领域论文还要核对方法或实验中的具体用途。

- `src/index_sources.py` 整理基础书目。`src/extend.py` 校验基础清单，合并增补索引、作者稿及录用证据，生成 `data/index/` 和 `data/work_v7.jsonl`。仅更新图框和标签时跳过这一步。
- `src/process.py` 比对题名、署名、版本和原件 SHA-256。正文证据绑定页码和原文短语。题名或署名变体见 [verified_titles.json](../catalog/verified_titles.json) 和 [verified_authors.json](../catalog/verified_authors.json)。
- `src/dedup.py` 用题名、DOI、原件地址、校验值检查重复，再按作者重合及题名近似程度复核。已确认的跨版本关系保存在 [versions.json](../catalog/versions.json)，检索旧题名或 DOI 可以找到保留版本。
- 主要工作是阅读图面。先检查主图、页眉页脚和邻栏，再核对编号断点、扫描页、跨栏图、附录与同页上下两段图。以 PDF 原页为准，保留图例、刻度、箭头和属于图内的示例。题注单列。原件缺字或作者跳号按原样记录。

## 分批续跑

先安装 `requirements.txt` 中的依赖。工作区备妥清单和本地配置后，查看进度，再启动小批量采集。

```sh
python src/bulk.py --status
python src/bulk.py --manifest data/work_v7.jsonl --workers 2 --limit 100 --resume
```

`--limit` 控制本批成功解析的论文数，已经发出的请求可能稍后完成。另一个终端执行 `python src/bulk.py --pause` 可停止派发并等当前任务收尾。再用相同清单续跑，程序会跳过已有记录并复用可核对的中间文件。一个工作区同时只运行一个主采集器。

把环境变量 `LLMIMAGE_PDF_CACHE` 设为专用目录，可以将批量下载和重取的原稿放在另一块磁盘。需要对照原页修框时可加 `--keep-pdfs`，复核流程沿用同一环境变量。保留的 PDF 仅供本地核查，不进入发布包。

新收录的论文图和缩略图默认写入 `media/papers/`。若设置 `LLMIMAGE_PAPER_STORE`，每篇论文优先沿用原目录，尚无目录的论文写入指定位置。采集、复核与构建需使用同一设置。从成套离线版重建无需配置这两个变量。

本地 `data/bulk_control.json` 记录各站间隔、停用来源、剩余空间下限与截止时间。下限单位为 GiB。查原件时把相应来源临时放入 `avoid`，待在途请求结束后再复取。遇到限流与权限限制，退避或转向已核实的其他公开版本。若已有截止时间，续跑前核对该值。可用 `--until` 指定含时区的 ISO 8601 时间。

| 本地文件 | 用途 |
|---|---|
| `logs/bulk_status.json` | 最近一批的完成量、暂停原因、队列和空间余量 |
| `logs/bulk_download.jsonl`、`logs/bulk_process.jsonl` | 下载尝试及逐篇处理结果 |
| `data/records/` | 原件信息、校验值、图框、题注和初筛结果 |
| `logs/held.csv`、`logs/frames.csv` | 需要核实的论文与图框 |
| `logs/recapture.jsonl` | 复取原件时的版本核验结果 |

## 图与材料

```sh
python tools/contact.py batch_main main --limit 100
python tools/contact.py batch_risk risk --limit 100
python tools/contact.py batch_series series --limit 100
```

图册输出到 `review/`。在 `tools/recover.py` 中使用 `--render` 预览候选框，核对后再用 `--apply` 写入修订。原件版本、图号与坐标见 [frames.json](../catalog/frames.json)。[edits.json](../catalog/edits.json) 记录标签调整、排除原因和有序分组。每组首张为代表。只有同一篇中内容和构图都相近的图才折叠。频次统计用折叠前的记录。

作者直接放出的论文图按[独立图源清单](../catalog/project_figures.json)核对论文题名、完整署名、发表页、原始像素尺寸和文件校验值。海报和幻灯片按会议页面、题名、作者与原始链接核对。检查封面和各页内容，排除受限材料。工作区保留原件校验值，页面媒体只使用已核准的清单。更新后执行 `python tools/freeze_materials.py`，清单的 SHA-256 必须与审查记录吻合。

## 更新快照

```sh
python src/curate.py
python src/reporting.py
python tools/docs.py
python tools/sample.py
python build.py --compress --dest dist
python tools/verify.py dist --decode
```

核对 [scope.csv](../catalog/scope.csv)、[papers.csv](../catalog/papers.csv) 和 [audit.json](../catalog/audit.json) 后再生成发布目录。保留上一版的站点、分包清单和校验记录以便回退。

## English

The full collection workspace is separate from the source archive. Read the [catalog schema](../catalog/README.md) for source fields and the [release guide](publishing.md) for offline and HTTP builds. The initial run covered 155 papers across seven venues. Each later batch reuses completed records, checks source identities, and tracks candidates that still need review. Figure counts include folded images. Frequency rankings use distinct papers.
