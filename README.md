<div align="center">

# <img src="web/logo.svg" width="40" height="40" align="absmiddle" alt=""> LLMImage

**大语言模型论文图库**

**[在线浏览图库](https://llmimage.miniavatar.top/)** · [下载离线版](https://github.com/MiniAvatar/LLMImage/releases/latest) · [English](README.en.md) · [收录范围](docs/coverage.md) · [论文清单](catalog/papers.csv) · [构建与发布](docs/publishing.md)

</div>

从 5,635 篇论文里找画法。图库收录 45,628 张插图，其中 4,308 张方法主图，另有 555 张 Poster 和 167 份 PPT。首页精选 50 张，可以按任务、会刊和年份筛选，也可以直接搜模型、作者或图注。

<table>
  <tr>
    <td width="50%" align="center" valign="middle"><a href="https://aclanthology.org/2026.acl-long.814/"><img src="docs/previews/lcr-rag.webp" width="100%" alt="LCR-RAG · 方法主图 · ACL 2026 · Fig. 2"></a></td>
    <td width="50%" align="center" valign="middle"><a href="https://cvpr.thecvf.com/virtual/2025/poster/34527"><img src="docs/previews/chat2svg.webp" width="100%" alt="Chat2SVG · Poster · CVPR 2025"></a></td>
  </tr>
  <tr>
    <td align="center"><strong>方法主图</strong> · <a href="https://aclanthology.org/2026.acl-long.814/">LCR-RAG</a><br><sub>ACL 2026 · Fig. 2</sub></td>
    <td align="center"><strong>Poster</strong> · <a href="https://cvpr.thecvf.com/virtual/2025/poster/34527">Chat2SVG</a><br><sub>CVPR 2025</sub></td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="middle"><a href="https://neurips.cc/media/neurips-2026/Slides/139142.pdf#page=6"><img src="docs/previews/listqa.webp" width="100%" alt="ListQA · PPT · NeurIPS 2026 · p. 6"></a></td>
    <td width="50%" align="center" valign="middle"><a href="https://proceedings.mlr.press/v306/kim26af.html"><img src="docs/previews/beaconkv.webp" width="100%" alt="BeaconKV · 表征可视化 · ICML 2026 · Fig. 4"></a></td>
  </tr>
  <tr>
    <td align="center"><strong>PPT</strong> · <a href="https://neurips.cc/media/neurips-2026/Slides/139142.pdf#page=6">ListQA</a><br><sub>NeurIPS 2026 · p. 6</sub></td>
    <td align="center"><strong>表征可视化</strong> · <a href="https://proceedings.mlr.press/v306/kim26af.html">BeaconKV</a><br><sub>ICML 2026 · Fig. 4</sub></td>
  </tr>
</table>

LCR-RAG 用蓝、绿两条路径区分生成和优化，把校验过程放在下方。BeaconKV 在热图和 PCA 投影中标出同一对查询，方便对照两种表示。点开图片，可以放大、并排比较、取色或回到论文原页。

点 **复制绘图 Prompt**，把提示词和自己的方法或数据交给 Codex。**同篇 +N** 会展开相近插图。频次按出现过这种画法的论文数排序，图数包含折叠项。

离线浏览时，下载所有 `LLMImage-offline-*.zip` 分包，解压到同一个目录，再打开 `site/index.html`。

只想试用源码的话，运行 `python build.py --demo`（Python 3.11+），打开 `dist-demo/index.html`。

代码以 [MIT](LICENSE) 授权。工作流和色卡算法参考 [MiniAvatar/TSImage](https://github.com/MiniAvatar/TSImage/tree/80cd253)。论文、图片、海报及演示文稿归原权利人所有，复用前请核对原始许可并注明出处。
