# 設定指南

[回到 README](../README.md) · [本機開發](development.md#本機開發) · [部署與維運](../infra/README.md)

## 環境變數與憑證

**所有憑證只從環境變數讀取，任何提交的檔案都不得含真實值。**
本機使用 git-ignored 的 `.env`（由 `.env.template` 複製），雲端由 Secret Manager 注入。
`.gitignore`、`.dockerignore`、`.gcloudignore` 均排除 `.env*` 與金鑰檔。
Firestore 不用金鑰檔：Cloud Run 用執行期服務帳號的 ADC，
本機用 `gcloud auth application-default login`。

| 類別 | 變數 |
| --- | --- |
| 機密（Secret Manager） | `LINE_CHANNEL_SECRET`、`LINE_CHANNEL_ACCESS_TOKEN`、`OPENAI_API_KEY` |
| LIFF | `LIFF_ID`（部署環境不寫在 repo：Cloud Run 環境變數與 repo variable `LIFF_ID_<ENV>`，見 [LINE 頻道設定](../infra/README.md#line-頻道設定不寫在-repo)） |
| Auth0 | `AUTH0_DOMAIN`、`AUTH0_AUDIENCE`、`AUTH0_CLIENT_ID` 為 SPA 設定。前後端共用 `AUTH0_LINE_CONNECTION`（預設 `line`）。後端另設 `AUTH0_MANAGEMENT_DOMAIN`、`AUTH0_M2M_CLIENT_ID`、`AUTH0_M2M_CLIENT_SECRET`，見 [Auth0](../infra/README.md#auth0nthusa-id-登入)。會員登入設定缺漏會阻止啟動，全部留空時會員及訪客 API 停用。 |
| 訪客試用 | `GUEST_DAILY_SESSIONS` 每個 UTC 日全站最多核發的訪客試用數（預設 100，0 停用）。每次試用有 5 次提問，24 小時後到期。 |
| 前端 | `CORS_ALLOWED_ORIGINS`（逗號分隔；只接受 https 網域，本機可用 `http://localhost:<port>`） |
| LLM | `OPENAI_MODEL`、`OPENAI_BASE_URL`（選填，任何 OpenAI 相容端點）、`OPENAI_USE_RESPONSES_API`、`REASONING_SUMMARY`、`MAX_OUTPUT_TOKENS`、`MAX_OUTPUT_CHARS` |
| MCP | `MCP_SERVER_URL`、`MCP_ALLOWED_TOOLS`（NTHU Data）、`CHUMEI_MCP_ENABLED`、`CHUMEI_MCP_SERVER_URL`、`CHUMEI_MCP_ALLOWED_TOOLS`（竹梅活動）、共用 `MCP_TIMEOUT_SECONDS` |
| 校園 REST API | `API_ENDPOINT`（聊天室內的 `@` 指令模組使用，預設 `https://api.nthusa.tw`） |
| 工具與搜尋 | `MAX_TOOL_CALLS_PER_MESSAGE`、`WEB_SEARCH_ENABLED`、`WEB_SEARCH_MODEL`、`WEB_SEARCH_DOMAINS`、`MAX_WEB_SEARCHES_PER_MESSAGE` |
| 隱私權 | 政策版本寫在 `src/core/privacy.py`（不是環境變數；改版時連同 `frontend/privacy.html` 一起改） |
| 儲存 | `CHAT_STORE`（`firestore` / `memory`）、`GOOGLE_CLOUD_PROJECT`、`FIRESTORE_DATABASE`（staging 用 `(default)`，prod 用 `prod`） |
| 本機 emulator | `FIRESTORE_EMULATOR_HOST`（僅本機使用，不得設在 Cloud Run） |
| 執行環境 | `DEV_MODE`、`PORT` |
| 限制 | `HISTORY_WINDOW`、`HISTORY_MESSAGE_CHARS`、`MAX_TOOL_OUTPUT_CHARS`、`MAX_MESSAGE_CHARS`、`DAILY_MESSAGE_LIMIT`、`MAX_AGENT_TURNS`、`TOOL_RESULT_PREVIEW_CHARS`、`ACCOUNT_REUSE_DELAY_SECONDS`（刪除後幾秒才能重新開始，預設 600；staging 設 0） |

每個變數的說明與預設值見 [.env.template](../.env.template)，解析與驗證在 `src/core/config.py`；
格式不符時啟動失敗。
前端本機設定由 `frontend/config.example.json` 複製為 git-ignored 的 `frontend/config.json`。
部署時由 `infra/build_frontend.py` 產生公開設定與 CSP，詳見[部署與維運](../infra/README.md)。

## 網頁讀取與搜尋

`visit_webpage` 與 `nthu_web_search` 是不同工具，前者讀取已知網址的主要內文，後者查詢搜尋結果：

| 工具 | 啟用與範圍 | 共用限制 |
| --- | --- | --- |
| `visit_webpage` | 預設提供，Chat Completions 與 Responses API 都可用；固定只讀 `nthu.edu.tw` 與其子網域的公開 HTTPS HTML，不受 `WEB_SEARCH_ENABLED` / `WEB_SEARCH_DOMAINS` 影響 | 呼叫計入 `MAX_TOOL_CALLS_PER_MESSAGE`，內文受 `MAX_TOOL_OUTPUT_CHARS` 限制 |
| `nthu_web_search` | `WEB_SEARCH_ENABLED=true` 且使用官方 OpenAI + Responses API 才可用；網域由 `WEB_SEARCH_DOMAINS` 限定（預設 nthu.edu.tw），搜尋另計費 | 計入 `MAX_TOOL_CALLS_PER_MESSAGE`，另受 `MAX_WEB_SEARCHES_PER_MESSAGE` 限制 |

`visit_webpage` 沒有獨立的啟用或網域環境變數；不要以搜尋設定放寬其範圍。
內容格式、逾時、下載與解析上限見[網頁內文讀取](architecture.md#網頁內文讀取)。

## 校園活動 MCP

AI 對話預設同時連線 NTHU Data 與竹梅活動觀測站。兩個服務獨立啟動與降級：
任一服務暫時無法連線時，另一服務仍可用；所有 MCP 呼叫都共用 `MAX_TOOL_CALLS_PER_MESSAGE`、
`MAX_TOOL_OUTPUT_CHARS` 與個人化寫入防護。

竹梅 MCP 提供 `search_events`、`get_event`、`search_orgs`、`get_org`、
`get_subscribe_urls` 與 `get_site_info`，預設端點為
`https://chumei.observe.tw/mcp`。活動查詢預設只回未來活動，查詢過去活動必須明確指定。
可用 `CHUMEI_MCP_ENABLED=false` 關閉；網址與工具白名單可分別以
`CHUMEI_MCP_SERVER_URL`、`CHUMEI_MCP_ALLOWED_TOOLS` 覆寫。

## LINE Developers 設定

Messaging API channel、LIFF 所在的 LINE Login channel，以及 Auth0 LINE 連線用的 channel 都要在同一個 **Provider**
（不同 Provider 的 userId 不同，聊天室就對不到綁定的 NTHUSA ID）：

1. **Messaging API channel**：Channel secret → `LINE_CHANNEL_SECRET`；長期 Channel access token → `LINE_CHANNEL_ACCESS_TOKEN`。
   Webhook URL 設為 `https://<API 網址>/callback`，啟用 Webhook，停用衝突的自動回應與歡迎訊息。
2. **LINE Login channel**：新增 **LIFF app**：Endpoint URL `https://<HOSTING_SITE>.web.app/`、Size `Full`、
   Scopes 勾選 `profile`。LIFF ID → `LIFF_ID`。登入不用 LIFF 的 id_token，改走 Auth0 的 LINE 連線
   （設定見 [Auth0](../infra/README.md#auth0nthusa-id-登入)）。

staging / prod 各自注入 LIFF ID 與金鑰，不寫進 repo；更換 LIFF app 時前後端要一起換。各環境的設定位置見
[LINE 頻道設定](../infra/README.md#line-頻道設定不寫在-repo)。

## Rich Menu

在 repo 根目錄執行本機計畫，檢查四張 PNG（2500 × 1000）、熱區、功能 payload 與原生切換 alias。更多頁提供圖書館、學生餐廳、體育場館與宿舍洗衣機；「開發中」區塊沒有互動熱區。Rich Menu dry run 不需要 `LIFF_ID`。

```sh
uv run python -m scripts.rich_menu
```

繁中使用既有 `menu-main`、`menu-more`，英文使用 `menu-main-en`、`menu-more-en`。每個 alias 對應 `data/richmenu/<alias>.png`。切換成功保持靜默；失敗時聊天室提供可讀提示。功能 postback 以 `v=1&a=transport.open&lang=en` 等格式呼叫同一個 dispatcher。語言跟隨該次按鈕操作，未綁定帳號也可使用，按鈕不會變更使用者目前的 Rich Menu。

上線時先發布支援現行 Rich Menu 入口的 webhook，再設定該 LINE 頻道的 `LINE_CHANNEL_ACCESS_TOKEN` 並指定全新的 journal 檔名。腳本只接受純檔名，並將檔案限制在 repo 的 `.rich-menu/` 目錄。以下兩個指令分別用於套用及必要時回滾：

```sh
uv run python -m scripts.rich_menu --apply staging-menu.json
uv run python -m scripts.rich_menu --rollback staging-menu.json
```

腳本先建立四張選單並上傳全部圖檔，記錄先前 aliases、預設及新 ID，才逐一切換 alias，最後設繁中常用為預設。上傳階段失敗時舊入口仍可用；切換中途失敗使用同一份 journal 回滾。保留 journal 與原選單，既有個別綁定仍指向原 ID，可透過原生頁籤切到更新後的 alias。後續需逐批遷移個別綁定並確認完成，才可另行清理舊選單。不同頻道分開保存 journal。

## LINE 交通資訊

`TRANSPORT_ENABLED` 預設為 `false`。staging 的環境設定已設為 `true`，
`infra/bootstrap.sh` 會把 `tdx-client-id` 與 `tdx-client-secret` 以 Secret Manager 注入
`TDX_CLIENT_ID` 與 `TDX_CLIENT_SECRET`。prod 啟用時必須使用獨立的 `-prod` Secret。
Cloud Build 只更新映像，兩個服務的環境設定各自維護。

TDX 查詢結果在各實例[快取 60 秒](campus-api.md#tdx-快取與資料時間)，包含按鈕更新。
TDX 單次請求逾時上限為 5 秒（含取 token，各 HTTP 階段上限 3 秒）。
若 TDX 未設定、暫時無法連線或已達額度，LINE 卡片仍提供官方連結。