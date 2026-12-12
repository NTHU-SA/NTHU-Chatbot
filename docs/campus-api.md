# 校園 API

[回到 README](../README.md) · [AI 對話](architecture.md#ai-對話) · [公車介面規範](../design.md#公車紅綠藍線)

## NTHU API v2 遷移

依據 2026-10-05 的 [OpenAPI](https://api.nthusa.tw/openapi.json)（`info.version=2.0.0`）與 MCP 工具清單，
所有校園資料呼叫改用未棄用介面。聊天室內的 `@` 指令使用 REST API，
AI 對話則透過 NTHU Data MCP（預設 `https://api.nthusa.tw/mcp`）查詢。

| 功能 | 端點與資料處理 |
| --- | --- |
| 公車 | `/buses/stops` 取得站點；`/buses/schedule?stop=...&details=true` 回傳 `dep_info`、`stops_time` 與到所選站的頂層 `arrive_time`（Data API 3.0.1 起）。以 `route`（all / main / nanda）篩選，向 API 要固定的 `API_FETCH_LIMIT` 班，使用者的 `limit` 在本地依每條線套用；保留已發車但尚未到站的班次；首末班另查整天時刻表（不帶 `details`） |
| 餐廳 | `/dining` 保留建築與餐廳巢狀格式；以 `schedule` 篩選營業日 |
| 圖書館 | `/libraries/spaces` 保留剩餘數量 0；`/libraries/rss/{rss_type}` 處理空頁與 nullable 連結 |
| 地圖 | `/locations?name=...&fuzzy=true` 模糊搜尋，同一端點不帶參數時列出地點。Quick Reply 的顯示名稱與查詢值依中文／英文介面使用 `name`／`name_en`；英文介面不混入缺少 `name_en` 的地點 |
| 公告 | `/announcements` 使用 department / language 篩選；佈告欄名稱在本地篩選，處理 nullable 文章欄位 |
| 系所 | `/directory` 取得單位目錄；對外的 chatbot `/api/departments` 維持不變，只回傳學術單位名稱 |

## 校巴路線與查詢參數

公車路線代碼為 `main_red`、`main_green`、`nanda_route_1`、`nanda_route_2`，
從詳細時刻表的 `dep_info.line` 直接讀取，不再額外查詢比對路線。
校巴查詢使用 `route` 和 `limit`。API 回傳的 `dep_info.bus_type` 只描述車型。
未提供路線時顯示「路線待確認」，不依車型猜測；缺少到站時間或格式錯誤時，
由指令處理器記錄錯誤並通知使用者稍後重試，不當成沒有班次。
紅／綠／藍路線的介面分類見 [design.md](../design.md#公車紅綠藍線)。

## MCP 工具遷移

AI 公車工具 `get_bus_schedule` 取代 `get_next_buses` 與 `get_bus_stops`，
回應與參數格式由 MCP 動態載入；公車結果不快取。
若部署環境有自訂 `MCP_ALLOWED_TOOLS`，需同步替換舊工具名稱，
或移除此變數以使用新版預設清單。

AI 對話也會連接竹梅活動觀測站（預設 `https://chumei.observe.tw/mcp`），
提供清大與陽明交大公開活動、社團／主辦單位與 iCalendar / RSS 訂閱網址。
此服務使用獨立的 `CHUMEI_MCP_ALLOWED_TOOLS` 白名單，不影響 NTHU Data 工具。
活動欄位來自公開公告與社群貼文，時間與地點仍以主辦單位原始公告為準。

## 交通資訊整合

啟用交通功能後，Rich Menu 的 `transport.open`、文字指令 `@公車` 與 `@transport` 都會開啟交通選單。關閉時，`@公車` 和
`transport.open` 仍提供校巴選單。按鈕以 `lang=zh|en` 延續操作語言。
校方公告與路線圖保留來源語言。

| 功能 | 資料來源與本版範圍 |
| --- | --- |
| 校園公車 | NTHU Data API 班表。以既有 `bus_message` 的方向 → 站點 → 每線一張到站卡呈現；切換方向、站點及班表時保留 `route`、`day`、`time`、`limit` 等適用條件。連假與臨時異動以校方公告為準。 |
| YouBike | TDX `Bike/Station/City/Hsinchu` 與 `Bike/Availability/City/Hsinchu`，以 `StationUID` 合併。北校門、小吃部、台達館及南大校區固定共用一張比較卡。 |
| 新竹市公車 | TDX `Bus/EstimatedTimeOfArrival/City/Hsinchu`，支援校區周邊常用站牌。先選站，再以單張大表依 ETA 排序顯示全部路線與方向；每條路線／方向可開啟新竹通對應頁面。 |
| 國道客運 | TDX `Bus/EstimatedTimeOfArrival/InterCity/2011` 不限站名，依 `Route/InterCity/2011` 的主線 ID 篩除 2011B／2011C；`StopOfRoute/InterCity/2011` 提供完整站點順序，合併 ETA 後顯示兩個方向的全部站點狀況，並附豪泰乘車及票價資訊。 |

校外資料由 Chatbot 後端直接讀 [TDX 基礎服務](https://tdx.transportdata.tw/api-service/swagger)。
TDX 同時提供三類資料及 OAuth client credentials，作為唯一的即時來源。
[新竹市政府 YouBike 開放資料](https://data.gov.tw/dataset/67781)提供站位，
即時數量採[交通部車位 API](https://data.gov.tw/dataset/177480)。
市府、豪泰與 YouBike 官方頁面提供使用者可直接開啟的備援。
本版延後定位查詢及其他客運路線，oloo 未納入本次涵蓋的公共運具。

### NTHU Mods 校園設施深層連結

`@洗衣機` 與 `@體育場館` 是獨立的 LINE 入口。洗衣機會依宿舍附上 `dorm` 深層連結，
體育場館則依場地附上 `facility` 深層連結；資料、即時狀態與詳細操作都留在 NTHU Mods，
Chatbot 不擷取或快取這兩項資料。圖書館與 YouBike 維持各自既有流程。

校巴營運日、首末班、停駛、每條線截斷與沒有車狀態只由 `bus.py` /
`bus_message.py` 計算及呈現。`transport.py` 處理校外交通操作，`arrivals.py`
依 TDX 資料計算到站時間與排序。兩者共用的站點代碼、顯示名及時區見
`src/application/models/transport.py`。83 號的車種或車色不映射成校巴紅／綠／藍線。

### TDX 快取與資料時間

每個後端實例的 `TdxClient` 依路徑和查詢參數快取成功的 GET 結果 **60 秒**，最多 128 筆。
市公車與客運 ETA、路線目錄、沿線站點、YouBike 站位與可借可還數均適用。
同一查詢的並行請求共用一次抓取，空清單也快取。逾時、HTTP 錯誤、無效 JSON 或非物件清單不寫入快取。
OAuth token 另按有效期管理。NTHU 校巴班表沿用原本的快取規則。

一分鐘內按「更新」可能讀到同一批資料。每次回覆都依來源時間重新計算倒數、
檢查五分鐘的資料時效並套用當次語言。卡片前的更新時間取自來源，快取命中不延長期限。

### 路線與站序

豪泰路線及其子線名稱均須精確為 `2011`，以該目錄的 `RouteUID`、`SubRouteUID`、`Direction` 三欄比對 ETA。主線站點依 `StopSequence` 排列，個別站點缺少 ETA 時顯示「無即時資訊」。請求失敗時提示無法取得資料，並保留官方連結。市公車若有方向目的地，優先採用；主線可由路線目錄的起訖站名補足，支線避免套用主線目的地。

新竹通的路線頁使用不透明 token，路線名無法直接拼出網址；`transport.py` 以
新竹市政府[公車動態清單](https://id.hccg.gov.tw/BusStatus)維護路線與方向對照。
班次仍由 TDX 即時取得，沒有對照的新路線退回公車動態清單，而不是顯示失效連結。

2026-12-08 已核對公路局 iBus 主線設定。往新竹（201101）與往臺北（201102）均由 TDX ETA 的站序動態呈現，不再只列清華大學、馬偕醫院、新竹轉運站三站。[主線路線頁](https://www.taiwanbus.tw/eBUSPage/Query/QueryResult.aspx?rno=20110)

`tests/test_transport.py::test_coach_mainline_fixture_filters_ids_before_next_arrival` 使用合成 Route／ETA 資料，涵蓋同一母路線、2011B／2011C、重複 ETA、反方向與單站缺值；`test_coach_lists_every_mainline_stop_in_route_order` 核對所有站依站序顯示。staging 需核對上述三個鍵、主支線中英文名稱、站名與站序，以及 `StopStatus`、`EstimateTime`、`SrcUpdateTime`／`UpdateTime`。結果是各站的下一班，沒有車輛位置推算。

### 發布檢查

- [ ] 以獨立的 staging TDX key 驗證三類 API，核對市公車 83／72／73 的停靠站、豪泰 2011 去返程、四個 YouBike 站名及可借／可還數。與[新竹市公車](https://id.hccg.gov.tw/BusStatus)、[豪泰站點](https://www.howtai.com.tw/station)及[YouBike 站點地圖](https://www.youbike.com.tw/region/hccg/stations/)比對。
- [ ] 在 staging 手機 LINE 走完雙語流程，驗證 `@公車` 與 `@公車/校巴` 指令、平假日、停駛、首末班、四站 YouBike 欄位對齊、零車位、市公車路線連結、重新整理、返回及外部連結。走「切英文 → Transport → Hsinchu City Bus → 選站 → 路線頁 → Back → 切中文」，再從選單開啟中文交通卡。
- [ ] 在 Cloud Logging 檢查 `Transport query=` 的各功能查詢結果與 `TDX operation=` 的狀態、延遲、逾時和 429。兩種紀錄均為聚合計數來源，不記錄身分；沿用既有公車模組使用統計，個人回訪率暫無量測。核對 [TDX 方案額度](https://tdx.transportdata.tw/)與實際呼叫量。
- [ ] 依[分支與發版流程](development.md#分支與發版)驗收 staging 的 release commit，再用版本 tag 發布。兩環境各自啟用環境變數，必要時將 `TRANSPORT_ENABLED` 設為 `false` 關閉新增入口。

時程（臺灣時間）為 12/6 21:00 雙語 Demo、12/7–8 修正、12/8 23:00 進度會議、
12/9 發文申請、12/12 完成 Release-ready、12/13–16 正式發布及 12/14 21:30 回顧。
