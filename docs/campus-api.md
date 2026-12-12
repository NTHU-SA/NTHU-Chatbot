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
| 地圖 | `/locations?name=...&fuzzy=true` 模糊搜尋，同一端點不帶參數時列出地點 |
| 公告 | `/announcements` 使用 department / language 篩選；佈告欄名稱在本地篩選，處理 nullable 文章欄位 |
| 系所 | `/directory` 取得單位目錄；對外的 chatbot `/api/departments` 維持不變，只回傳學術單位名稱 |

## 相容性與路線

公車路線代碼為 `main_red`、`main_green`、`nanda_route_1`、`nanda_route_2`，
從詳細時刻表的 `dep_info.line` 直接讀取，不再額外查詢比對路線。
既有 LINE postback 的 `bus_type` / `limits` 仍會轉成新參數。
未提供路線時顯示「路線待確認」，不依車型猜測；缺少到站時間或格式錯誤時，
由指令處理器記錄錯誤並通知使用者稍後重試，不當成沒有班次。
紅／綠／藍路線的介面分類見 [design.md](../design.md#公車紅綠藍線)。

## MCP 工具遷移

AI 公車工具 `get_bus_schedule` 取代 `get_next_buses` 與 `get_bus_stops`，
回應與參數格式由 MCP 動態載入；公車結果不快取。
若部署環境有自訂 `MCP_ALLOWED_TOOLS`，需同步替換舊工具名稱，
或移除此變數以使用新版預設清單。

## 交通資訊整合

LINE Rich Menu 的「校園交通」經 `@公車` 進入唯一的雙語交通選單；`@公車/交通`
與 `@公車/transport` 是同一入口的相容指令。語言以 `lang=zh|en` 沿 postback
保留；舊按鈕沒有語言參數時仍使用中文。所有控制、狀態、錯誤與空結果都有
兩種文案，校方公告與路線圖保留來源語言。

| 功能 | 資料來源與本版範圍 |
| --- | --- |
| 校園公車 | NTHU Data API 班表。以既有 `bus_message` 的方向 → 站點 → 每線一張到站卡呈現；相容舊 `route` / `day` / `bus_type` / `limits` 參數。連假與臨時異動以校方公告為準。 |
| YouBike | TDX `Bike/Station/City/Hsinchu` 與 `Bike/Availability/City/Hsinchu`，以 `StationUID` 合併。北校門、小吃部、台達館及南大校區固定共用一張比較卡。 |
| 新竹市公車 | TDX `Bus/EstimatedTimeOfArrival/City/Hsinchu[/{RouteName}]`，支援校區周邊常用站牌及路線。每個路線方向取下一班，在同卡依 ETA 排序。 |
| 國道客運 | TDX `Bus/EstimatedTimeOfArrival/InterCity/2011` 不限站名，依 `Route/InterCity/2011` 的主線 ID 篩除 2011B／2011C；`StopOfRoute/InterCity/2011` 提供完整站點順序，合併 ETA 後顯示兩個方向的全部站點狀況，並附豪泰乘車及票價資訊。 |

校外資料由 Chatbot 後端直接讀 [TDX 基礎服務](https://tdx.transportdata.tw/api-service/swagger)。
TDX 同時提供三類資料及 OAuth client credentials，作為唯一的即時來源。
[新竹市政府 YouBike 開放資料](https://data.gov.tw/dataset/67781)提供站位，
即時數量採[交通部車位 API](https://data.gov.tw/dataset/177480)。
市府、豪泰與 YouBike 官方頁面提供使用者可直接開啟的備援。
本版延後定位查詢及其他客運路線，oloo 未納入本次涵蓋的公共運具。

校車營運日、首末班、停駛、每條線截斷與沒有車狀態只由 `bus.py` /
`bus_message.py` 計算及呈現；`transport.py` 將既有校車 postback 轉成相同流程。
TDX 卡片只使用 TDX view model，不重解讀校車 API，也不把 83 號的車種或車色
映射成校車紅／綠／藍線。

靜態路線目錄及 YouBike 站位以 cachetools 快取 30 秒；即時 ETA 與可借車位每次重新取得。豪泰路線及其子線名稱均須精確為 `2011`，以該目錄的 `RouteUID`、`SubRouteUID`、`Direction` 三欄比對 ETA。識別不全或 ETA 不可用時直接提示無法從 TDX 取得資料，不顯示可能過時的備援站；正常情況則依 ETA 的 `StopSequence` 排列並顯示主線全部站。市公車若有方向目的地，優先採用；主線可由路線目錄的起訖站名補足，支線避免套用主線目的地。

2026-12-08 已核對公路局 iBus 主線設定。往新竹（201101）與往臺北（201102）均由 TDX ETA 的站序動態呈現，不再只列清華大學、馬偕醫院、新竹轉運站三站。[主線路線頁](https://www.taiwanbus.tw/eBUSPage/Query/QueryResult.aspx?rno=20110)

`tests/test_transport.py::test_coach_mainline_fixture_filters_ids_before_next_arrival` 使用合成 Route／ETA 資料，涵蓋同一母路線、2011B／2011C、重複 ETA、反方向與單站缺值；`test_coach_lists_every_mainline_stop_in_route_order` 核對所有站依站序顯示。staging 需核對上述三個鍵、主支線中英文名稱、站名與站序，以及 `StopStatus`、`EstimateTime`、`SrcUpdateTime`／`UpdateTime`。結果是各站的下一班，沒有車輛位置推算。

### 發布檢查

- [ ] 以獨立的 staging TDX key 驗證三類 API，核對市公車 83／72／73 的停靠站、豪泰 2011 去返程、四個 YouBike 站名及可借／可還數。與[新竹市公車](https://hisatisfy.hccg.gov.tw/ibusWeb/Businfo/rt)、[豪泰站點](https://www.howtai.com.tw/station)及[YouBike 站點地圖](https://www.youbike.com.tw/region/hccg/stations/)比對。
- [ ] 在 staging 手機 LINE 走完雙語流程，驗證舊的 `@公車` 指令、平假日、停駛、首末班、四站 YouBike 欄位對齊、零車位、重新整理、切換方向、返回及外部連結。走「切英文 → Transport → Howtai → 換方向 → Refresh → Back → 切中文」，再點一次歷史交通卡。
- [ ] 在 Cloud Logging 檢查 `Transport query=` 的各功能查詢結果與 `TDX operation=` 的狀態、延遲、逾時和 429。兩種紀錄均為聚合計數來源，不記錄身分；沿用既有公車模組使用統計，個人回訪率暫無量測。核對 [TDX 方案額度](https://tdx.transportdata.tw/)與實際呼叫量。
- [ ] 依[分支與發版流程](development.md#分支與發版)驗收 staging 的 release commit，再用版本 tag 發布。兩環境各自啟用環境變數，必要時將 `TRANSPORT_ENABLED` 設為 `false` 關閉新增入口。

時程（臺灣時間）為 12/6 21:00 雙語 Demo、12/7–8 修正、12/8 23:00 進度會議、
12/9 發文申請、12/12 完成 Release-ready、12/13–16 正式發布及 12/14 21:30 回顧。
