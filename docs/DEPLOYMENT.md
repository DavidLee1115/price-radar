# PriceRadar 公网发布验收

## 2026-12-01 发布材料

正式入口仍为 [PriceRadar](https://davidlee1115.github.io/price-radar/)。发布用的中英文长短文、桌面案例、手机案例和四栏对比实图均见[发布稿](LAUNCH_POST.md)。三个截图取自未登录 Chrome 的真实页面。分享卡和 SEO 元数据已经同步到同一站点，数据与应用脚本沿用 12 月 1 日基线。[本轮 Pages 提交](https://github.com/DavidLee1115/price-radar/commit/080bb901ca025572b715a15ab3fa34fe79f2b38d) · [前版 Pages](https://github.com/DavidLee1115/price-radar/commit/b5cf39d99663cd51291931783d3ba559ade9d94f) · [前版源码](https://github.com/DavidLee1115/price-radar/commit/bfa21357ce61fde6d1139dadcccb2f40eb297bf1)

从标准公网地址重新取回 radar.json，SHA-256 为 `eb314a064ddfe45337231d2e0b0131b26ce3d5f2849a0e7d4de127977bc005dc`；231 款产品、648 份抓取、191 个公开比较区间、116 个候选变化。CodeRabbit Pro 两期回放均返回 HTTP 200，成功重新定位 15 和 30 美元的月付原文。

## 2026-11-30 历史部署


2026-11-30 14:51（台北），未登录 Chrome 首次打开标准分享链接后，页面成功载入 231 家厂商、648 份快照和 116 个候选变化区间。本页记录当时的构建和测量。当前档案的统计见[项目说明](../README.md)。[公开入口](https://davidlee1115.github.io/price-radar/)

## 发布版本

- 从完全独立的临时目录用锁文件执行 npm ci 和生产构建，8 项 Python 测试通过。
- 构建对应的本机源码提交为 `03828768dc8b125f781f8ef4cc04c566dd88501f`。沿用 Pages 原有 gh-pages 根目录，从 `c3b03d1e2b95afc138591916e8a0fc89318d2da2` 快进发布到 `fe279060946ecbaf615b774f0f220a0610f22925`。GitHub Pages API 于 14:50:34 报告该提交构建成功。远端 main 仍为 `1a02a065a455e06abbc4c9ac413cb9b227b71324`，仓库仍为 Public。
- 公网分支仅含构建文件与已有 .nojekyll。发布前检查了打包内容、金钥特征、缓存、原文和证据字段长度。历史 Git 版本的第三方权利不随此次部署改变。

## 公网操作回归

- 卡片默认 116 张，筛选涨价后 17 张，再筛 CodeRabbit 得到一张。展开显示 Pro 的月付每位开发者 15→30 美元与年付折月 12→24 美元。两条实际来源链接返回 200，分别从两次档案回放重读到了相应价格。[前期](https://web.archive.org/web/20241111080531/https://www.coderabbit.ai/pricing) · [后期](https://web.archive.org/web/20250706003651/https://www.coderabbit.ai/pricing)
- 厂商详情能打开三个日期，也能切回最早的方案卡。矩阵实际选中 Amp、Amplitude、Asana、Apify 四列，第五个选择暂时禁用。下载到文件 price-radar-brief-2026-11-29.md，文件正文确有本周 116 项。英文、简体切换均成功。
- 390 像素宽下，矩阵和信息流的整页宽度都是 390，详情抽屉宽 371。静态站实际只显示两个浏览页签，全程未发起付费模型请求，无浏览器页面异常。

## 公网文件比对

逐项从标准公开路径读取响应并与干净构建比较。以下 10 个文件均为 HTTP 200 且 SHA-256 相等。

| 路径 | SHA-256 |
| --- | --- |
| `assets/index-B3mYi6Xi.js` | `d8ce428f8024da0320192c8cb32f9a4ab4f9fcf1471b11878313dbffc576fe82` |
| `assets/index-DKJXfcRi.css` | `589c9625292603ab838dc5dd90ff36ab625049666223144bc81e101be0416e45` |
| `data/brief.json` | `3e53c6ac225f4945589e7077d6f09913b64e394c99f20ccc58062cb383828c17` |
| `data/radar.json` | `b84aa6b78664c478fce753705a405ec25ab83fb2e84f3606536b053aca158a0c` |
| `data/radar_en.json` | `3e58224331fc93b76329e975f86e9b0f5fd00ee13e38b5630489df28b391db90` |
| `data/vendors.json` | `4821cd0cfa2d1bef081084c152afaa7639e4f538789afbf9bf24c0bd0357b8aa` |
| `index.html` | `07b217eb2f00a4c00517f3e81a4b1d6b0b3f6ab4f773fdf224378885f7be974d` |
| `og-card.png` | `d68951924f55ae3bdaf8f9413cef110e28f2fc759cb2f796c0ee8fbc62be5600` |
| `robots.txt` | `54490a1c451ff0e19355e0e1ec35127aa3138d9ba2e23867d47da1c0c54f8097` |
| `sitemap.xml` | `e874657904b5a568ab8bc56ade544510b53c21903f6731e85ac932661dcbeb1b` |
