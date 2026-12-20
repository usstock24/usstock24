# YouTube 頻道設定

## 頻道名稱
美股觀測站 24H

## 帳號代碼（handle，依序選第一個還能用的）
1. @usstock24（現用）
2. @usstockwatch24h
3. @美股觀測站24H（YouTube 允許中文 handle，但英文較好分享與搜尋）

## 圖片
| 檔案 | 用途 | 尺寸 |
| --- | --- | --- |
| `youtube-avatar.png` | 大頭貼（YouTube 會裁成圓形） | 800 × 800 |
| `youtube-banner.png` | 橫幅；手機與電腦只顯示中央 1546 × 423，電視顯示全圖 | 2560 × 1440 |

重新產生（改 `video/src/Brand.tsx` 後）：

```bash
cd video && npx remotion still src/index.ts Avatar ../brand/youtube-avatar.png && npx remotion still src/index.ts Banner ../brand/youtube-banner.png
```

## 頻道說明（貼到「說明」欄）

用台灣時間追蹤美股，睡醒就知道昨晚發生什麼事。

美股觀測站 24H 整理美股、台股、亞股、歐股與美股期貨的盤勢，搭配當下最重要的市場新聞，用影片說清楚。

【早上 7:30 長影片】
▸ 週二～週六：美股收盤總整理
▸ 週日：美股一週回顧，以及本週美股與台股看點

【每日三報 Shorts】半分鐘講清楚一件事，以及和台股的關係
▸ 07:00（週一 07:30）美股收盤與台股開盤前
▸ 14:00 台股收盤
▸ 21:00（夏令）／22:00（冬令）美股開盤前

📊 行情每小時更新，請到網站：https://usstock24.net/
🧵 Threads（每天一個重點）：https://www.threads.com/@usstock24h
👍 Facebook：https://www.facebook.com/usstock24h

⚠️ 本頻道內容僅描述市場狀況與新聞，不構成任何投資建議，也不推薦買賣特定有價證券。投資前請自行判斷風險。影片旁白使用合成語音，行情資料可能延遲。

## 關鍵字（頻道設定 → 關鍵字）
美股, 美股盤後, 美股收盤, 美股期貨, 台股, 台股收盤, 歐股, 那斯達克, 標普500, 道瓊, 費城半導體, 輝達, 台積電ADR, 財經新聞, 每日盤勢, 美股懶人包

## 播放清單
- 美股收盤與台股開盤前重點（07:00）
- 台股收盤與美股期貨（14:00）
- 美股開盤前重點（夏令 21:00／冬令 22:00）
- 每週美股回顧
- 美股入門
