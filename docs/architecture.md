# 架構與資料

[回到 README](../README.md) · [設定指南](configuration.md) · [隱私權與資安](privacy-security.md)

## 系統資料流

```text
LINE 聊天室 ──webhook──▶ Cloud Run /callback
                          ├─ @ 指令 → 指令模組（公車 / 餐廳 / 圖書館 / 地圖 / 公告…）→ NTHU REST API v2
                          └─ 其他文字 → 回一顆按鈕，開啟 LIFF 並帶入問題（同一顆按鈕永遠回到同一串對話）

對話網頁（Firebase Hosting：frontend/；LINE 裡以 LIFF 開啟，一般瀏覽器也能用）
   │  訪客：試用憑證 → /api/guest（獨立儲存，無個人化工具）
   │  會員：CORS · Authorization: Bearer <Auth0 access token> · X-Auth-Provider: auth0
   │    先檢查 Auth0 登入狀態，沒有時 LINE 走 LINE 連線，瀏覽器顯示登入或訪客體驗
   │    （都是 Authorization Code + PKCE；token 的 sub 是主帳號 user_id）
   ▼
Cloud Run /api/* ──▶ AgentRunner（OpenAI Agents SDK）
   │                  ├─ MCP: NTHU Data（唯讀校園工具）
   │                  ├─ MCP: 竹梅活動觀測站（清交校園活動與單位查詢）
   │                  ├─ 個人化工具：save_profile / remember / forget
   │                  ├─ visit_webpage（只讀 nthu.edu.tw 與其子網域的公開 HTTPS 網頁內文）
   │                  └─ nthu_web_search（選用，只搜設定的校園網域）
   ├─ Firestore：users / identityLookup / conversations / messages / usageStats …
   └─ SSE ──▶ thinking · interim · tool_call_start / end · suggestions · memory · token · done · error
```

- **聊天室只做「reply token 一定來得及」的事**；AI 對話在 LIFF 網頁進行（多個對話、串流、即時顯示正在查什麼）。群組裡只用 `@` 指令，不讀取私人對話。
- **前後端分離**：頁面由 Hosting 的 CDN 提供，頁面的 CSP 設在 Hosting；前端直接以 CORS 呼叫 Cloud Run。不使用 Hosting rewrite 轉到 Cloud Run，因為 rewrite 有 60 秒上限，會切斷較長的 SSE 回覆。
- **身分**：登入只有 Auth0 一條路（LINE 裡也是），access token 簽給這個 API，後端以 JWKS 本地驗證。會員資料以驗證過的主帳號 `sub` 為 key。聊天室不需要登入：LINE userId 綁定了 NTHUSA ID 才對得到人，沒綁定的人不會有任何個人資料。
- 輸入「說明」、「help」或 `@說明` 會回使用說明泡泡（指令清單依 `bot_config.yaml` 自動產生）。
- webhook 等事件處理完才回應；非關鍵寫入（聊天室每天的匿名總數）與請求並行，回應前收尾，不留會被 Cloud Run 暫停的背景工作。

## 目錄結構

```text
main.py / log.py                  啟動腳本；loguru（Cloud Run 上輸出帶 severity 的 JSON）
bot_config.yaml                   @ 指令模組與中文前綴對照
src/core/config.py                Settings（全部從環境變數讀取，格式不符時啟動失敗）
src/app/__init__.py               create_app()、lifespan 組裝 app.state
src/app/routes/callback.py        LINE webhook
src/app/routes/guest.py           /api/guest、短期對話與試用額度
src/app/routes/chat.py            /api/sessions…（LIFF 對話，SSE）
src/app/routes/account.py         /api/me、同意紀錄、個人資料、刪除我的資料
src/app/auth/                     Authenticator（Auth0）、NTHUSA ID → user、LINE 綁定的對應、限流
src/app/middleware.py             API 的安全標頭與 CORS
src/app/handlers/、src/modules/   聊天室內 @ 指令
src/application/                  資料模型；ChatStore / UserStore / ModuleRegistry / UsageStats 介面與記憶體實作；系所名稱正規化
src/infrastructure/ai/            AgentRunner、prompt、個人化工具、網路搜尋、網頁內文、單次執行狀態
src/infrastructure/firebase/      上述介面的 Firestore 實作
templates/messages/               Flex 訊息（含 LIFF 入口泡泡）與共用主題 / builder
frontend/                         LIFF 前端與隱私權政策頁
infra/                            環境建置、監測、前端部署腳本與各環境設定（非機密）
cloudbuild.yaml                   Cloud Build：建置 staging 映像並更新 Cloud Run
cloudbuild.release.yaml           將同一個 commit 的 staging 映像提升為 prod，不重新建置
tests/                            pytest 與 Node 前端測試（Python fixture 在 conftest.py，假物件在 fakes.py）
docs/                             開發、設定、架構、隱私與校園 API 文件
design.md                         網頁與 LINE Flex 設計規範、預覽流程
AGENTS.md                         Coding agent 的專案開發指引
pyproject.toml / uv.lock          依賴（執行期、dev、test group）與工具設定 / uv 產生的鎖定檔
.pre-commit-config.yaml           Ruff lint、import 排序、格式與 uv.lock 檢查（本機與 CI 共用）
```

程式沿用 `src/{app,application,core,infrastructure}` 分層，而不是資訊處開發守則給新專案的
`src/<package>/`：這個 repo 早於守則，搬移會改動所有 import，目前沒有實際好處。
網頁與 LINE Flex 的主題、互動與預覽規範見 [design.md](../design.md)。

## 身分與資料

Firestore Native mode，由 `infra/bootstrap.sh` 建立；staging 用 `(default)`，prod 用 `prod`，
區域建立後不能更換。資料設計原則：
**高頻一起讀的放同一份文件、持續增長的用 subcollection、需要跨 user 查詢的放 top-level、歷史資料保留版本**。

### Auth0 主帳號與 LINE 綁定

本專案中的 NTHUSA ID 指 Auth0 主帳號完整的 `user_id`，由通過驗簽的 access token 的
`sub` 取得。例如 `oauth2|nthu|example`，不截取學號，不讀取 `userid`、`uuid`、
`identities[0].user_id` 或舊的 `https://nthusa.tw/usr`。
從 chat.nthusa.tw 登入不需要先綁 LINE。不同登入方式只要得到相同的 `sub`，就使用同一份資料。
若 Auth0 合併帳號後改用另一個主帳號，原帳號的資料仍留在原主鍵，
詳見[切換主鍵與合併帳號](../infra/README.md#切換主鍵與合併帳號)。

```text
請求 → Auth0Authenticator（X-Auth-Provider: auth0；未知的一律 401）→ NTHUSA ID（+ 綁定的 LINE userId）
     → IdentityService：users/{NTHUSA ID}（沒有就建立），LINE userId 同步到 identityLookup
     → 路由、限流、每日額度、所有資料都只認 NTHUSA ID

webhook → LINE userId → identityLookup/{sha256(line:U…)} → NTHUSA ID（只查詢，沒有就是 None）
```

- 第一次登入以一次原子寫入建立 user 與它的 `identities/nthusa`（`create()`，已存在就失敗）；同一個 ID 同時進來也只會建立一次。
- 後端以唯讀 M2M 呼叫 Management API 的 `GET /api/v2/users/{URL 編碼後的 sub}`，比對主帳號、封鎖狀態與 LINE connection，依 `identities` 同步 `identityLookup`：綁了就對應過來（原本屬於別的 user 就從那邊移除，對方的資料不動），換綁取代，解除就移除；每次變動寫入 `auditLog`。同一個綁定每個實例 60 秒內只同步一次。
- `identityLookup` 的文件 ID 是雜湊值。`users/{uid}/identities/line` 的 `providerUserId` 是 LINE userId，`linked_nthusa_id` 是完整的 Auth0 主帳號 `sub`，與反查索引在同一筆交易更新。主鍵本身可能含學號或 LINE userId（如 `line|U…`），文件路徑與 `userId` 欄位均視為個資。不要寫進 log 或回傳前端。
- 聊天室（webhook）只查詢、不建立：沒有綁定的 LINE 使用者照常使用指令，但不寫入任何個人資料；群組裡的發言者連查詢都不做。使用量只記每天的匿名總數（`usageStats`）。
- 刪除資料後，同一個 NTHUSA ID 要過 `REUSE_AFTER_DELETION`（10 分鐘；staging 以 `ACCOUNT_REUSE_DELAY_SECONDS=0` 關閉）才能重新開始（期間回 403 `account_deleted`）：刪除前已在進行的請求可能晚到，它們靠讀到 deleted 自己撤銷；太快在同一個 key 重建，會讓它們留在新帳號裡。
- Auth0 的環境設定見 [部署文件](../infra/README.md#auth0nthusa-id-登入)。

### 訪客試用

一般瀏覽器沒有可用的 Auth0 工作階段時顯示登入或訪客體驗。LIFF 會先嘗試靜默登入，失敗時走 Auth0 LINE 連線。網頁和 LINE 內建瀏覽器可能使用不同的 Cookie 儲存區。訪客與會員使用不同端點，不能用訪客憑證讀寫會員資料。

1. 訪客同意政策後以 `POST /api/guest` 送出版本號，伺服器核對後發給 256 位元隨機憑證。分頁以 sessionStorage 暫存，儲存被停用時只保留在記憶體。重新整理會用 `GET /api/guest` 取回剩餘次數與訊息。
2. `POST /api/guest/messages` 先檢查憑證、期限和政策版本，用文件版本防止並行覆寫。每次呼叫模型前扣一次，重試也計入。每段最多 5 次，額滿可閱讀已有回覆並登入。會員和訪客共用 SSE 與工具限制，訪客沒有個人化工具。
3. `DELETE /api/guest` 刪除單份試用文件。登入不會匯入訪客對話。試用從建立起算 24 小時，過期立即拒絕，Firestore TTL 非同步清除。
4. 匿名試用無法可靠識別自然人。配額以試用憑證為單位，另有每實例的來源請求限流與跨實例的每日核發上限 `GUEST_DAILY_SESSIONS`，預設 100 份。

### Firestore 路徑

| 路徑 | 資料 |
| --- | --- |
| `guestSessions/{sha256(token)}` | 單段對話及最多 10 則純文字訊息、`used`、`busyUntil`、`policy`、`acceptedAt`、`expiresAt`（TTL 24 小時）。不存會員 ID、個人化資料或明文憑證 |
| `guestBudgets/{YYYY-MM-DD}` | 全站每日核發試用份數，UTC 日界，TTL 2 天 |
| `identityLookup/{sha256(line:U…)}` | 綁定的 LINE → `userId`（NTHUSA ID）、`provider`、`createdAt` |
| `quotaCarryover/{sha256(nthusa:sub)}` | 刪除帳號時保留當日 AI 用量：`day`、`count`、`expiresAt`（TTL 2 天）。同一個 NTHUSA ID 當天重建帳號時沿用，避免以刪除帳號重置每日上限 |
| `users/{uid}` | uid 是完整 Auth0 `sub`。`status`（active / blocked / deleting / deleted；deleted 保留原主鍵及墓碑欄位：`deletedAt`、`expiresAt` TTL）、`displayName`、`pictureUrl`、`createdAt`、`updatedAt`、`lastActiveAt`、`lastConversationId`、`conversationCount` |
| `users/{uid}/identities/{nthusa\|line}` | `providerUserId`、`linkedAt`、`lastLoginAt`、`metadata`（nthusa：`liff`{os、appVersion、language}，前端從 user agent 自報，不參與授權。前端不初始化 LIFF SDK，所以不收 contextType、friendshipStatus 與 contextId） |
| `users/{uid}/consents/{type}_v{version}` | 同意紀錄：`status`（accepted）、`acceptedAt`、`source`；每個版本一份，不覆蓋 |
| `users/{uid}/preferences/{nickname\|department}` | `value`、`source`（user：設定頁；assistant：對話中由 AI 記下）、`updatedAt` |
| `users/{uid}/memory/{m00…m19}` | 使用者要求記住的事：`value`（≤100 字）、`sourceConversationId`、`createdAt`；每則占一個固定格子，以 `create()` 搶空格，並行也不會超過 20 則 |
| `users/{uid}/moduleStates/onboarding` | 首次使用是否已問過稱呼與系所 |
| `users/{uid}/usage/{YYYY-MM-DD}` | 每日 LLM 訊息計數 `count`、`expiresAt`（TTL 8 天） |
| `users/{uid}/auditLog/{id}` | LINE 綁定、解除、同意：`action`、`at`、`expiresAt`（TTL 365 天） |
| `users/{uid}/conversationOrigins/{sha256(origin)}` | LINE 泡泡 → `conversationId` |
| `users/{uid}/conversationCleanup/{cid}` | 已刪除、訊息尚未清完的對話（中斷後下次繼續清） |
| `conversations/{cid}` | `userId`、`channel`、`status`、`title`、`startedAt`、`lastMessageAt`、`messageCount`、`metadata.origin`；每人最多 50 個，超過時刪除最久未更新的 |
| `conversations/{cid}/messages/{mid}` | `role`、`contentType`、`content`、`toolCalls`、`model`、`promptVersion`、`tokenUsage`、`latencyMs`、`createdAt` |
| `usageStats/{YYYY-MM-DD}` | 聊天室每天的匿名總數：`messages`、`postbacks`、`follows`、`unfollows`、`modules`{moduleId}；不含任何使用者識別資料 |
| `modules/{moduleId}` | `enabled: false` 暫停某個 `@` 指令模組（沒有文件代表啟用；快取 60 秒；沒有後台時在 Console 開關）。新手任務轉跑的功能也依該功能自己的開關 |

- 會員每則訊息一份文件；讀取對話與訊息一律比對 `userId`，別人的對話當作不存在。
- `tokenUsage`、`model`、`promptVersion`、`latencyMs` 只存在資料庫供成本與品質分析，不回傳前端。
- 建立對話與首次登入不用「先讀再寫」的交易（多個並行請求會互卡讀鎖升級）：改用 create-only 的 batch 與帶前置條件的刪除。
- 規則（全部拒絕）、複合索引、大型欄位的索引豁免與 TTL 都由 `infra/bootstrap.sh` 依 `firestore.rules`、`firestore.indexes.json` 套用。

## AI 對話

- **串流**：思考摘要（`REASONING_SUMMARY=true`）、呼叫工具前的過場句（移到「過程」卡片）、工具卡片、反問時的快速回覆按鈕（`suggest_replies`），最後才是正式回答。
- **限制**：每則訊息最多 `MAX_AGENT_TURNS` 回合、120 秒逾時、`MAX_TOOL_CALLS_PER_MESSAGE` 次外部呼叫；每人每日 `DAILY_MESSAGE_LIMIT` 則（跨實例，存在 Firestore），單一實例另有突發限流。每次執行的工具次數記在 log（`Agent run finished`）。
- **工具效率**：彼此獨立的查詢在同一步一起發出、並行執行（`parallel_tool_calls`）；兩個 MCP 獨立連線與降級。唯讀、與使用者無關的結果在每個實例內短暫快取（活動與公告 5 分鐘、課程／地點／活動詳情 1 小時；校園公車不快取），快取命中也計次。
- **網路搜尋**（`WEB_SEARCH_ENABLED=true`，預設關閉；需要官方 OpenAI + Responses API；每次搜尋另外計費）：包成我們自己的 `nthu_web_search` function tool，內部以 Responses API 的 web_search 搜尋，`allowed_domains` 只允許 `WEB_SEARCH_DOMAINS`（預設 nthu.edu.tw，含子網域），回傳的來源網址在伺服器端再過濾一次。不直接掛 hosted web search，是為了在搜尋結果進入對話前就能計次並標記「本輪已讀取外部資料」。
- **個人化**：首次同意後會詢問稱呼與系所（可略過）；沒填也沒略過的話，AI 在第一次回答最後問一次。對話中使用者明確說出時，AI 用 `save_profile` / `remember` / `forget` 記下或刪除；系所比對 NTHU API `/directory` 的官方學術單位名稱（只取名稱，不存人員資料）與常見簡稱表，有多個可能時讓使用者選。使用者可在側欄「我的資料」修改或刪除。
- **Prompt 版本**：修改 `src/infrastructure/ai/prompts.py` 的 system prompt 時遞增 `PROMPT_VERSION`；每則回答都會記下版本。

外部工具端點與格式見[校園 API](campus-api.md)，個人化寫入與同意限制見[隱私權與資安](privacy-security.md)。

### 網頁內文讀取

`visit_webpage(url)` 預設提供，Chat Completions 與 Responses API 都可用，不需開啟付費搜尋。
固定只讀取 `nthu.edu.tw` 與其子網域的公開 HTTPS 網頁，不受 `WEB_SEARCH_ENABLED` 或
`WEB_SEARCH_DOMAINS` 影響；相關設定與共用額度見[設定指南](configuration.md#網頁讀取與搜尋)。

使用 Trafilatura 擷取主要內文，去除導覽、頁首頁尾、廣告、留言與 HTML 雜訊，
保留段落、清單與表格文字，不回傳額外 metadata。
內文受 `MAX_TOOL_OUTPUT_CHARS` 限制並標示截斷；不支援 PDF、附件或需登入／JavaScript 的內容，
失敗會明確回報。

下載與解析共用 20 秒上限，下載最多 2 MiB 原始回應資料、3 次重新導向。
解析在獨立程序中執行，逾時或取消時會終止並回收程序，不留下背景解析工作。
呼叫計入 `MAX_TOOL_CALLS_PER_MESSAGE` 的外部工具上限，也會阻擋本輪後續個人化寫入。
prompt 提醒 AI 使用使用者提供或工具查到的確切網址，不送非清大網址、不猜測網址，
也不重複失敗請求；回答時附上讀取的來源連結。
網址、連線與回應的防護見[網頁內文讀取](privacy-security.md#網頁內文讀取)。
