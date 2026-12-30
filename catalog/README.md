# LLMImage 目录

[论文清单](papers.csv) 以论文为单位，列出题名、会刊、年份、论文页面、实际 PDF、来源校验值和图数。作者公开版本的题名与正式记录不同时，另列 `pdf_title`。会议年份放在 `year`，跨年公开版本的年份放在 `publication_year`。

[分年收录量](coverage.csv) 只统计网站实际展示的论文、插图、海报和报告。[范围表](scope.csv) 同时列出扫描量、候选和缺口，包含零收录的会期。各字段含义见[收录说明](../docs/coverage.md)。

[逐篇缺口](gaps.jsonl.gz) 解压后每行一个候选。可按 `reason` 查看排队、缺少公开稿、版本重复和已筛除的记录。每行都保留来源链接。候选中有跨领域和弱相关项，不能用候选总数推算漏收的相关论文数。

[跨年论文](early_papers.jsonl) 记录增补的作者公开稿和接收声明。[公开版本](author_copies.jsonl) 记录从作者页面、项目和论文编号补到的原件。[版本对照](versions.json) 保留已归并的其他正式出处。

[会刊补查](reviewed_sources.json) 记录已扫描目录中重新核对的分轨和候选。摘要用 SHA-256 绑定到本地来源。候选进入主库前仍需核对全文与图框。[原稿说明](figure_sources.json) 标记原稿中可见的遮挡或图注与画面差异。

[2027 正会逐篇依据](early_evidence.csv) 中，`known_date` 按 `date_basis` 记录可确认的公开时间，`acquired` 是取得公开文件的时间。会议归属可按 `conference_source`、`supporting_source` 和 `venue_basis` 复核。图像来自哪个版本另见 `artifact_type`。

清单中的 `authors` 按署名顺序列出作者，用竖线分隔。`authorHits` 表示在 PDF 中匹配的姓名数，`authorSource` 区分首页、封面、作者发表页和文档元数据。公开稿匿名时，由作者发表页核对署名，PDF 匹配数可为零。遇到署名版本差异，查看[逐篇署名依据](verified_authors.json)及对应 PDF 的校验值。

两篇 ACL 论文以正式 PDF 首页的姓名为显示名。原目录拼写保存在 `p.author_variants`，两种写法均可搜索。对照 [LaCo 的目录](https://aclanthology.org/2026.acl-long.1342/)与 [PDF](https://aclanthology.org/2026.acl-long.1342.pdf)，以及 [From Neurons to Semantics 的目录](https://aclanthology.org/2025.acl-long.1406/)与 [PDF](https://aclanthology.org/2025.acl-long.1406.pdf)。

已确认不适于展示的来源文件只保留[校验值和原因](excluded_digests.json)。相同文件不会重新进入处理流程，也不会作为已获取的公开稿统计。独立公开的其他版本仍可复核。

## 图文索引

`catalog.jsonl.gz` 解压后每行一个 JSON 对象。每个对象有三部分。

| 字段 | 内容 |
|---|---|
| `p` | 论文 ID、题名、作者、会刊、任务和来源等 |
| `figs` | 图号、页码、PDF 坐标、图注、色卡、尺寸、摘要值和系列代表 ID |
| `talks` | 材料类型、会议页面、原始文件、页码、封面和每页图片 |

`bbox` 的坐标顺序为左、上、右、下，原点位于 PDF 页面的左上角，单位为点。图号以取图的 PDF 为准。图和报告页的像素尺寸包含导出时的白边。色卡从实际图像中提取。

一张图由多个原页片段组成时，可在 [frames.json](frames.json) 中按论文 ID 和图号查看 `segments`。每一段依次记录页码、左、上、右、下。按原页顺序拼接，保留图内文字和图例。

当坐标轴落在 PDF 原页下界之外时，`extend_bottom` 记录单页副本临时向下扩展的点数。仅显示原文件内已有的图形和文字，保留原始 PDF 和校验值。

原页的题注与图内文字不一致时，保留原图和原题注。[核对记录](figure_sources.json)列明图号、原件链接、页码和校验值。图库在对应图的题注下单独说明差异。

[第 17 批图号核对表](numbering.json)记录 38 篇论文初筛时的 82 处数字编号断档。已按原页恢复 73 张。`restored_pages` 从图号映射到页码，`unassigned` 保留未见独立题注的 9 个编号。[QUILT-LLaVA](https://arxiv.org/pdf/2312.04746) 有两个图 18，[SFS](https://proceedings.iclr.cc/paper_files/paper/2025/file/387982dbf23d9975c7fc45813dd3dabc-Paper-Conference.pdf) 的子图按原始组图展示。这份表只记录该批按数字补查的结果。

作者在发表页直接提供的独立图片见 [project_figures.json](project_figures.json)。这类记录使用 `version=project`，`artwork` 指向原图，`sourcePixels` 为原始像素尺寸，`sha256` 校验该图片。页面显示“作者图”，PDF 链接、页码和坐标留空。若补齐同篇论文的 PDF，优先使用可查页码的版本。TACO 图中的地图数据署名为 [© OpenStreetMap contributors](https://www.openstreetmap.org/copyright)。

`summary.json` 保存计数、分类词表和首页顺序。`aliases.json` 保存检索同义词。`curated.json` 和 `presentations.json` 记录人工选图及绘图提示。`edits.json` 的修订项在重新生成目录时应用，手动修订后须用对应的原始记录重新生成索引。

## 构建

`python build.py --demo` 使用随代码分发的 `sample/` 子集。完整站点需要同一批次的媒体，参见[构建与发布](../docs/publishing.md)。从源码仓库构建静态页面无需下载整库论文。

## English

Each line of the compressed index holds one paper (`p`), its figures (`figs`) and conference materials (`talks`). Page numbers follow the linked PDF. Boxes use PDF points from the top left, ordered left, top, right, bottom. The family ID identifies the representative figure. The public index contains metadata and sample artwork. The full media library ships separately. Original content remains with the respective rights holders.
