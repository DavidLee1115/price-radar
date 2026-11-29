# 價變雷達 · PriceRadar

> 垂直 SaaS 公開定價監控與歷史改價核對局（聚焦 **AI 開發與獨立開發者基礎設施**）。自動對照公開定價頁實時快照與 Wayback Machine 歷史存檔，以紅綠 Diff 呈現漲價、收緊免費版、計費模式轉型與原文引證，並提供一鍵匯出每週改價簡報與即貼即拆工作台。

## 核心特色

- **真實雙期快照與原文引證**：同時保存 Wayback Machine 歷史快照與最新公開定價頁，每條結論均附原文片段（`evidence_quote`）與原始連結供人工核對。
- **SHA-256 指紋防重跑（省額度設計）**：巡檢抓取時先正規化頁面文字並比對雜湊指紋，內容未變動直接跳過 AI 抽取（花費 `US$0`）。
- **結構化方案抽取＋紅綠 Diff**：採用 OpenAI `gpt-6.1-terra`（`reasoning: { effort: "none" }`）Strict Structured Outputs，精準拆解月付／年付折算價、計費單位、免費配額與漲跌百分比。
- **橫向定價矩陣與並排對照**：一覽全賽道計費模式、免費版與入門價，支援勾選 2–4 家競品並排比對完整方案表。
- **即貼即拆實驗台（支援 URL 抓取 / 文字貼上 / BYOK）**：貼上任意公開定價頁網址或全文即可秒拆方案結構、加入監控清單並自動觸發 Diff。
- **每週改價簡報匯出＋繁簡一鍵切換**：一鍵匯出 Markdown 週報，右上角內建 `繁 | 简` 即時切換與本機 API 花費計量表。

## 快速啟動

雙擊根目錄的 `啟動 PriceRadar.command`，或於終端機執行：

```bash
# 1. 編譯前端
cd web && npm install && npm run build && cd ..

# 2. （選用）批次抓取 200+ 家公開定價頁＋多期 Wayback 歷史快照並以 5 折 Batch API 更新資料庫
python3 server/batch_pipeline.py crawl --workers 10
python3 server/batch_pipeline.py extract --dry-run
python3 server/batch_pipeline.py extract --action submit

# 3. 匯出靜態 JSON 供 GitHub Pages 部署
python3 server/batch_pipeline.py export-static

# 4. 啟動本機伺服器（http://127.0.0.1:8789）
python3 server/app.py --port 8789
```

## 測試

```bash
python3 -m unittest discover -s server/tests -v
```
