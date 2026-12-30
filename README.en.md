<div align="center">

# <img src="web/logo.svg" width="40" height="40" align="absmiddle" alt=""> LLMImage

**A visual library of large language model papers**

**[Browse the gallery](https://llmimage.miniavatar.top/)** · [Download offline](https://github.com/MiniAvatar/LLMImage/releases/latest) · [中文](README.md) · [Coverage](docs/coverage.md) · [Paper index](catalog/papers.csv) · [Build and release](docs/publishing.md)

</div>

Browse 45,628 figures from 5,635 papers, including 4,308 method overviews, alongside 555 posters and 167 slide decks. Start with 50 selected figures, filter by task, venue or year, or search for a model, author or caption.

<table>
  <tr>
    <td width="50%" align="center" valign="middle"><a href="https://aclanthology.org/2026.acl-long.814/"><img src="docs/previews/lcr-rag.webp" width="100%" alt="LCR-RAG · Method overview · ACL 2026 · Fig. 2"></a></td>
    <td width="50%" align="center" valign="middle"><a href="https://cvpr.thecvf.com/virtual/2025/poster/34527"><img src="docs/previews/chat2svg.webp" width="100%" alt="Chat2SVG · Poster · CVPR 2025"></a></td>
  </tr>
  <tr>
    <td align="center"><strong>Method overview</strong> · <a href="https://aclanthology.org/2026.acl-long.814/">LCR-RAG</a><br><sub>ACL 2026 · Fig. 2</sub></td>
    <td align="center"><strong>Poster</strong> · <a href="https://cvpr.thecvf.com/virtual/2025/poster/34527">Chat2SVG</a><br><sub>CVPR 2025</sub></td>
  </tr>
  <tr>
    <td width="50%" align="center" valign="middle"><a href="https://neurips.cc/media/neurips-2026/Slides/139142.pdf#page=6"><img src="docs/previews/listqa.webp" width="100%" alt="ListQA · Slides · NeurIPS 2026 · p. 6"></a></td>
    <td width="50%" align="center" valign="middle"><a href="https://proceedings.mlr.press/v306/kim26af.html"><img src="docs/previews/beaconkv.webp" width="100%" alt="BeaconKV · Representation analysis · ICML 2026 · Fig. 4"></a></td>
  </tr>
  <tr>
    <td align="center"><strong>Slides</strong> · <a href="https://neurips.cc/media/neurips-2026/Slides/139142.pdf#page=6">ListQA</a><br><sub>NeurIPS 2026 · p. 6</sub></td>
    <td align="center"><strong>Representation analysis</strong> · <a href="https://proceedings.mlr.press/v306/kim26af.html">BeaconKV</a><br><sub>ICML 2026 · Fig. 4</sub></td>
  </tr>
</table>

LCR-RAG separates generation and optimization with blue and green paths, leaving the lower row for verification. BeaconKV marks the same two queries in a heatmap and a PCA projection. Open an image to zoom in, compare figures, copy colors or visit the source page.

Use **复制绘图 Prompt** to copy a drawing prompt for Codex and supply your own method or data. **同篇 +N** expands similar figures from one paper. Frequency ranks count distinct papers. Figure totals include every member of a group.

For offline browsing, download all the `LLMImage-offline-*.zip` files. Extract them into the same folder and open `site/index.html`.

To try the code with the sample collection, run `python build.py --demo` with Python 3.11+ and open `dist-demo/index.html`.

Code is licensed under [MIT](LICENSE). The workflow and palette extraction draw on [MiniAvatar/TSImage](https://github.com/MiniAvatar/TSImage/tree/80cd253). Papers, figures, posters and slides remain the property of their respective rights holders. Check the original licenses and credit the authors when reusing their work.
