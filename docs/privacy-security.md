# 隱私權與資安

[回到 README](../README.md) · [架構與資料](architecture.md) · [部署與維運](../infra/README.md) · [拆分遷移手冊](migration-split.md)

## LINE Bot 隱私權邊界

本 repository 的純 LINE Messaging API Bot **不蒐集、不建立也不保存個人資料**：

- **零個人資料儲存**：聊天室的 `@` 指令與選單完全不需要登入；後端不查詢、不儲存任何使用者的 LINE `userId`、學號、對話內容或個人化記憶。
- **匿名使用統計**：僅在 Firestore 累計每日全站匿名總數（`usageStats/{YYYY-MM-DD}` 的 `messages`、`postbacks`、`follows`、`unfollows`、`modules.{moduleId}`），不含任何可識別個人身分的欄位。
- **加好友顯示名稱**：使用者加入好友時，後端以 2 秒逾時向 LINE Profile API 取得顯示名稱，僅用來組出當次的雙語歡迎訊息，不存入資料庫也不寫入 log。
- **群組與一對一差異**：群組內只處理 `@` 指令與 `help` 關鍵字，自由文字只回傳**不帶 `q`（問題）與 `s`（session key）**的 LIFF 開啟卡片；一對一聊天自由提問則會將使用者輸入的前 500 字與 `webhook_event_id` 編碼進 LIFF URL（`https://liff.line.me/<LIFF_ID>`），交由獨立的網頁對話服務處理。
- **AI 對話服務隱私權政策**：網頁對話與 AI 個人化、登入同意（`PRIVACY_POLICY_VERSION`）、資料刪除機制已移至 [`chat/`](../chat/README.md) 子專案維護；繁中／英文隱私權政策頁面位於 [`chat/frontend/privacy.html`](../chat/frontend/privacy.html) 與 [`chat/frontend/privacy-en.html`](../chat/frontend/privacy-en.html)，政策版本定義於 [`chat/src/core/privacy.py`](../chat/src/core/privacy.py)。

## 資安重點

- **Webhook 驗簽**：`/callback` 強制驗證 `X-Line-Signature`（`WebhookParser`），缺少或無效簽章一律回 400。
- **HTTP 安全標頭**：所有 API 回應皆由 `src/chatbot/app/middleware.py` 加上 `Content-Security-Policy: default-src 'none'; frame-ancestors 'none'`、`X-Content-Type-Options: nosniff`、`X-Frame-Options: DENY` 與 `Referrer-Policy: strict-origin-when-cross-origin`；`docs_url` / `openapi_url` 等文件端點關閉。
- **資料存取控制**：`firestore.rules` 全部拒絕（`allow read, write: if false`），僅後端服務帳號透過 Admin SDK / ADC 存取各自的 Firestore 資料庫（`line-staging` / `line-prod`）；執行期與部署服務帳號皆採最小權限（見[部署文件](../infra/README.md)）。
- **Log 隱私保護**：`src/chatbot/log.py` 不記錄訊息內容、token 或任何使用者 ID；例外只附加型別名稱（例如 `[RuntimeError]`），並壓低 `httpx` / `httpcore` 的 log 等級避免洩漏請求 URL 細節。
- **並行寫入收尾**：`BackgroundWrites` 在 webhook 回應前以 `drain()` 收尾，失敗只記例外型別，不遺留會被 Cloud Run 暫停的背景工作。
- **供應鏈**：依賴以 `uv.lock` 雜湊鎖定、Docker base image 釘選 digest、GitHub Actions 釘選 commit SHA；Cloud Run 映像與環境變數／Secret 分離管理。

> 若要檢視獨立 AI 對話服務（`chat.nthusa.tw`）的 Auth0 JWT 驗證、訪客短期憑證、Prompt Injection 防護與 `visit_webpage` SSRF 隔離實作，請參閱 [`chat/`](../chat/README.md) 原始碼（`chat/src/app/auth/`、`chat/src/infrastructure/ai/`）。
