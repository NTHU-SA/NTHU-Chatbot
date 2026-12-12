# 清華校園情報員 · Soft Glass

[回到 README](README.md) · [開發指南](docs/development.md) · [校園 API](docs/campus-api.md)

網頁和 LINE 訊息共用「淡紫畫布、白色表面、灰紫動作」的視覺語言。
使用者通常在手機上快速查校園資訊；優先讓標題、資訊、下一步一眼可辨，
而不是把整張卡片塗成高飽和紫色。

## 網站對話介面

前端 CSS 的顏色、字型、字級、間距與圓角一律使用 `frontend/style.css` `:root` 的變數
（深色模式透過 `data-theme` 覆寫顏色變數），不要在規則裡寫死數值。

對話介面採 Soft Glass 風格，主色沿用 richmenu 常用功能頁籤的灰紫色 `#7362a2`，
搭配淡紫白背景與有限的玻璃層次（工具列、側欄、輸入框）。
不支援 `backdrop-filter` 時使用實心表面；深色模式另設對比色票。
新訊息才播放入場動畫，載入歷史訊息不重播；所有動畫回應 `prefers-reduced-motion`。
圖示使用頁內 SVG，不需額外下載字型或圖示套件。

輸入框上方固定顯示 AI 回覆可能出錯的提醒，並以 `aria-describedby` 關聯到輸入欄位。

側欄「外觀」以系統、太陽、月亮三個圖示按鈕選擇跟隨系統、淺色或深色，
預設跟隨系統；選取狀態以 `aria-pressed` 標示。
選擇僅保存在此瀏覽器的 `localStorage`（`nthu-chatbot-theme`），不送到後端；
對話頁與隱私頁共用設定。`frontend/js/theme.js` 在 CSS 載入前套用外觀，
避免手動深色設定閃成淺色；儲存被瀏覽器阻擋時仍可切換，並顯示無法保存的提醒。

桌面版（視窗寬度至少 1024px）常駐展開聊天清單，切換或新增對話不會收合；
較窄視窗保留選單抽屜。聊天在底部時自動跟隨串流回覆、工具卡片與排版高度變化；
往上閱讀歷史訊息時暫停跟隨，回到底部、點「最新」或送出訊息後恢復。

前端的無相依 Node 測試指令見[開發指南](docs/development.md#測試)。

## 色票

| 用途 | 色碼 | 網頁 / Flex 對應 |
| --- | --- | --- |
| 淡紫畫布 | `#F3F1F7` | `--bg` / `background` |
| 白色表面 | `#FFFFFF` | `--surface` / `surface` |
| 標題淡紫底 | `#E9E4F1` | `--canvas-wash` / `tint` |
| 選取狀態 | `#E6E0F0` | `--selected` / `selected` |
| 主色、主要按鈕 | `#7362A2` | `--brand` / `brand` |
| 主要文字 | `#2D2935` | `--text` / `text` |
| 次要文字 | `#696173` | `--muted` / `muted` |
| 分隔線、內層細框 | `#DED9E7` | `--line` / `line` |

預設色票沿用 `frontend/style.css` 的淺色模式。
**所有 LINE Flex 的全域風格設定集中在
`templates/messages/flex_theme.py` 的 `FLEX_THEME`**，共用元件讀取同一個設定。
公車／圖書館 Jinja 模板只負責輸出 builder 的 JSON，不再重複寫色碼、字級或間距。
這份設定控制 LINE Flex；網站本身的淺色／深色外觀仍由 `frontend/style.css` 控制。

## 一次修改所有 Flex

| `FLEX_THEME` 群組 | 控制內容 |
| --- | --- |
| `colors` | 背景、白色表面、標題底、主色、文字、細框 |
| `typography` | `title` 標題、`body` 內文、`caption` 路線標籤、`section` 小標、`value` 數字、`arrival` 到站時間 |
| `spacing` | 標題、內文、footer、內層、資料列 padding，以及群組／項目間距 |
| `radii` | 內層資訊區、資料列、路線標籤的圓角 |
| `components` | 卡片尺寸、通知尺寸、框線粗細、按鈕高度與主／次樣式、附圖比例 |
| `routes` | 紅、綠、藍線的標籤文字、前景色 `ink` 與淡色底 `tint` |

例如，修改 `FLEX_THEME` 定義中的這幾個值即可一起換所有卡片，不必改 AI、
公車、圖書館或任何輪播的個別模板：

```python
FLEX_THEME["colors"]["brand"] = "#4D4480"
FLEX_THEME["typography"]["title"] = "xl"
FLEX_THEME["spacing"]["body"] = "24px"
FLEX_THEME["radii"]["inset"] = "20px"
FLEX_THEME["components"]["button_height"] = "md"
FLEX_THEME["routes"]["blue"]["tint"] = "#E7EEFA"
```

字級／尺寸使用 LINE 支援的值，間距／圓角使用如 `16px` 的合法長度，
按鈕高度為 `sm` 或 `md`。Flex 外框圓角與原生按鈕文字顏色仍受 LINE 限制。
編輯設定檔後重新啟動／部署後端，再重新產生預覽資料；已送出的 LINE 訊息不會被追溯修改。
選單快取會檢查 theme signature，執行中以原物件修改 token 時也不會繼續使用舊風格。
`tests/test_flex_theme.py` 驗證修改全域設定會同步套用到所有 builder、Jinja 模板與快取選單。

## 白玻璃如何跨平台

- **網頁**：白色半透明表面、白色邊緣、有限的背景模糊與柔和陰影；不支援模糊時退回實心白色。
- **LINE Flex**：不支援 CSS `backdrop-filter`、自訂陰影或網站字型。
  使用實心淡紫底、白色資訊區、1px 細框與圓角表達層次，不能宣稱有真實毛玻璃。
- Flex 外框圓角、字型與呈現細節交由 LINE 客戶端決定；不模擬網站深色模式，
  也不使用透明字色來賭聊天室底色。保留足夠對比。

## 卡片規則

標題使用淡紫底，主文字深灰，`lg` 粗體且可換行；一般內文 `sm`，
系統通知也不再用過小的 `xs`。標題和內文 padding 20px、footer 16px。
內層資訊區 padding 16px、圓角 16px、細框 1px；圖書館資料列為 12px padding / 圓角。

主要動作為灰紫底白字，次要動作為灰紫文字按鈕，不混用 LINE 預設綠色。
灰紫小字只放在白色／近白底上，淡紫標題底使用深灰文字，避免對比不足。
每張卡片只有一個主要動作。保留所有 URI、電話、postback、message、
Quick Reply、圖片與原本的資料篩選／分頁行為。
長名稱換行，不用固定列高截斷；零值明確顯示。
輪播每則最多 12 張，選單依 LINE 上限拆則且不重複列出指令別名。

## 各訊息的資訊層級

| 訊息 | 內容與動作 |
| --- | --- |
| AI 入口 | 說明 → 白色問題預覽 → 開啟原 LIFF 對話；保留 `q` / `s` 編碼與截斷限制 |
| 加好友歡迎（新手任務） | 以 LINE 顯示名稱問候（查不到就不帶名字）→ 小型任務卡列出三個任務與「開始任務」按鈕；每做一個任務先回該功能的原本回覆，再接進度卡，三個都做完給稱號「清華通」 |
| 加入／分享情報員 | 用途、LINE ID → 加入好友 → 分享邀請文字；不依賴第三方 QR 圖 |
| 公車／交通 | 雙語入口依序為校園接駁車、新竹市公車、豪泰客運 2011、YouBike；校車流程為方向卡（三條線色塊、國定假日提醒）→ 站點 Quick Reply → 每條線一張到站卡。重新整理等動作只出現在 Quick Reply／footer。 |
| 圖書館空間 | 區域／剩餘數量對齊 → 預約 → 更新 → 回到首頁；`0` 不轉成缺值 |
| 使用說明 | 提問、指令、提醒三段 → 聊天（有 LIFF ID 時） → 加好友 → 分享 |
| 功能選單、餐廳、公告、圖書館消息 | 共用 Flex 輪播；保留原動作與圖片，分頁確認也統一為 Flex |
| 系統通知 | 同色票的小型 `kilo` 卡片，清楚說明問題 |

`library_info.json.jinja` 的既有開館資訊模板也同步更新，
但目前沒有對應的上線指令；預覽展示不代表新增可查開館時間的功能。
Rich Menu 的常用與更多各有 zh、en 兩張圖片。上方第三格切換對應頁的語言，功能格以 postback 指定本次流程的 locale。

## 公車紅、綠、藍線

`@公車`、`@公車/交通` 與 `@公車/transport` 使用同一張交通主選單。
每個功能 postback 都帶有 `lang=zh|en`，格式不符時提示重開選單。
公告內文與校方路線圖仍保留原始來源語言。校車流程以
`templates/messages/bus_message.py` 為唯一 builder 與營運判斷來源，
`transport.py` 不重做班表、停駛或首末班邏輯。

紅線與綠線代表校本部；**依使用者指定，藍色代表南大專車**，
API 的 `nanda_route_1` / `nanda_route_2` 顯示為「藍線 · 南大專車 · 路線一／二」。
這是介面的色彩分類，不宣稱 API 有一條名為藍線的官方路線。
83 號公車是車種，不直接當作藍線；大型／中型車也不能用來推斷紅綠線。

到站回覆是輪播，**每條線一張卡**（該站沒有的線不出現，所以是 1～3 張）。
卡片標題列用該線的淡色底與深色字，標題是短名（紅線／綠線／藍線 · 南大），
預計到站時間用該線的深色強化辨識；白色內層、分隔線與文字層級仍共用主題。
每條線各取最早的 `limit` 班（預設 5，範圍 1～12），不是全部合計：合計的話班次密的線會把其他線整張擠掉。
卡上顯示第一班，其後最多 3 班列在「後續到站」。
`limit` 在本地套用；向 API 一律要 `API_FETCH_LIMIT`（30）班，停駛的濾掉之後才湊得滿。
班次少的線只要在這 30 班內就有卡，排在更後面的仍可能沒有。
要收費的車（例如 83 號市區公車）用 `FLEX_THEME` 的 `warning` 色標籤，不跟一般備註混在灰字裡。

方向卡展示三條線的色塊（藍線標為「藍線 · 南大專車」），並提醒國定假日以學校公告為準
（資料只有平日／假日，國定假日會照平日班表顯示）。上山／下山與站點選擇只放 Quick Reply，
不重複放在卡上；LINE 電腦版也會顯示 Quick Reply。

沒有車時回小卡，說清楚是哪一種：

| 狀態 | 標題 | 下方另一列 | 什麼時候 |
| --- | --- | --- | --- |
| `before_first` | 尚未發車 | 今日首班 HH:MM | 現在早於今日首班 |
| `after_last` | 末班車已過 | 明日首班 HH:MM（明天有車時） | 現在晚於今日末班 |
| `no_service` | 今日無班次 | 明日首班 HH:MM（明天有車時） | 今日時刻表上沒有車，或當天的班次全部停駛 |
| `suspended` | 今日剩餘班次停駛 | 明日首班 HH:MM（明天有車時） | 還有車，但今天剩下的全部停駛 |
| `no_runs` | 沒有班次 | — | 查指定營運日（平日／假日），那天的時刻表是空的 |
| `unknown` | 暫時查不到班次 | —（不推薦明日首班） | 今日首末班查不到，或即時查詢與時刻表對不上 |

首末班另外查整天的時刻表（有快取），並排除當天停駛的班次；查詢失敗時當作不知道，不說成沒有車。

`/buses/schedule?stop=...&details=true` 直接回傳詳細時刻表：
路線取自 `dep_info.line`（`main_red` / `main_green` / `nanda_route_1` / `nanda_route_2`），
發車資訊取自 `dep_info`，到所選站的時間取自頂層的 `arrive_time`（Data API 3.0.1 起），
`stops_time` 只用來列出經過的站。同一次請求取得全部資訊，不再額外查詢或比對路線。
上游依指定站點的到站時間篩選，因此保留已發車但尚未到站的車。
未提供路線時顯示「路線待確認」，不依車型猜測；回應缺少到站時間或格式錯誤時，
由指令處理器記錄錯誤並通知使用者稍後重試，不冒充沒有班次。

### TDX 交通卡片

交通首頁只列四項操作。接駁車頁提供方向查詢、公告、兩張路線圖入口與 NTHUMods。校車到站時間標示「依班表推估／Based on schedule」。

TDX 結果使用白底、深色文字、可換行的對齊欄位及細分隔線。豪泰主線每個方向一張卡，預設先顯示往臺北轉運站。各卡依行車順序列出全部站點，獨立計算各站的下一班。市公車先選站，路線與方向每組取下一班，依 ETA 排序取前八列；選路線可查看其他班次。目的地取自資料來源，缺少時顯示去程或返程。YouBike 以單卡比較四站可借與可還，保留零值，缺漏、過期與停運以文字區別。時間取自顯示列中最早的有效來源時間，以臺灣時間顯示。

更新、換方向及返回放在 Quick Reply，動作攜帶當前語言與篩選條件。次要 Flex 按鈕使用共用 link 樣式，品牌紫作文字色。390px 預覽包括四項交通入口、豪泰兩向、市公車多路線與錯誤、新手任務、LIFF 開啟卡、YouBike 四站，以及圖書館兩語分頁。

## 新手任務

加好友後的歡迎訊息是三個「做一次」的任務：查校車、看圖書館空間、逛學生餐廳。
進度不存在任何地方，已完成的任務編在下一顆按鈕的 postback（`onboarding.task` 的 `n` 和 `done`）；
按下去就算完成，所以按鈕文字是「開始任務」。

- 「開始任務」一律放在卡上，不只放 Quick Reply：Quick Reply 點了別的就消失，
  而 `@新手` 不列在使用說明裡。
- LINE 只顯示最後一則的 Quick Reply。功能回覆若帶 Quick Reply（例如公車的上山／下山），
  搬到最後的進度卡上，否則下一步會被藏起來。
- 一次回覆最多五則；超過時截掉功能回覆的尾巴，進度卡一定保留。
- 顯示名稱只在加好友那一刻用來問候，不保存、不寫進 log；任務按鈕是 postback，稱呼「你」。
- 任務轉跑的指令和直接輸入一樣經過模組停用檢查與使用統計（`CommandEvent.run`）。
  功能沒跑成（停用、找不到指令、發生錯誤，指令處理器回純文字）時不打勾，同一顆按鈕再給一次。
- 進度只在按鈕裡，所以按到舊訊息上的按鈕會從那一步的進度接著走（例如從頭再來一次）；
  不保存狀態下這是預期行為。

## 加好友與分享

加好友固定使用使用者指定的
`https://line.me/R/ti/p/@741vdfol`。
分享使用 LINE 文件列出的 `https://line.me/R/share?text=…`，
將「情報員介紹＋加好友網址」整段 UTF-8 percent-encode。
這會開啟 LINE 分享畫面，由使用者自行選好友並確認，不會自動傳送訊息。
分享的是邀請文字，不是 Flex 卡片，也不包含個人的 AI 問題或 session key。

`@神奇海螺/分享清華校園情報員`、`分享狗狗情報員`、
`分享給好友`、`新增情報員好友` 都通往同一張加入／分享卡片，
保留既有文字指令入口。
例如 `@神奇海螺/分享給好友` 可直接開啟這張卡片。
使用說明也提供分享入口。
LINE URL scheme 以 iOS／Android 為主要支援平台；桌機須另在手機 LINE 驗收。

參考：[LINE URL scheme](https://developers.line.biz/en/docs/messaging-api/using-line-url-scheme/)、
[Flex Message](https://developers.line.biz/en/docs/messaging-api/using-flex-messages/)。

## 預覽與維護

預覽在 `frontend/flex-preview.html`，免登入、免 API 或 LIFF 設定。
從正式 builder／模板產生資料，不另寫一套示意卡片。
產生的資料檔會共用重複的 Flex 子樹，載入時還原為彼此獨立的訊息物件。
公車、餐廳、空間、公告與消息皆為明確標示的假資料；所有預覽按鈕只顯示動作，
不會觸發 webhook 或開啟示例 LIFF。每則訊息的「複製 JSON」複製 `contents`
（單一 bubble 或 carousel），可直接貼到 LINE Flex Simulator；
瀏覽器禁止剪貼簿存取時顯示可選取的 JSON，讓使用者手動複製。
每個範例也可下載完整的 Flex message 陣列，保留 `altText`、Quick Reply 等資訊。
瀏覽器近似排版不是 LINE 官方渲染結果，發布前仍需手機端驗收。

```powershell
uv run python scripts\build_flex_preview.py
uv run python -m http.server 5500 --bind 127.0.0.1 --directory .
# 開啟 http://localhost:5500/frontend/flex-preview.html
uv run pytest tests\test_flex_theme.py tests\test_bus_routes.py tests\test_flex_preview.py tests\test_liff_message.py tests\test_modules.py tests\test_callback.py
```

更改 builder 或模板後，重新產生並一起提交 `frontend/flex-preview-data.js`，
避免文件與預覽落後。網站頁面使用既有 CSS tokens，不增加 UI 套件或字型下載。
LINE Flex 的平台特定尺寸留在 Python／Jinja，不把網站 CSS 單位直接送給 LINE。
Hosting 建置排除 `flex-preview*`，避免把示範資料、未啟用的開館模板與示例 LIFF ID
當成正式頁面發布。
