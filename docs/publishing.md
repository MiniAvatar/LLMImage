# 构建与发布

## 本地打开

完整发布目录中的 `site/index.html` 可直接双击打开。图片、搜索索引、同篇展开、频次统计和报告翻页均可离线使用。访问论文网站或会议原件需要网络。

从 [GitHub Releases](https://github.com/MiniAvatar/LLMImage/releases/latest) 下载时，取齐同一版本的所有 `LLMImage-offline-*.zip` 文件，按 `SHA256SUMS.txt` 核对后解压到同一目录，再打开 `site/index.html`。

源码包自带一个小型示例库。用 Python 3.11 或更新版本即可构建，命令从仓库根目录运行。

```sh
python build.py --demo
```

打开 `dist-demo/index.html`。示例只展示选定论文和部分图片，页面标有“示例”。完整收录量见[范围表](coverage.md)。

## 完整静态站

已有同批次的 `media/` 时运行 `python build.py --compress`。也可以从完整发布目录复用媒体。以下示例假定完整站位于旁边的 `site/`。

```sh
python build.py --from-site ../site --dest dist --compress
node tools/serve.cjs dist 18946
```

浏览器访问 [本机预览](http://127.0.0.1:18946/)。预览服务器默认仅监听本机。部署时只发布构建输出目录。每批资源按内容命名，更新时先放置版本目录和媒体，再切换首页。缺少硬链接支持时，默认构建会复制媒体。用 `--media require-link` 可在硬链接不可用时停止。

版本号和校验值使用文件原始字节。仓库通过 `.gitattributes` 关闭自动换行转换，以便同一快照在不同系统上保留相同的源码。核对发行版时请使用原版源码和相同的 Python 版本，压缩库差异可能影响 gzip 文件的字节。

## 静态分包

发布包中的 `pages/` 可直接作为静态网站根目录，通过 HTTP 读取图片。首页精选独立存放。浏览器优先请求所需的字节范围。遇到[返回整包的 Pages 服务](https://developers.cloudflare.com/pages/configuration/serving-pages/)时，同一包的并发请求合并为一次下载，再在本地按字节范围取图。Poster、PPT 封面和方法主图按浏览顺序分成小包。桌面与移动端的测量方法和结果见[浏览实测](performance.md)。

在 Cloudflare Pages 免费版只部署 `pages/` 的内容，保留根目录的 `404.html` 与 `_headers`。缺失的分片或图片包须返回 404。在 [Pages 免费版限制](https://developers.cloudflare.com/pages/platform/limits/)内检查文件总数和单文件大小。源码仓库附小型示例，复原整站需要同版离线媒体。使用现成静态包时无需构建命令、运行时、Functions、R2 或任何 API 密钥。

```sh
python build.py --from-site ../site --media pack --browse-packs --emit-plan --dest pages --floor 16
node tools/serve.cjs pages 18947
```

`--floor 16` 给本次构建所在磁盘预留 16 GiB，可按实际情况调整。`--emit-plan` 会生成与 `pages/` 同级的 `pages-plan.json.gz`。已有这两项时，可用下列命令从同一批 `site/` 复原或核对图片包。命令在源码目录内执行。复原会核验每个文件的内容，并跳过完整的旧文件。保留原版 HTML 和索引，通过 HTTP 访问分包版。

```sh
python tools/bundles.py ../pages-plan.json.gz ../pages --site ../site
```

使用同一卷上的旧版本做增量构建时，将新站放在空目录。先生成资源清单与索引，再按清单复用内容完全一致的旧包和单图。下例假设新版本的完整站在 `../new/site/`，旧版在 `../old/`。

```sh
python build.py --from-site ../new/site --media plan --browse-packs --previous-plan ../old/pages-plan.json.gz --dest ../new/pages
python tools/bundles.py ../new/pages-plan.json.gz ../new/pages --site ../new/site --reuse ../old/pages --link-singles
python tools/verify.py ../new/pages
```

只发布生成完整并通过校验的 `pages/`。不要把 `site/`、清单、日志或源码一起上传。主机须保留 `.bin` 文件的原始字节。对 `index.html` 和 `image.html` 每次重新验证，对 `v/`、`media/` 和 `b/` 设置一年不可变缓存。包内含 `_headers`。分包构建按照 [Pages 免费版的限制](https://developers.cloudflare.com/pages/platform/limits/) 检查 20,000 个文件和单文件 25 MiB 两项上限。构建与浏览无需云账户或对象存储。

有旧分包且本地空间有限时，增量构建的第一条命令可以加 `--keep-gallery-packs`。它会复用仍与原图逐项匹配的图库缩略图包，将常用封面和方法主图另编入小包。部分缩略图字节因此会在新旧分包中各出现一次，目录及计数始终按图号和论文 ID 计算。筛选任务、会刊或年份时，前端从选中条件里找出图数最少的索引，再对结果取交集。

如需重新分配单图包预算，在 `--media plan` 和 `--previous-plan` 后加 `--reselect-singles --singles 8000`。构建器保留仍匹配的多图包，在其余原图中按文件大小降序重选。按实际规模调整预算，完成后核对上传文件数。

保留站点根目录下的 `404.html`。按照 [Pages 静态文件规则](https://developers.cloudflare.com/pages/configuration/serving-pages/)，这样失效的图片和脚本地址会返回 404。发布前可用 `node tools/serve.cjs pages 18947 --no-range` 在本机检查整包响应下的加载和翻页。

## 检查与回退

```sh
python -m pip install -r requirements.txt
python tools/verify.py ../site --decode
python tools/verify.py ../pages --decode
```

验证会遍历媒体、来源、系列及检索分片，核对去重论文数和折叠前图数。检查历史目录时可加 `--detached`，仅使用该版本自身的索引。浏览检查需单独安装 Playwright 和 Chromium，或通过 `CHROME_PATH` 指定现有 Chrome。运行 `node tools/browse.cjs review stage ../site` 会使用临时本机端口 18947，静音运行桌面和移动尺寸检查，结束后关闭临时服务。

若需重建发行包，请在源码目录内准备 `release/<版本>/site/`、`release/<版本>/pages/` 及同级的 `pages-plan.json.gz`。对这两个目录分别运行上述完整解码检查，再用 `python tools/package.py <版本> --offline` 生成源码包、离线 ZIP 和清单。可通过 `--release-root` 指定存放版本目录的路径。脚本会把离线压缩包中的每一项与本站清单比对。

每个发布版本保存在独立目录。回退时将站点目录切回上一个通过校验的完整版本，保留旧版本中的所有资源。建议使用新目录构建分包，避免旧文件占用文件数量额度。

## 手机首屏

先核验 `pages/`，再运行以下命令。首页会带上交互脚本和前三张精选图，宽屏需要的其他缩略图并行加载。

```sh
python tools/pages_entry.py pages dist-deploy
node tools/serve.cjs dist-deploy 18947
```

预览后只发布 `dist-deploy/`。在同一磁盘上使用新目录，原版和部署版通过硬链接共用静态资源。只有 `index.html` 和 `_headers` 独立生成，请一起发布并保留脚本哈希。离线包仍使用原版。

浏览器可直接复用首页 5 分钟。接下来 1 小时内再次访问时，可先显示缓存页面并在后台检查更新。切换版本时保留上版的索引和脚本。

## English

For the [GitHub release](https://github.com/MiniAvatar/LLMImage/releases/latest), extract all `LLMImage-offline-*.zip` files into one folder and open `site/index.html`. Run `python build.py --demo` to build the examples shipped with the source. To rebuild the full site with a matching media directory, run `python build.py --from-site ../site --dest dist --compress`.

The packed edition needs an HTTP server. Use the commands above to build it or restore the bundles from the supplied plan. Serve their bytes unchanged. Deploy the generated site directory alone. Keep each verified release intact so the document root can be switched back as a single operation.

For a faster mobile start, run `python tools/pages_entry.py pages dist-deploy` after verification. Preview the new directory and deploy `dist-deploy/` with its updated HTML and CSP headers together. Use a fresh directory on the same volume. Both copies share unchanged files through hard links.

Browsers can reuse the entry page for five minutes, then show it while checking for updates for up to an hour. Keep the previous scripts and indexes available during deployment.
