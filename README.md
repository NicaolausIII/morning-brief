# 全球行業晨報

這是一份個人用的繁體中文財經晨報。每天從全球多個地區的 RSS 和官方公告收集新聞，把同一件事的多篇報導合併成一個事件，再輸出成適合 iPhone 閱讀的靜態網頁。

## 架構

```
config/sources.json   新聞來源設定（可直接編輯）
config/settings.json  生成時間、時區、每期事件數、模型供應商
brief/fetch.py        抓取並解析 RSS / Atom / RDF
brief/collect.py      收集：寫入 SQLite，同一網址只存一次；個別來源失敗會記錄原因，然後繼續處理其他來源
brief/classify.py     用關鍵字判斷地區和行業
brief/cluster.py      事件合併：比對標題相似度（專有名詞權重較高），保留事件最早的報導日期
brief/summarize.py    模型摘要：供應商可替換（none / anthropic / openai），結果會快取
brief/build.py        挑選當天事件，輸出網頁要讀的 JSON
brief/run.py          命令列入口
site/                 靜態網頁（index.html / app.js / style.css），資料放在 site/data/
.github/workflows/daily.yml   GitHub Actions：排程、資料庫保存、部署到 GitHub Pages
```

程式只用 Python 3.11 以上的標準函式庫，不需要 `pip install` 任何套件。

## 本機執行

```bash
python3 -m brief.run --force          # 收集新聞，並立刻生成今天的晨報
python3 -m http.server 8000 -d site   # 在瀏覽器開 http://localhost:8000
python3 -m unittest discover tests    # 離線測試：去重、合併、冪等、快取、來源失敗隔離
```

`python3 -m brief.run`（不加 `--force`）是排程模式：每次都會收集新聞，但只在當地時間超過 `publish_time`、而且今天還沒有晨報時才生成。

## 環境變數

範例見 `.env.example`。不設定任何變數也能運作，這時網頁會顯示原文標題、RSS 摘要、來源、時間和連結。

| 變數 | 用途 |
|---|---|
| `LLM_PROVIDER` | `none`（預設）、`anthropic` 或 `openai` |
| `LLM_MODEL` | 模型名稱，填你帳號可用的模型 |
| `ANTHROPIC_API_KEY` / `OPENAI_API_KEY` | 只在伺服器端（GitHub Secrets）讀取，不會出現在網頁裡 |
| `PUBLISH_TIME` | 每天生成時間，預設 `07:00` |
| `BRIEF_TIMEZONE` | 預設 `America/Los_Angeles` |

## 部署到 GitHub（開啟每天自動更新）

1. 在 GitHub 新建一個 **Public** 倉庫，例如 `morning-brief`，把這個資料夾的內容推上去（main 分支）。
2. 到倉庫的 **Settings → Pages**，把 Source 選為 **GitHub Actions**。
3. 到 **Actions** 分頁。如果看到要你啟用 workflow 的提示，按啟用。
4. 點左側的 **daily → Run workflow**，勾選 force，按執行。大約 1–2 分鐘後完成，網址會是 `https://<你的帳號>.github.io/morning-brief/`。
5. 之後每小時會自動執行一次：收集新聞；到了洛杉磯時間 7:00 之後生成當天晨報。關掉網頁、關掉電腦都不影響。

**改生成時間：** 到 Settings → Secrets and variables → Actions → **Variables**，新增 `PUBLISH_TIME`，例如 `06:30`。

**手動重新整理：** 到 Actions → daily → Run workflow。

**之後要接模型：** 在 Variables 新增 `LLM_PROVIDER`（例如 `anthropic`）和 `LLM_MODEL`，再到 **Secrets** 新增對應的 API 金鑰。這一步會產生 API 費用。

### 注意事項
- **網頁是公開的**，任何拿到網址的人都看得到。網頁有 `noindex` 標記，請搜尋引擎不要收錄，但這不是存取控制。內容只有公開新聞的摘要，不包含個人資料。
- 公開倉庫使用標準 GitHub Actions runner 不收費。
- GitHub 的排程可能延遲幾分鐘到半小時。公開倉庫如果長期沒有活動，GitHub 可能會停用排程 workflow；停用前會寄信通知，到 Actions 頁面按一下就能重新啟用。
- 資料庫存在 `data` 分支，每次執行都覆蓋，不累積歷史，倉庫不會越來越大。

## 新聞來源（76 個啟用，2026-11-28 實測全部可抓取）

| 地區 | 官方公告 | 媒體 |
|---|---|---|
| 美洲 | 聯準會、SEC、EIA、FDA、加拿大央行 | TechCrunch、STAT、MercoPress、Rio Times、MINING.COM、OilPrice；公司新聞稿：PR Newswire |
| 歐洲 | 歐洲央行、英格蘭銀行 | The Guardian、BBC、Financial Times（付費牆）、DW、Euronews、法廣中文 |
| 東亞 | 日本銀行 | Nikkei Asia（付費牆）、南華早報（付費牆）、中央社財經、BBC 中文 |
| 南亞及東南亞 | 印度儲備銀行 | Economic Times、The Hindu、CNA |
| 中東 | — | Al Jazeera、The National、Saudi Gazette |
| 非洲 | — | Africanews、Business Daily Africa、Premium Times、Moneyweb |
| 大洋洲 | 澳洲央行 | ABC 澳洲、RNZ |

要新增或停用來源，編輯 `config/sources.json`。每個來源可設定：`kind`（媒體／官方公告／公司新聞稿／聚合轉載）、`paywall`、`general`（綜合新聞來源，只收錄能判斷出行業的條目），以及 `enabled`。

## 目前限制
- 沒有接模型時，英文新聞以原文顯示；中文摘要和「為什麼重要／市場關係／下一步看什麼」的分析需要設定模型。
- 事件合併只比對標題，跨語言的同一事件（例如中央社和 BBC 英文報導同一件事）不會合併。
- 地區和行業用關鍵字判斷，偶爾會分錯；接上模型後會更準確。
- 不顯示股價或行情，因為第一版沒有接入可靠的獨立行情來源。
