# 浏览实测

20261230-5635 · 直出版 `2c1d066b238b4d` · 分包版 `34ff55e2aef0c7`

使用 Windows 上的 Chrome 159，静音运行。桌面视口 1440 × 920，手机模拟视口 390 × 844、双倍像素密度和触控。两个版本都在本机通过 HTTP 打开。直出服务器提供预生成的 gzip，分包服务器使用原始文件，并模拟忽略 Range、始终返回整个图片包的情况。限速时下行 10 Mbps、上行 3 Mbps、延迟 55 毫秒。这些数据只反映本机浏览，公网表现要在部署后另测。

## 首页

每个条件取五轮的中位数。每轮从新的浏览器上下文打开，再在同一标签页刷新。请求数和传输量按冷启动时的浏览器资源计时记录统计。首屏就绪指可见图片全部解码后经过两帧，桌面九张、手机三张。时间单位为毫秒，FCP 为首次绘制内容的时间。

| 版本 | 视口 | 网络 | 请求 | 传输 KiB | FCP | 冷启动就绪 | 刷新就绪 |
|---|---|---|---:|---:|---:|---:|---:|
| 直出 | 桌面 | 本机 | 3 | 209.0 | 80 | 290 | 151 |
| 直出 | 桌面 | 限速 | 3 | 209.0 | 212 | 425 | 229 |
| 直出 | 手机 | 本机 | 2 | 102.2 | 68 | 283 | 137 |
| 直出 | 手机 | 限速 | 2 | 102.2 | 204 | 382 | 229 |
| 分包 | 桌面 | 本机 | 3 | 328.1 | 80 | 285 | 151 |
| 分包 | 桌面 | 限速 | 3 | 328.1 | 256 | 494 | 245 |
| 分包 | 手机 | 本机 | 2 | 187.2 | 68 | 265 | 142 |
| 分包 | 手机 | 限速 | 2 | 187.2 | 236 | 439 | 229 |

## 切换视图

在限速条件下，从首页依次切换到以下视图。每行记录一次切换到可见图片加载完成的时间，单位为毫秒。组合筛选可能复用已缓存的索引。

| 视图 | 直出桌面 | 直出手机 | 分包桌面 | 分包手机 |
|---|---:|---:|---:|---:|
| 方法主图 | 436 | 290 | 488 | 336 |
| Poster | 442 | 317 | 514 | 418 |
| PPT | 287 | 164 | 246 | 152 |
| 检索增强 · ACL 2026 · 模型架构 | 444 | 340 | 967 | 714 |
| 2027 年图库 | 445 | 299 | 1156 | 514 |

## 容错和交互

另用 340 和 820 像素宽的视口检查排版。分包版在按范围返回及整包返回时均检查了原图加载。阻断宽屏缩略图脚本后，从手机宽度拉宽到桌面，九张首屏图片仍可显示。四个失效的图片、分包和索引地址均返回 404，用户能从错误页回到首页。

桌面与移动端还检查了中英文检索、DOI 和旧题名、图源和页码、同篇展开、论文频次高低排序、色卡与绘图提示词、PPT 翻页和两页并排比较。离线版额外通过本地文件入口检查。移动端使用浏览器模拟，未在实体手机上计时。

## 复现

在安装 Playwright 的源码目录下执行。每条命令临时使用本机 18947 端口，结果写入 `review/`。使用现有浏览器时，可用 `CHROME_PATH` 指定 Chrome 路径。

```sh
node tools/explore.cjs directTime stage 5 ../site
node tools/explore.cjs packedTime stage 5 ../pages --no-range
node tools/explore.cjs directRoutes stage 0 ../site --routes --limited
node tools/explore.cjs packedRoutes stage 0 ../pages --routes --limited --no-range
node tools/browse.cjs packed stage ../pages --no-range
node tools/browse.cjs ranged stage ../pages --brief
```

## English

These are local Chrome measurements using desktop and emulated phone viewports. Each entry time is the median of five runs. Readiness includes decoding the visible images and waiting for two animation frames. The throttled connection used 10 Mbps down, 3 Mbps up and 55 ms latency. The packed server returned uncompressed files and entire bundles. Each route time is a single observation. Repeat the measurements on the deployed host to account for network distance, CDN caching and compression.
