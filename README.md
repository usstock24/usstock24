# 美股 24 小時觀測站

用台灣時間追蹤四大指數、市值前 20 大個股與每日三報的靜態網站。

網站：https://usstock24.net/（GitHub Pages 自訂網域；DNS 在 Cloudflare，A 紀錄指向 GitHub Pages 的 185.199.108–111.153、`www` CNAME 到 `usstock24.github.io`，皆為 DNS only。舊網址 usstock24.github.io/usstock24 會自動轉址）

## 檔案

| 檔案 | 內容 |
| --- | --- |
| `index.html` | 頁面結構 |
| `css/styles.css` | 樣式 |
| `js/data.js` | 行情快照：快照日期、四大指數日 K、市值前 20、TradingView 代號 |
| `data/reports.json` | **每日三報**（排程會寫入這個檔案） |
| `data/market.json` | **指數卡片與個股表的最新行情**（`scripts/update_market.py` 每小時更新；讀不到時網頁改用 `js/data.js` 快照） |
| `js/app.js` | 圖表、表格、快報播放與 TradingView 小工具 |

## 快報格式（`data/reports.json`）

```json
{
  "updatedAt": "2026-12-04T17:00:00+08:00",
  "reports": [
    {
      "slot": "2026-12-04T17:00:00+08:00",
      "published": "2026-12-04T08:12:00Z",
      "approx": false,
      "source": "來源名稱",
      "url": "https://…",
      "title": "標題",
      "market": "盤勢追蹤",
      "news": "市場新聞",
      "tone": "中性",
      "watch": "觀察重點",
      "narration": {"intro": "開場", "market": "盤面", "news": "新聞", "watch": "觀察重點與免責聲明"}
    }
  ]
}
```

- `slot`：這則快報所屬的整點（台灣時間）；網頁依 `slot` 由新到舊顯示最近 24 則。
- `published`：來源發布時間（UTC）。晚於 `slot` 的快報網頁會略過，避免引用「未來」的新聞。
- `approx`：來源只有相對時間時設為 `true`，網頁會在時間前加「約」。
- `tone`：市場氣氛，`偏多`、`中性` 或 `偏空`，是對盤勢的描述，不是買賣建議。
- `watch`：觀察重點，只描述市場接下來關注什麼，不得出現買入、賣出、加碼、停損等操作用語（程式會檢查）。
- `narration`：短影音旁白稿，四段對應影片四個畫面，合計 140–260 字（約 45 秒），數字同樣會檢查。舊快報沒有這個欄位，網頁播放時改念快報文字。
- 網頁以 `fetch` 讀取這個檔案，所以必須透過網站伺服器開啟（本機請用下方指令），直接雙擊 `index.html` 會讀不到快報。

## 自動產生快報（`scripts/generate_report.py`）

每小時執行一次，流程：

1. 以台灣時間算出這次的整點；該整點已有快報就直接結束（重複執行不會重複產生）。
2. 從 Finnhub 取市場新聞（整點前 6 小時內、最近 24 則沒用過的）與 SPY、QQQ、DIA、SOXX 報價。另從 Yahoo Finance 公開圖表資料（免金鑰、約延遲 10–15 分鐘）取全球行情：台股、日經、韓股、恒生、上證、歐洲斯托克 50、DAX、富時 100、美股期貨（標普、那指、道瓊，近 23 小時交易）、美股四大指數，以及 SPY、QQQ 的盤前盤後價格。單一行情讀不到會略過，不影響快報。
   - 「盤勢追蹤」依整點時段換重點（以紐約時間判斷，自動處理夏令時間）：亞洲時段（台灣 07–15 點）講亞股與台股、歐洲開盤時段講歐股、美股盤前講期貨與盤前 ETF、美股盤中講四大指數、美股收盤後講收盤、盤後與期貨。
   - 美股夜盤（美東 20:00–04:00）沒有免費的個股或 ETF 報價，這段時間以美股期貨代表美股動向。
3. 用 Claude API（`claude-opus-5-5`）寫成固定格式的繁體中文快報。
4. 自動檢查：引用的新聞要在候選清單裡；文中與旁白的每個數字都必須出現在原始新聞或報價中；觀察重點與旁白不得出現買賣建議用語；旁白長度要在 45 秒左右。沒通過會請 Claude 修正一次，仍不通過就不寫入。
5. 通過後寫入 `data/reports.json`（保留最近 48 則，網頁顯示 24 則）。沒有新新聞的整點會略過。
6. 寫入後接著執行 `scripts/make_video.py` 做短影音（約 30 秒），在快報加上 `video`、`videoSeconds`。影片失敗不影響快報，網頁會改用文字播放。加 `--no-video` 可略過。

### 用 Claude 訂閱排程（目前使用，不需 Claude API 金鑰）

Claude 桌面 App 的排程任務「美股觀測站：每小時整點快報」每小時約 45–53 分執行，**提前寫好下一個整點**的快報，由 Claude 寫稿、程式負責抓資料與檢查。網頁只顯示整點已到的快報，整點一到（以及每 5 分鐘）自動重新讀取，不必手動重新整理。若在前半小時執行（例如 App 關閉後補跑），會補產生目前這個整點的快報。流程：

1. `python3 scripts/generate_report.py --prepare`：抓資料、存到 `.cache/pending.json`，印出寫作規則與資料。輸出以 `NOTHING_TO_DO` 開頭表示這個整點不必產生。
2. Claude 依規則把 JSON 寫到 `.cache/answer.json`。
3. `python3 scripts/generate_report.py --answer .cache/answer.json`：檢查通過才寫入 `data/reports.json`。

排程只在電腦開機、Claude App 開著時執行；App 關閉期間錯過的整點會在下次開啟時補跑一次。每次執行都會用到 Claude 訂閱的用量。Finnhub 金鑰放在專案根目錄的 `.env`（`FINNHUB_API_KEY=...`），已列在 `.gitignore`。

### 改用 Claude API（一段模式）

不加 `--prepare` / `--answer` 時，程式會直接呼叫 Claude API 寫稿，適合放在 GitHub Actions 等雲端排程。需要的金鑰：

- `FINNHUB_API_KEY`：到 https://finnhub.io 註冊取得（免費方案）。正式商用前請確認 Finnhub 的授權條款。
- Claude API：本機可執行 `ant auth login`，或設定 `ANTHROPIC_API_KEY`（到 https://platform.claude.com 建立）。

### 執行

```bash
python3 -m pip install -r requirements.txt
```

```bash
FINNHUB_API_KEY=你的金鑰 python3 scripts/generate_report.py --dry-run
```

拿掉 `--dry-run` 就會寫入檔案。不呼叫任何 API 的離線測試（一段模式）：

```bash
python3 scripts/generate_report.py --mock tests/fixtures --now 2026-12-04T18:05:00+08:00 --dry-run
```

`tests/fixtures-bad` 是數字不符的範例，用來確認檢查會擋下錯誤。



1. `snapshot`：改 `date`、`label`。
2. `indexHistory`：每個指數陣列末尾加一列 `["YYYY-MM-DD", 開, 高, 低, 收]`。
3. `stocks`：`[代號, 中文名, 收盤價, 近 7 日 %, 市值（十億美元）, 當日 %]`。

## 短影音（`scripts/make_video.py`）

把一則快報做成 1080×1920 直式影片，輸出到 `videos/YYYY-MM-DD-HHMM.mp4`：

```bash
python3 scripts/make_video.py
```

- 預設做最新一則；`--slot 2026-12-04T18` 指定整點，`--force` 重做已存在的影片，`--voice` 換 macOS 語音（預設 Meijia 美佳）。
- 四個畫面：整點與標題、盤勢追蹤、市場新聞、觀察重點。每段長度依旁白語音實際長度決定，字幕依字數比例分配時間。
- 做好後會在 `data/reports.json` 對應快報加上 `video`（例如 `videos/2026-12-04-1900.mp4`）與 `videoSeconds`，網頁的播放鍵就會播放影片；`videos/` 只保留清單內快報的影片。
- 有 `narration` 旁白稿就念旁白；舊快報沒有時改念快報文字（影片會較長）。
- 畫面樣式在 `video/src/Report.tsx`（Remotion）。第一次使用先在 `video/` 執行 `npm install`；`npm run studio` 可開預覽介面調整版面。
- 需要 macOS、node 與 ffmpeg（`brew install node ffmpeg`）。

## 每日長影片（`scripts/make_longform.py`）

橫式 1920×1080；收盤總整理約 4 分半、一週回顧約 5～7 分鐘。台灣時間 06:53 那次排程製作（排程延遲時 07:15 前都可補做），讓盤後公布的財報新聞來得及寫進去；今天還沒做過才做，預約 07:30 公開：

| 星期 | 系列 | 內容 |
| --- | --- | --- |
| 二～六 | 美股收盤總整理 | 前一晚美股收盤（前一晚美股休市就不做）；週六與台灣假日不講台股觀盤，最後一段改成「週末觀察重點」 |
| 日 | 美股一週回顧 | 上週四大指數漲跌與每日起伏、近 7 日漲跌最大個股、上週大事與週末消息、本週美股及台股看什麼；資料來自 `data/archive.json`（重點時段快報保留 10 天）、上週每天的收盤總整理與最近 48 小時新聞 |
| 一 | 不做 | |

試做指定類型：`python scripts/make_longform.py --kind weekly --now 2026-12-13T06:45:00+08:00`。

- 收盤總整理（2026-12-31 起的新版，`scripts/focus_longform.py`、`video/src/Focus.tsx`）：一支只講一件大事。開場講重點 → 行情 → 發生什麼事 → 為什麼 → 不同看法 → 台股 → 三則快訊 → 今晚看什麼。`FOCUS_FROM` 改成 None 就回到舊版；新版做不出來時會自動改用舊版並開 Issue 通知。
- 一週回顧與舊版收盤總整理：開場 → 四大指數（近 2 個月走勢）→ 大型股漲跌 → 3～5 則重點新聞 → 今天美股及台股看什麼 → 總結、免責聲明與訂閱口播。
- 資料：data/market.json、前一天的快報、最近 12 小時的新聞與全球行情；數字都要能在資料裡找到，否則請 Claude 修改（最多 5 次）。
- 上傳 YouTube：預約 07:30 公開、通知訂閱者、附章節與自動產生的縮圖（Remotion 的 FocusThumb；一週回顧用 LongThumb）。
- 網站：紀錄寫進 `data/longform.json`（含 `series`），網站「每日長影片」區塊顯示已公開的最新一支，按下播放才載入 YouTube。
- 試做（不上傳）：Actions 的「試做長影片（不上傳）」。

## 指數卡片與個股表（`scripts/update_market.py`）

每小時排程執行 `generate_report.py --prepare` 時會先跑這支程式（即使該整點不必寫快報），從 Yahoo Finance 公開圖表資料（免金鑰、約延遲 15 分鐘）更新 `data/market.json`：四大指數近 3 個月日 K、市值前 20 大個股的最新價、當日與近 7 日漲跌。免費資料沒有市值，以最新價乘流通股數估算（股數寫在程式的 `SHARES`，由 2026/12/03 市值快照反推）。網頁整點、每 5 分鐘與切回分頁時會重新讀取。手動更新：

```bash
python3 scripts/update_market.py
```

## 上傳 YouTube Shorts（`scripts/upload_youtube.py`）

自動上傳的整點由 GitHub Variables 的 `YOUTUBE_UPLOAD_HOURS` 決定（沒設定＝重點時段；`all`＝每個整點；也可寫 `7,9,14`；目前設為 `main`），平日全市場休市時 09:00 那則一律上傳。快報做好影片後，會自動以**私人**狀態上傳 YouTube，並**預約在該整點自動公開**；在那之前可到 YouTube Studio 攔下有問題的影片。每日三報都會通知訂閱者。上傳後在 `data/reports.json` 該則加上 `youtube`（影片網址）。想改回手動公開，把 `scripts/upload_youtube.py` 的 `PUBLISH_AT_SLOT` 改成 `False`。

- 第一次：在 Google Cloud 建立 OAuth 用戶端（桌面應用程式），下載成 `.secrets/youtube-client.json`，再執行 `python3 scripts/upload_youtube.py --auth` 登入授權。`.secrets/` 已列在 `.gitignore`。
- 看成效（只能讀，和上傳分開授權）：第一次執行 `python3 scripts/youtube_stats.py --auth`，之後執行 `python3 scripts/youtube_stats.py`，結果存在自己電腦的 `stats/`，不會提交。
- 尚未授權時排程會略過上傳，不影響快報與影片。
- `--print --slot 2026-12-08T07` 只印出標題與說明，可用於手動上傳。
- Google 規定未通過 API 稽核的專案，API 上傳的影片會被鎖定為私人；通過稽核後把 `PUBLISH_AT_SLOT` 改為 `True`，影片會在整點自動公開。
- 每支上傳約用掉 1,600 單位 API 配額（預設每日 10,000），一天 4 支沒問題。
- 需要：`python3 -m pip install --user google-api-python-client google-auth-oauthlib`。

## Threads 草稿（`scripts/make_threads_draft.py`）

每天早上的快報做好後，寫兩版貼文草稿存到 `data/threads.json`（保留 7 天），手機開 `threads-draft.html` 加一句看法後複製。週日寫「下週重點」那支（9 點還沒做出來就改寫一週回顧）；沒有早上 08:00 快報的日子不寫。只寫草稿，不會自動發文。頁面不放選單、不進 sitemap、設為不索引，但沒有密碼，知道網址就能看。要立刻重寫：Actions 手動執行「整點快報」並勾選 Threads。

## 即時行情

- 主圖表與「即時報價」分頁使用 TradingView 免費嵌入小工具（報價可能延遲）。
- TradingView 嵌入不提供 SPX、IXIC、DJI、SOX 指數本身，所以用標普 500 CFD、那斯達克 100 CFD、道瓊 30 CFD 與 SOXX ETF 代替。
- 圖表介面使用繁體中文（zh_TW）。在禁止外部腳本的環境（例如 Claude artifact）圖表無法顯示，會改顯示前往 TradingView 的連結；個股表格仍有收盤快照。

## 本機預覽與部署

```bash
cd us-market-watch && python3 -m http.server 8765
```

然後開啟 http://localhost:8765 。平常建議用 `python3 scripts/serve.py`（開啟 http://127.0.0.1:8000/ ）：它要求瀏覽器每次確認檔案是否更新，排程更新行情或程式後不會卡在舊快取。`index.html` 引用 CSS、JS 時加了 `?v=日期`，修改 CSS、JS 後請一併改這個日期。`serve.py` 也支援影片部分下載（Range），網站上的短影音才能停在開場標題畫面當封面。

## 雲端自動執行（GitHub Actions ＋ GitHub Pages）

**每日快報**（`scripts/slots.py`；美股開盤前那支 2026-12-25 起暫停，見 `NIGHT_PAUSED_FROM`）：早上 08:00（07:30 長影片上架後，結尾引導去看）、下午 14:00、美股開盤前（夏令 21:00／冬令 22:00）、週日 08:00「下週重點」（`SUNDAY_FROM`；講下週行事曆裡最重要的一件事），每支約 25～35 秒、只回答一個問題，同時上傳 YouTube 與放在網站。其他整點只更新行情，不寫快報。
- `scripts/quick_short.py`：Claude 選題、寫標題與旁白，並指定畫面要放的行情代號；畫面上的數字、走勢與時間由程式填入。旁白數字要能在資料中找到，漲跌方向也會核對。
- 畫面：`video/src/QuickShort.tsx`（對比卡片、走勢線、漲跌長條三種）。
- 台股收盤價用證交所報價（Yahoo 約慢 20 分鐘）；拿不到收盤價就先不做，下一次排程補做。
- 前一個時段漏做時，下一次排程會自動補。
- 試做：Actions 的「試做快報（不上傳）」，`now` 可填最近 5 天內的時間，會用當時的行情。
- 台股休市日若日曆套件沒收錄，補在 `slots.py` 的 `TAIWAN_EXTRA_CLOSED`（證交所公布新年度行事曆後要更新）。

**準時觸發（Cloudflare Worker）**：GitHub 的定時排程在忙碌時可能延遲或整段沒觸發，所以另外用 Cloudflare Workers 的 Cron Triggers，每小時 45、53 分呼叫 GitHub API 啟動「整點快報」。程式在 `cloudflare/trigger-worker.js`，Worker 需要 `GITHUB_TOKEN`（Secret，只開放本存放庫 Actions 讀寫的細粒度金鑰）。GitHub 自己的排程照常保留當備援；同一整點已做好會自動略過。金鑰名稱 cloudflare-trigger，目前設為不過期；若改設到期日，到期前要重新產生並更新到 Cloudflare。

**休市日規則**（`scripts/generate_report.py` 的 `slot_plan`，用 `exchange_calendars` 判斷）：早上與下午只要美股或其他主要市場有交易就做；美股開盤前那則只在今晚美股有開盤時做；週六 14:00 不做；週日只做 08:00「下週重點」；週一 08:00 固定一則（新聞範圍 60 小時）。日曆套件出問題時照常產生。

`.github/workflows/hourly-report.yml` 每小時 45 分在 GitHub 的雲端機器上執行：更新行情 → Claude API 寫快報並檢查 → ElevenLabs 旁白（v4、原速，聲音 Lucy；換聲音改 GitHub Secret `ELEVENLABS_VOICE_ID`，原本的聲音是 `nyo6ldTkJ5BST1RHbqYb`）做短影音 → 上傳 YouTube（每日三報，預約時間公開）→ 把 `data/` 存回存放庫 → 部署網站到 GitHub Pages。電腦不用開著。

- 影片不放進 git（太大）：每次執行用 Actions 快取保留，快取被清掉時由 `scripts/fetch_videos.py` 從線上網站補回。
- 需要在存放庫 Settings 設定：
  - Secrets：`ANTHROPIC_API_KEY`、`FINNHUB_API_KEY`、`ELEVENLABS_API_KEY`、`ELEVENLABS_VOICE_ID`、`YOUTUBE_CLIENT_JSON`（`.secrets/youtube-client.json` 的內容）、`YOUTUBE_TOKEN_JSON`（`.secrets/youtube-token.json` 的內容）
  - Variables：`SITE_URL`（網站網址，`https://usstock24.net`），可選 `CLAUDE_MODEL`（預設 `claude-opus-5-5`；`claude-sonnet-5-5` 約省一半）
  - Pages → Source 選「GitHub Actions」
- YouTube 授權要先在 Google Cloud 把應用程式改為「正式發布」，否則每 7 天失效，雲端上傳會中斷。
- 雲端開始執行後，請停用 Claude 桌面版的 `us-market-hourly-report` 排程，避免兩邊同時寫入與重複上傳。
- 可在 GitHub 的 Actions 頁面按「Run workflow」手動執行一次測試。

快報中的「市場氣氛」與「觀察重點」僅描述市場狀況，不構成投資建議。

## 每日文章頁（`scripts/build_articles.py`）

長影片做好時，通過檢查的旁白稿會存成 `data/articles/日期.json`；每次部署再產生 `/daily/日期/` 文章頁、`/daily/` 清單、首頁「每日文章」區塊，並列入 sitemap。文章全部保留。內容有錯時直接改那一天的 JSON 再部署。流量統計用 Cloudflare Web Analytics，識別碼放在 repo variable `CF_ANALYTICS_TOKEN`，沒設定就不加。

## FB、Threads 發文網頁

`desk/` 是 Cloudflare Worker `usstock24-desk`：登入後看影片、改貼文，按一下把影片和貼文發到 Facebook 粉專、把貼文（可附影片）發到 Threads，並自動留言放連結；答案揭曉後也能一鍵回覆在同一則底下。

- 草稿、連結和影片直接讀網站上的 `data/` 與 `videos/`，每天的製作流程不用另外送資料。改過的文字、發布紀錄和加密後的權杖存在 Worker 的 Durable Object。
- 第一次部署：在終端機執行 `desk/設定發文網頁.sh`（登入 Cloudflare、設定登入密碼）。重跑等於換新密碼與金鑰，FB 和 Threads 要重新連接。只更新程式：`cd desk && npx wrangler@4.177.0 deploy`。
- Threads 權杖 60 天到期，網頁每週自動更新。
- 手機提醒：網頁上按「手機提醒」開啟（iPhone、iPad 要先加到主畫面）。Worker 每 5 分鐘檢查一次，Shorts 一公開就通知（FB 或 Threads 還沒發時），20 分鐘後還沒發再提醒第二次，超過 4 小時不再提醒。
- 測試：`python3 -B desk/test_desk.py`（假的 Facebook 和 Threads，不會真的發文）。
- 使用發文網頁時，`THREADS_AUTO` 保持關閉，不然會和自動發文重複。
