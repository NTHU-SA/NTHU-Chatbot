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

LINE Rich Menu 的「校園交通」經 `@公車` 進入交通資訊。測試時可直接輸入
`@公車/交通` 或 `@公車/transport`，查詢過程保留所選語言。

| 功能 | 資料來源與本版範圍 |
| --- | --- |
| 校園公車 | 沿用 NTHU Data API 班表。可選校本部／南大專車、站點、方向及平假日。「今日」顯示依班表推算的到站時間。連假與臨時異動以校方公告為準。 |
| YouBike | TDX `Bike/Station/City/Hsinchu` 與 `Bike/Availability/City/Hsinchu`，以 `StationUID` 合併。首版提供北校門、台達館及南大校區，另附官方站點地圖。 |
| 新竹市公車 | TDX `Bus/EstimatedTimeOfArrival/City/Hsinchu[/{RouteName}]`，支援校區周邊常用站牌及路線。查詢失敗時可開啟竹塹交通資訊網。 |
| 國道客運 | TDX `Bus/EstimatedTimeOfArrival/InterCity/2011`，支援清華大學、馬偕醫院、新竹轉運站及方向切換，並附豪泰的乘車及票價資訊。 |

校外資料由 Chatbot 後端直接讀 [TDX 基礎服務](https://tdx.transportdata.tw/api-service/swagger)。
TDX 同時提供三類資料及 OAuth client credentials，作為唯一的即時來源。
[新竹市政府 YouBike 開放資料](https://data.gov.tw/dataset/67781)提供站位，
即時數量採[交通部車位 API](https://data.gov.tw/dataset/177480)。
市府、豪泰與 YouBike 官方頁面提供使用者可直接開啟的備援。
本版延後定位查詢及其他客運路線，oloo 未納入本次涵蓋的公共運具。

### 發布檢查

- [ ] 以獨立的 staging TDX key 驗證三類 API，核對市公車 83／72／73 的停靠站、豪泰 2011 去返程、三個 YouBike 站名及可借／可還數。與[新竹市公車](https://hisatisfy.hccg.gov.tw/ibusWeb/Businfo/rt)、[豪泰站點](https://www.howtai.com.tw/station)及[YouBike 站點地圖](https://www.youbike.com.tw/region/hccg/stations/)比對。
- [ ] 在 staging 手機 LINE 走完雙語流程，驗證舊的 `@公車` 指令、平假日、停駛、首末班、零車位、重新整理、切換方向、返回及外部連結。12/6 Demo 留意[新竹城市馬拉松改道](https://hisatisfy.hccg.gov.tw/ibusWeb/Announcement/)及[2011／9003 聯合排班](https://www.howtai.com.tw/115-12-19003)。
- [ ] 在 Cloud Logging 檢查 `Transport query=` 的各功能查詢結果與 `TDX operation=` 的狀態、延遲、逾時和 429。兩種紀錄均為聚合計數來源，不記錄身分；沿用既有公車模組使用統計，個人回訪率暫無量測。核對 [TDX 方案額度](https://tdx.transportdata.tw/)與實際呼叫量。
- [ ] 依[分支與發版流程](development.md#分支與發版)驗收 staging 的 release commit，再用版本 tag 發布。兩環境各自啟用環境變數，必要時將 `TRANSPORT_ENABLED` 設為 `false` 關閉新增入口。

時程（臺灣時間）為 12/6 21:00 雙語 Demo、12/7–8 修正、12/8 23:00 進度會議、
12/9 發文申請、12/12 完成 Release-ready、12/13–16 正式發布及 12/14 21:30 回顧。
