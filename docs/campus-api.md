# 校園 API

[回到 README](../README.md) · [架構與資料](architecture.md) · [公車介面規範](../design.md#公車紅綠藍線)

## NTHU API v2 遷移

依據 2026-10-05 的 [OpenAPI](https://api.nthusa.tw/openapi.json)（`info.version=2.0.0`），
所有 LINE Bot `@` 指令的校園資料呼叫均改用未棄用 REST 介面。
（AI 對話的 NTHU Data / 竹梅活動 MCP 與 `/directory` 系所查詢已抽離至 [`chat/`](../chat/README.md)。）

| 功能 | 端點與資料處理 |
| --- | --- |
| 公車 | `/buses/stops` 取得站點；`/buses/schedule?stop=...&details=true` 回傳 `dep_info`、`stops_time` 與到所選站的頂層 `arrive_time`（Data API 3.0.1 起）。以 `route`（all / main / nanda）篩選，向 API 要固定的 `API_FETCH_LIMIT` 班，使用者的 `limit` 在本地依每條線套用；保留已發車但尚未到站的班次；首末班另查整天時刻表（不帶 `details`） |
| 餐廳 | `/dining` 保留建築與餐廳巢狀格式；以 `schedule` 篩選營業日 |
| 圖書館 | `/libraries/spaces` 保留剩餘數量 0；`/libraries/rss/{rss_type}` 處理空頁與 nullable 連結 |
| 地圖 | `/locations?name=...&fuzzy=true` 模糊搜尋，同一端點不帶參數時列出地點。Quick Reply 的顯示名稱與查詢值依中文／英文介面使用 `name`／`name_en`；英文介面不混入缺少 `name_en` 的地點。兩張校園地圖原圖與預覽圖統一由 `https://data.nthusa.tw/maps/images/` 提供（見 `src/chatbot/modules/map.py`） |
| 公告 | `/announcements` 使用 department / language 篩選；佈告欄名稱在本地篩選，處理 nullable 文章欄位 |
| 校外交通 | NTHU Data API v3.3.0 起提供 `/transport/city-buses`、`/transport/coaches`、`/transport/youbike`，由伺服器端統一向 TDX 取得並轉為結構化資料（見下方[交通資訊整合](#交通資訊整合)） |

## 校巴路線與查詢參數

公車路線代碼為 `main_red`、`main_green`、`nanda_route_1`、`nanda_route_2`，
從詳細時刻表的 `dep_info.line` 直接讀取，不再額外查詢比對路線。
校巴查詢使用 `route` 和 `limit`。API 回傳的 `dep_info.bus_type` 只描述車型。
未提供路線時顯示「路線待確認」，不依車型猜測；缺少到站時間或格式錯誤時，
由指令處理器記錄錯誤並通知使用者稍後重試，不當成沒有班次。
紅／綠／藍路線的介面分類見 [design.md](../design.md#公車紅綠藍線)。

## 交通資訊整合

Rich Menu 的 `transport.open`、文字指令 `@公車` 與 `@transport` 都會開啟校園交通主選單
（包含校園公車、新竹市公車、豪泰客運 2011 與 YouBike）。按鈕以 `lang=zh|en` 延續操作語言。
校方公告與路線圖保留來源語言。

| 功能 | 資料來源與本版範圍 |
| --- | --- |
| 校園公車 | NTHU Data API 班表（`/buses/stops`、`/buses/schedule`）。以既有 `bus_message` 的方向 → 站點 → 每線一張到站卡呈現；切換方向、站點及班表時保留 `route`、`day`、`time`、`limit` 等適用條件。連假與臨時異動以校方公告為準。 |
| 新竹市公車 | NTHU Data API `/transport/city-buses?stop=...` 回傳 `CityBusStopArrivals` 清單，其 `arrivals` 含 `status`、`estimate_seconds`、`next_bus_time`、新竹通即時動態 `tracking_url`、`source_updated_at` 與 `is_fresh`。支援校區周邊常用站牌（`CITY_STOPS`）；先選站，再依路線分組與 ETA 排序顯示全部路線與方向，每條路線標題與方向列可開啟 `tracking_url` 對應的新竹通即時頁面。 |
| 國道客運 | NTHU Data API `/transport/coaches?route=2011` 回傳 `CoachDirectionArrivals` 清單，API 端已預先篩選主線 `2011`（排除 `2011B`／`2011C` 等支線）並依 `stop_sequence` 排列站點。以雙向輪播顯示「往臺北轉運站」與「往新竹轉運站」兩個方向的全部站點下一班資訊，並附豪泰官方班表及票價連結。 |
| YouBike | NTHU Data API `/transport/youbike` 回傳 `YouBikeStationStatus` 清單；Bot 依 `station_id` 選取固定四個清大站點（`清華大學(北校門)`、`清華大學(小吃部)`、`清華大學(台達館)`、`清華大學(南大校區)`），共用一張比較卡顯示可借／可還數量，並附官方站點地圖與 NTHUMods YouBike 連結。 |

校外交通資料由 Chatbot 後端透過 `nthuapi` 呼叫 **NTHU Data API v3.3.0**（`https://api.nthusa.tw` 的 `/transport/*` 端點，共用 `API_ENDPOINT`），不再直接呼叫 TDX API，也不需設定獨立的交通憑證或功能開關。
上游即時資料源自 [TDX 公共運輸資料](https://tdx.transportdata.tw/)（卡片開場仍標示 TDX 來源與最後更新時間），由 NTHU Data API 統一處理並提供伺服器端快取；市府公車動態、豪泰與 YouBike 官方頁面作為使用者可直接開啟的備援。
本版延後定位查詢及其他客運路線，oloo 未納入本次涵蓋的公共運具。

### NTHU Mods 校園設施深層連結

`@洗衣機` 與 `@體育場館` 是獨立的 LINE 入口。洗衣機會依宿舍附上 `dorm` 深層連結，
體育場館則依場地附上 `facility` 深層連結；資料、即時狀態與詳細操作都留在 NTHU Mods，
Chatbot 不擷取或快取這兩項資料。圖書館與 YouBike 維持各自既有流程。

校巴營運日、首末班、停駛、每條線截斷與沒有車狀態只由 `src/chatbot/modules/bus/bus.py` /
`src/chatbot/templates/messages/bus_message.py` 計算及呈現。`src/chatbot/modules/bus/transport.py`
透過 `nthuapi` 呼叫 `/transport/*` 並處理校外交通操作，`src/chatbot/modules/bus/arrivals.py`
依回傳的結構化欄位計算倒數、發車時刻、時效與排序。校巴與校外交通共用的站點代碼、顯示名及時區見
`src/chatbot/application/models/transport.py`。83 號的車種或車色不映射成校巴紅／綠／藍線。

### 交通資料快取與時效

上游 TDX 資料由 NTHU Data API 伺服器端統一抓取並快取 **60 秒**；Chatbot 端的 `transport.py` 每次查詢皆呼叫 `nthuapi.get(..., cache=False)` 向 NTHU Data API 取得最新批次（HTTP 請求逾時上限 10 秒），不在機器人實例內快取 `/transport/*`。
NTHU 校巴靜態站點與整天時刻表沿用 `nthuapi` 原本的快取規則，`day=current` 即時查詢同樣使用 `cache=False`。

因 NTHU Data API 伺服器端快取 60 秒，一分鐘內按「更新」可能讀到同一批資料。
每次回覆都會依資料內的 `is_fresh` 旗標與 `source_updated_at` 檢查 **5 分鐘**資料時效（`FRESHNESS`）、以當下時間重新計算倒數並套用當次語言；卡片前的最後更新時間取顯示結果中最早的有效 `source_updated_at`（臺灣時間 UTC+8），不以請求時間取代來源時間。若 API 失敗或回應格式不符預期，提示暫時無法取得資料並保留官方連結。

### 路線與站序

- **豪泰客運 2011**：`/transport/coaches?route=2011` 回傳的 `CoachDirectionArrivals` 已由 NTHU Data API 篩選為主線 `2011` 並依 `stop_sequence` 排序（[公路局 2011 主線參考](https://www.taiwanbus.tw/eBUSPage/Query/QueryResult.aspx?rno=20110)）。`arrivals.py` 的 `coach_stop_rows` 依 `stop_sequence` 整理去回程（`direction` `0` 往新竹轉運站、`1` 往臺北轉運站）全部站點並取各站下一班；個別站點缺少即時資料或過期時顯示「無即時資訊」，請求失敗時提示無法取得資料並保留豪泰官方班表與票價連結。
- **新竹市公車**：`/transport/city-buses?stop=...` 回傳 `CityBusStopArrivals` 含各路線與方向的 `arrivals`。若有 `destination`／`destination_en` 優先顯示目的地，缺少時退回方向名稱；同路線兩個方向收在同一組並依最快到站排序。每筆到站資料已由 API 直接附帶新竹通即時動態 `tracking_url`，無須在 Chatbot 端硬編碼路線與方向 token 對照表；缺少 `tracking_url` 時退回新竹市政府[公車動態清單](https://id.hccg.gov.tw/BusStatus)，避免顯示失效連結。
- **YouBike**：`/transport/youbike` 回傳 `YouBikeStationStatus` 清單，依 `station_id` 選取固定四個清大站點（`清華大學(北校門)`、`清華大學(小吃部)`、`清華大學(台達館)`、`清華大學(南大校區)`），區分 `live`（保留 0 車／0 位）、`offline`（站點暫不服務）、`stale`（或超過 5 分鐘未更新）與缺漏狀態（無即時資訊）。

`tests/test_transport.py` 使用合成的 NTHU Data API `/transport/*` 回應驗證上述行為，涵蓋市公車分組排序與 `tracking_url` 連結、豪泰 2011 雙向輪播與 `test_coach_lists_every_mainline_stop_in_route_order`（依 `stop_sequence` 排列全部主線站點）、YouBike 四站零值／停運／過期處理、5 分鐘時效與 `status`（`normal`、`not_departed`、`no_stop`、`last_bus_passed`、`no_service`）／`estimate_seconds`／`next_bus_time` 換算。結果為各站的下一班預估，沒有車輛即時位置推算。

### 發布檢查

- [ ] 在 staging 驗證 NTHU Data API（`API_ENDPOINT`）的 `/transport/city-buses`、`/transport/coaches`、`/transport/youbike` 三類端點，核對市公車 83／72／73 的停靠站、豪泰 2011 去返程、四個 YouBike 站名及可借／可還數。與[新竹市公車](https://id.hccg.gov.tw/BusStatus)、[豪泰站點](https://www.howtai.com.tw/station)及[YouBike 站點地圖](https://www.youbike.com.tw/region/hccg/stations/)比對。
- [ ] 在 staging 手機 LINE 走完雙語流程，驗證 `@公車` 與 `@公車/校巴` 指令、平假日、停駛、首末班、四站 YouBike 欄位對齊、零車位、市公車路線連結、重新整理、返回及外部連結。走「切英文 → Transport → Hsinchu City Bus → 選站 → 路線頁 → Back → 切中文」，再從選單開啟中文交通卡。
- [ ] 在 Cloud Logging 檢查 `Transport query=` 的各功能查詢結果（`ok`／`empty`／`unavailable`）與 `nthuapi` 對 `/transport/*` 的呼叫狀態與錯誤紀錄。紀錄均不含使用者身分；沿用既有公車模組使用統計，個人回訪率暫無量測。
- [ ] 依[分支與發版流程](development.md#分支與發版)與[拆分遷移手冊](migration-split.md)驗收 staging 的 release commit，待確認可切換 prod 後再用版本 tag 發布。若需暫停整個 `@公車`／交通模組，可依[架構與資料](architecture.md#firestore-資料與儲存介面)於 Firestore `modules/bus` 設定 `enabled: false`。
