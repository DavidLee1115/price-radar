# PriceRadar 价变雷达 — Compare historical pricing pages for SaaS and developer tools.

![CodeRabbit Pro 两期价格及引用入口，未登录桌面 Chrome 截图](docs/media/desktop-coderabbit.png)

## What it does

Search for a product to see which pricing changes a model flagged between captures.<br>
Compare earlier and later prices, then open the source pages to check the wording and billing terms.<br>
Use the pricing matrix to compare up to four products side by side. [Live demo](https://davidlee1115.github.io/price-radar/)

Dates are capture dates from the Wayback Machine, not the vendors' effective dates. Changes are flagged by a model; about 10 examples were hand-checked against the source pages. Corrections welcome via [Issues](https://github.com/DavidLee1115/price-radar/issues).

Current public site: 220 products, 610 captures, 183 comparison intervals, 110 model-flagged changes. Older numbers below refer to the linked frozen snapshot.

PriceRadar 可以回答一个具体问题：同一款 SaaS 的同一档套餐，在两张历史定价页上分别卖多少钱？打开两期来源，核对按年还是按月、按人还是按量。网站免费，无需登录。[打开价变雷达](https://davidlee1115.github.io/price-radar/)

例如，CodeRabbit Pro 在 2024 年 11 月 11 日的页面上是每位开发者月付 15 美元，2025 年 7 月 6 日的页面上是 30 美元。按年付款的折月价分别为 12 美元与 24 美元。要复查这条记录，打开「改价情报流」，筛选涨价、搜索 CodeRabbit，再展开方案对照。[前期原页](https://web.archive.org/web/20241111080531/https://www.coderabbit.ai/pricing) · [后期原页](https://web.archive.org/web/20250706003651/https://www.coderabbit.ai/pricing)

## 这版收录了什么

| 指标 | 已核对数量 | 口径 |
| --- | ---: | --- |
| 产品 | 231 | SaaS 和开发工具，213 款有多期抓取 |
| 快照 | 648 | 日期范围 2024-03-18 至 2026-11-28，包含未能提取该产品套餐的抓取 |
| 公开比较区间 | 191 | 同一产品的两次观察，同一产品可重复出现 |
| 模型标记区间 | 116 | 至少一档变化方案的两侧引文均能在保存的文字中定位；另外 75 个区间未标记 |

观察日期用于界定差异出现的范围，实际生效日和续约条款还需向厂商确认。需要做采购比较时，可在「横向定价矩阵」选最多四款产品并排查看。数据更新时间为 2026-11-29。[冻结版 JSON](https://github.com/DavidLee1115/price-radar/blob/b5cf39d99663cd51291931783d3ba559ade9d94f/data/radar.json) · [统计与抽查过程](docs/AUDIT.md)

## English

PriceRadar is a free historical pricing archive for SaaS and developer tools. Search a product, inspect the earlier and later sources, or compare up to four products side by side. In the English view, choose **Price Increase** and search **CodeRabbit** to see the two billing options for Pro at each date. The interface and flagged summaries are available in English; detailed plan notes and the downloadable brief are mainly in Chinese. [Open PriceRadar](https://davidlee1115.github.io/price-radar/)

The release covers 231 products, 648 captures and 191 comparison intervals. A model flagged 116 intervals for review. A product may have several intervals, and a capture may lack usable pricing. Each flagged interval includes at least one changed plan with source excerpts located on both sides. [Release data](https://github.com/DavidLee1115/price-radar/blob/b5cf39d99663cd51291931783d3ba559ade9d94f/data/radar.json)

## 产品实图与推广素材

这张桌面图适合介绍如何追查旧价。移动端图展示同一例子在简体中文中的方案、两期金额与来源入口；四栏图展示采购对比视图。[手机截图](docs/media/mobile-coderabbit.png) · [四栏截图](docs/media/desktop-four-vendors.png) · [中英文发布稿](docs/LAUNCH_POST.md) · [1200 × 630 分享卡](web/public/og-card.png)

## 使用

静态版提供浏览、筛选、资料展开、方案矩阵和简报下载。[打开免费档案](https://davidlee1115.github.io/price-radar/) · [2026-11-30 发布记录](docs/DEPLOYMENT.md)。动态功能通过本机 Python 服务提供。

1. 使用 Python 3.10+ 和 Node 22.12+。双击 `啟動 PriceRadar.command`，或在 `web` 中执行 `npm ci && npm run build`，再从项目根目录运行 `python3 server/app.py --port 8789`，打开 http://127.0.0.1:8789 。
2. 选择使用本机抽取时，在本项目虚拟环境安装 `pip install -r requirements.txt`。通过本项目的 `.env` 或页面临时输入个人金钥。首次抽取、新文本及历史比对会发送给 OpenAI 并计费。相同最新正文的重复巡检跳过模型。可贴 URL 或纯文本；针对本机代理使用保留测试地址的情形，URL 抓取以 Cloudflare 公共 DNS 解析该公开域名，逐跳验证公开地址。
3. 运行 `python3 server/batch_pipeline.py export-static` 从本机底稿重建静态资料，运行 `python3 -m unittest discover -s server/tests -v` 验证。导出时从已审核的英文摘要中保留对应记录，新采集资料需另补英文摘要。构建或导出只会更改本地文件。

## 来源和使用范围

原站厂商保有页面文字的相关权利。修订后的静态导出不包括整段抓取正文，保留来源网址与能定位到来源的短摘录，每处最多 180 字符。未取得的第三方再分发授权不包含在本项目内。历史副本和批次中间文件保存在本机忽略目录。对外分享时可链接具体来源并引用必要事实；将整库作为商业数据转授仍需另行核查。

The project code is licensed under the [MIT License](LICENSE).
