# 架構與資料

[回到 README](../README.md) · [設定指南](configuration.md) · [隱私權與資安](privacy-security.md) · [拆分遷移手冊](migration-split.md)

## 系統資料流

```text
LINE 聊天室 ──webhook──▶ Cloud Run /callback（純 LINE Bot）
                          ├─ @ 指令 → 指令模組（公車 / 餐廳 / 圖書館 / 地圖 / 公告 / 洗衣機 / 體育場館 / 神奇海螺 / 新手任務）
                          │             ├─ NTHU REST API v2 / Data API v3.3.0（api.nthusa.tw，含 /transport/* 校外交通）
                          │             └─ NTHU Mods 深層連結 / 外部官網連結
                          └─ 其他文字 → 回一顆按鈕（open_web_chat），開啟外部獨立網頁對話 LIFF
                                         （https://liff.line.me/<LIFF_ID>；一對一帶 q/s/lang，群組只帶 lang）

Firestore（line-staging / line-prod，僅後端 ADC 存取）
  ├─ usageStats/{YYYY-MM-DD}   每日匿名統計（messages / postbacks / follows / unfollows / modules.*）
  └─ modules/{moduleId}        @ 指令模組停用開關（enabled: false）
```

- **聊天室只做「reply token 一定來得及」的事**；所有自由輸入的 AI 對話、登入與個人資料管理均已抽離至獨立的 [`chat/`](../chat/README.md) 服務（`chat.nthusa.tw`），本服務只負責產生帶 `liff_id` 與查詢參數的入口按鈕。
- **群組隱私邊界**：群組裡只處理 `@` 指令與 `help` 關鍵字，不讀取私人對話；自由文字在群組只回傳不帶 `q` 與 `s` 的 LIFF 開啟卡片。
- **無個人化狀態**：LINE Bot 不查詢、不建立也不儲存任何個人帳號、學號或 LINE `userId`。加好友時僅以 2 秒逾時讀取顯示名稱用於當次歡迎問候，不保存也不寫入 log。
- 輸入「說明」、「help」或 `@說明` 會回使用說明泡泡（指令清單依 `bot_config.yaml` 自動產生）。
- webhook 等事件處理完才回應；非關鍵寫入（聊天室每天的匿名總數）透過 `BackgroundWrites` 與請求並行，回應前以 `drain()` 收尾，不留會被 Cloud Run 暫停的背景工作。

## 目錄結構

```text
main.py                               啟動腳本（將 src/ 加入 sys.path 後執行 chatbot.app:create_app）
bot_config.yaml                       @ 指令模組與中文前綴對照
src/chatbot/
  log.py                              loguru（Cloud Run 上輸出帶 severity 的 JSON）
  core/config.py                      Settings（BOT_STORE / LINE / LIFF / Firestore 設定與啟動驗證）
  core/locale.py                      單次指令／按鈕語系（ContextVar）、雙語文案 COPY 與 CHOICE_TEXT
  app/__init__.py                     create_app()、lifespan 組裝 app.state
  app/background.py                   BackgroundWrites（回應前 drain 並行非關鍵寫入）
  app/middleware.py                   API 安全標頭
  app/routes/base.py                  GET /、GET/HEAD /ping
  app/routes/callback.py              LINE webhook（/callback）與事件分派
  app/handlers/                       聊天室內 @ 指令路由與 postback 解析
  application/services/               ModuleRegistry、UsageStats 介面與記憶體實作
  application/models/transport.py     校巴與校外交通共用站點代碼、顯示名稱與時區
  infrastructure/firebase/            ModuleRegistry 與 UsageStats 的 Firestore 實作
  modules/                            各 @ 指令功能模組（bus / dining / library / map / info / affair / magic / menu / help / onboarding / laundry / sports）
  templates/messages/                 Flex 訊息（含 LIFF 入口泡泡）與共用主題 / builder
  utils/                              NTHU API 客戶端與公告爬蟲
flex-preview/                         Flex 訊息離線預覽頁（不部署上線）
scripts/                              build_flex_preview.py（產生預覽資料）、rich_menu.py（Rich Menu 檢查與套用）
infra/                                環境建置（bootstrap.sh）、監測（monitoring.sh）與各環境設定（非機密）
cloudbuild.yaml                       Cloud Build：建置 staging 映像並更新 nthu-chatbot-staging
cloudbuild.release.yaml               將同一個 commit 的 staging 映像提升為 prod，不重新建置
tests/                                pytest 與 Node 預覽測試（fixture 在 conftest.py，假物件在 fakes.py）
docs/                                 開發、設定、架構、隱私、校園 API 與拆分遷移手冊
design.md                             LINE Flex 設計規範與離線預覽流程
AGENTS.md                             Coding agent 的專案開發指引
pyproject.toml / uv.lock              依賴（執行期、dev、test group）與工具設定 / uv 產生的鎖定檔
.pre-commit-config.yaml               Ruff lint、import 排序、格式與 uv.lock 檢查（本機與 CI 共用）
chat/                                 已抽離的 AI 對話子專案（暫存於此，不由根目錄 CI / Cloud Build 部署）
```

程式沿用 `src/chatbot/{app,application,core,infrastructure}` 分層，並由 `main.py` 與 `Dockerfile`（`PYTHONPATH=/usr/src/app/src`）提供 `chatbot.*` 匯入。
LINE Flex 的主題、互動與預覽規範見 [design.md](../design.md)；獨立的 AI 對話架構、Auth0 身分模型、訪客試用與網頁內文讀取請參閱 [`chat/README.md`](../chat/README.md) 與 `chat/src/`。

## Firestore 資料與儲存介面

Firestore Native mode，由 `infra/bootstrap.sh` 建立；staging 用 `line-staging`，prod 用 `line-prod`，區域建立後不能更換。
`BOT_STORE` 支援 `firestore`（預設）與 `memory`（本機無 GCP 憑證時使用）；為支援 staging 過渡切換，環境未設 `BOT_STORE` 時會相容讀取舊的 `CHAT_STORE`。

| 路徑 | 資料 |
| --- | --- |
| `usageStats/{YYYY-MM-DD}` | 聊天室每天的匿名總數：`messages`、`postbacks`、`follows`、`unfollows`、`modules.{moduleId}`；不含任何使用者識別資料 |
| `modules/{moduleId}` | `enabled: false` 暫停某個 `@` 指令模組（沒有文件代表啟用；每個實例快取 60 秒；沒有管理後台時直接在 Console 開關）。新手任務轉跑的功能也依該功能自己的開關 |

- Firestore rules 設為全部拒絕（`firestore.rules`），只有後端服務帳號透過 Admin SDK / ADC 存取；純 LINE Bot 目前不需要複合索引或 TTL（`firestore.indexes.json` 維持空集合）。
- 若某個 `@` 指令模組在 Firestore 暫時查詢失敗時，`FirestoreModuleRegistry` 會記錄例外型別名稱並 fallback 回先前快取或預設啟用，避免因暫時性資料庫異常中斷 LINE 回覆。

外部工具端點與校園資料格式見[校園 API](campus-api.md)，匿名計數與資安防護見[隱私權與資安](privacy-security.md)。
