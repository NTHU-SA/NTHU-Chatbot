# 繁中與英文驗收

基準為 PR [#63](https://github.com/NTHU-SA/NTHU-Chatbot/pull/63) 合併提交 `c710238`。下表的 action 為 `v=1&a=<action>&lang=zh|en` 中的 `a`。同一列在兩種介面使用相同 action 與查詢值。表內的固定欄名、按鈕、提示、空結果和替代文字均使用當次語言。更新、返回及分頁省略 `displayText`。

## LINE 逐功能驗收

| 入口 | 子功能與 payload | 返回、更新或例外 | 仍可出現的來源原文 |
| --- | --- | --- | --- |
| 常用 → 校園交通 | `transport.open` → `transport.shuttle` → `shuttle.stops(direction)` → `shuttle.arrivals(stop,direction)` | 更新同一站、方向和篩選。換站或方向、`shuttle.timetable` 選 `day=current/weekday/weekend`，交通首頁用 `transport.open`。查無班次顯示該時段狀態。 | 未對應站名、班表附註與機關提供的路線資訊。已知站點用固定代碼查原始名稱。 |
| 接駁車 → 公告、兩份路線圖、NTHUMods | `shuttle.notices`、`shuttle.main_map`、`shuttle.nanda_map`，即時追蹤連結為 URI | 公告空結果、公告卡與路線圖末張均可用 `transport.shuttle` 返回 | 事務組文章標題、日期與連結、官方圖檔內文字、外部追蹤網頁。 |
| 交通 → 新竹市公車 | `transport.city(stop,direction,route)`。選路線用 `choose=1`，分頁另帶 `page` | 無 TDX 時提供備援路線。有即時資料時先套方向，再列路線。更新保留站牌、路線與方向，返回站牌選單。 | TDX 路線名、目的地與官方追蹤連結，來源提供英文時使用其英文。 |
| 交通 → 豪泰 2011、YouBike | `transport.coach(direction,stop)`、`transport.bike(stop)` | 更新與換向沿用當次語言，返回 `transport.open`。檢查無車、停運、過期與零值。 | 公車與自行車資料來源的站名及時間，已知站點使用既有英文顯示名。 |
| 常用 → 校園公佈欄 | `info.open` → `info.jobs`、`info.arts` | 結果與空結果有 `info.open` 返回 | 公告板及文章標題、日期、原文 URI。有英文標題欄位時優先顯示。 |
| 常用 → 校務資訊 | `affair.open` → 課程、助學、社團、南大服務的 URI | 可從 LINE 常用再次開啟，四個原生連結標籤跟隨語言 | 外部網站內容及網站自己的語言選擇。 |
| 常用 → 校園地圖 | `map.open` → `map.location(query)` → 原生位置訊息與地圖 URI | 圖卡與查無地點可用 `map.open` 返回。新版 query 可含空白、Unicode、等號及標點。 | 英文名稱有值時用於顯示，位置地址、查詢名稱及座標使用原始資料。 |
| 常用 → 神奇海螺 | `magic.open` → `magic.story`、`magic.fortune`、`magic.share` | 再聽一則用 `magic.story`，笑話、運勢、分享均可返回 `magic.open`。加好友及分享保留 LINE URI。 | 原生 LINE 分享介面由 LINE 決定語言，邀請文字由 Bot 翻譯。英語笑話沿用笑話庫已收錄的英譯。 |
| 更多 → 圖書館 | `library.open` → `library.spaces`、`library.news(type,page)` | 空間可更新及返回。RSS 下一頁、首頁、空頁重開皆保留分類與語言。預約保留 URI。 | RSS 標題、連結、圖片及空間區域名稱。有英文欄位或已知館名時顯示英文，發佈日期格式跟隨語言。 |
| 更多 → 學生餐廳 | `dining.open` → `dining.random`、`dining.directory(page)` → `dining.building(building_name)`、`dining.days` → `dining.weekend(schedule)` | 再推薦、目錄分頁、換天和返回。空資料可回主選單。原生電話及地圖 URI 保留。 | 建築、區域、店名、營業時間、店家備註及照片。英文 display name 不改變建築查詢值或地圖目標。 |
| 功能選單、使用說明 | `@選單`／`@menu`、`@說明`／`help` → `menu.open`、`help.open` | 功能選單可進交通、公告、校務、地圖、海螺。說明卡提供網頁、分享、功能選單和新手任務。英文說明提供可執行的英文指令。 | 分享或網頁開啟後的外部內容。 |
| 加好友、`@新手 lang=en`、說明卡 | `onboarding.open` → `onboarding.task(n,done)` | 每一步開啟同語言的子功能，並在同語言進度卡保留下一個任務與原 Quick Reply。停用、失敗及空結果保留進度並可重試。完成顯示稱號。 | LINE 顯示名稱。進度保存在按鈕。 |
| 更多 → Web Chat、自由輸入 | 原生 LIFF URI 帶 `lang`。一對一的開啟卡另帶 `q` 和 `s`。 | `liff.state`、Auth0 redirect 和對話重開沿用同源處理。群組開啟卡只帶 `lang`。 | 問題預覽、對話內容、工具資料、官方系所清單及 Auth0／LINE 的服務頁面。 |
| 選單切換、系統訊息、異常 | 原生 `richmenuswitch` 使用四個既有 alias，`from` 表示來源介面語言。 | 切換成功靜默。失敗用來源語言並留在原頁。無效新版按鈕可重開功能選單，查詢異常可原樣重試。 | 錯誤提示由 Bot 提供，原始例外不回傳至 LINE。 |

新版 postback 的有效 `lang` 優先。舊英文卡在切回繁中後仍以英文完成，伺服器不重新綁定 Rich Menu。手打指令或自由文字缺語言時，一對一才會在一秒內讀取綁定的 Rich Menu，查不到走繁中。測試時用未綁定 NTHUSA ID 的 LINE 帳號、兩語系同時查詢、同一 webhook 內多筆事件、舊 `@` 按鈕、舊版 `v=1` 和多字 Unicode 名稱。群組維持既有隱私邊界。

## 390px 與 LIFF

- [Flex 預覽頁](../frontend/flex-preview.html)含兩語系的任務、開啟卡、圖書館第一／最後一頁與市公車故障狀態。選取任一項並點按鈕，檢查標籤與實際 payload。手機 LINE 另需驗證字級、換行及原生 Quick Reply。
- LIFF 語言決策依序使用有效的 `lang`（包括 `liff.state`）、裝置選擇、瀏覽器支援語言、繁中。檢查登入前後、側欄、設定、同意、重試與刪除確認視窗。語言切換後檢查仍回到剛才的對話。
- 用實機從英文 Rich Menu 和同一張自由問答卡開啟兩次。確認登入後保留 `lang=en`、`s` 和含 Unicode 的 `q`。第二次開啟同一個對話，已送出的問題不會重送。繁中做同樣操作，並在群組確認網址沒有 `q` 或 `s`。
- 英文隱私政策是第 4 版草稿的同義翻譯。Hosting 建置從同一個後端版本來源為兩頁蓋版本號。同意版本、資料類別、登入及刪除行為沿用既有流程。

## Staging 順序與回滾

1. 使用 staging 專用環境、LINE channel、LIFF 與 Auth0 設定。保留前一個 Cloud Run revision、Hosting release，以及各 Rich Menu alias 與預設值。先發布可同時接收舊指令及兩代 `v=1` payload 的 webhook，並發布 LIFF 前端。用歷史繁中及英文按鈕確認兩代皆可用。部署流程見[部署與維運](../infra/README.md)。
2. 在工作站注入 staging `LIFF_ID` 後執行 dry run。檢查四張 PNG、熱區、兩個 URI 語言和原生切換方向。切換仍由 LINE 完成。
3. 注入 staging channel 的 `LINE_CHANNEL_ACCESS_TOKEN` 並以全新私有 journal 路徑套用。腳本先記錄舊 alias 與預設值，逐一記錄本次建立的運行識別碼和上傳成功的資產。四張上傳完才切換 aliases 和預設選單。已選用舊資產的帳號可點原生同語言頁籤或切換語言，載入 alias 指向的新資產。
4. 依上表實機走一遍，並確認未綁定帳號、同語言跨頁、語言切換留在同頁、歷史卡與目前 Rich Menu 語言互不影響。用 staging TDX 核對路線、方向、到站、YouBike 三站，以及站名和目的地的實際顯示。實機完成 Auth0、同意及同一對話重開。
5. 上傳或切換半途失敗，使用同一份 journal 執行 `--rollback`。已建立但回應遺失的 menu 可從 LINE 資產名稱的此次執行識別碼找回。回滾可重跑，會恢復 alias 和預設值，保留舊資產及此次建立的資產。確認狀態恢復後，用新的 journal 路徑重試。若 channel 狀態超出 journal 記錄範圍，先核對目前 alias、預設值和帳戶，避免覆蓋後一次發布。
6. 回滾時先還原 Rich Menu。已送出的新版卡片與使用者已切換到的舊資產仍可能存在，保留支援新增 action 的 webhook 可讓歷史按鈕繼續運作。若必須緊急回到合併前的 webhook，新增 action 會提示重開選單。Cloud Run 流量及 Hosting release 回滾依[發版指南](development.md#分支與發版)。

```sh
uv run python -m scripts.rich_menu
uv run python -m scripts.rich_menu --apply /private/path/staging-menu.json
uv run python -m scripts.rich_menu --rollback /private/path/staging-menu.json
```

## 本機驗證結果

| 檢查 | 結果 |
| --- | --- |
| Repo pytest 搭配 Firestore emulator | 598 通過，無跳過，覆蓋率 93.76% |
| `node --test tests/*.test.cjs` | 46 通過，無跳過 |
| `uv run pre-commit run --all-files` | isort、Black、Ruff、uv.lock 通過 |
| Rich Menu dry run 與故障 mock | 四張選單通過檢查。缺 `LIFF_ID` 時提早失敗。模擬建立回應遺失、上傳中斷與切換中斷後，可用 journal 回滾。 |
| 390px Chromium | 12 個 Flex 狀態通過寬度檢查。以模擬登入及 API 驗證英文同意、對話、個人設定、刪除確認及切回繁中。 |

手機 LINE、真實 Auth0 登入、staging TDX 與 Rich Menu 實際套用列為 staging 驗收項目。
