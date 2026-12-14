# 設定指南

[回到 README](../README.md) · [本機開發](development.md#本機開發) · [部署與維運](../infra/README.md) · [拆分遷移手冊](migration-split.md)

## 環境變數與憑證

**所有憑證只從環境變數讀取，任何提交的檔案都不得含真實值。**
本機使用 git-ignored 的 `.env`（由 `.env.template` 複製），雲端由 Secret Manager 注入。
`.gitignore`、`.dockerignore`、`.gcloudignore` 均排除 `.env*` 與金鑰檔。
Firestore 不用金鑰檔：Cloud Run 用執行期服務帳號的 ADC，
本機用 `gcloud auth application-default login`。

| 類別 | 變數 |
| --- | --- |
| 機密（Secret Manager） | `LINE_CHANNEL_SECRET`、`LINE_CHANNEL_ACCESS_TOKEN` |
| LIFF | `LIFF_ID`（必要；用於產生聊天室自由輸入後的外部對話入口按鈕 `https://liff.line.me/<LIFF_ID>`。部署環境不寫在 repo，由 Cloud Run 環境變數注入） |
| 儲存 | `BOT_STORE`（`firestore` / `memory`，預設 `firestore`；過渡期未設定時相容讀取舊 `CHAT_STORE`）、`GOOGLE_CLOUD_PROJECT`（`BOT_STORE=firestore` 時必要）、`FIRESTORE_DATABASE`（staging 用 `line-staging`，prod 用 `line-prod`，預設 `(default)`） |
| 校園 REST API | `API_ENDPOINT`（聊天室內的 `@` 指令模組使用，含校巴與 `/transport/*` 校外交通查詢，預設 `https://api.nthusa.tw`；不需另外設定 TDX 憑證或功能開關） |
| 本機 emulator | `FIRESTORE_EMULATOR_HOST`（僅本機使用，不得設在 Cloud Run） |
| 執行環境 | `DEV_MODE`、`PORT` |

每個變數的說明與預設值見 [.env.template](../.env.template)，解析與驗證在 `src/chatbot/core/config.py`；
格式不符時啟動失敗。校外交通資訊（新竹市公車、豪泰 2011、YouBike）共用 `API_ENDPOINT` 透過 NTHU Data API `/transport/*` 取得，無須獨立 TDX 憑證或功能開關（見[校園 API](campus-api.md#交通資訊整合)）。
AI 對話後端、OpenAI、MCP、網頁讀取與 Auth0 相關設定已抽離至 [`chat/`](../chat/README.md)（見 [`chat/.env.template`](../chat/.env.template)）。

## LINE Developers 設定

1. **Messaging API channel**：Channel secret → `LINE_CHANNEL_SECRET`；長期 Channel access token → `LINE_CHANNEL_ACCESS_TOKEN`。
   Webhook URL 設為 `https://<API 網址>/callback`，啟用 Webhook，停用衝突的自動回應與歡迎訊息。
2. **LIFF ID**：`LIFF_ID` 對應指向獨立網頁對話服務（`chat.nthusa.tw`）的 LIFF app，讓聊天室自由輸入能帶入問題與對話金鑰開啟網頁；本服務只組出 LIFF URI，不驗證或處理 LIFF 登入 token。

staging / prod 各自注入 `LIFF_ID` 與金鑰，不寫進 repo。

## Rich Menu

在 repo 根目錄執行本機檢查，確認四張 PNG（2500 × 1000）、熱區、功能 payload 與原生切換 alias。更多頁提供圖書館、學生餐廳、體育場館與宿舍洗衣機；「開發中」區塊沒有互動熱區。Rich Menu dry run 不需要 `LIFF_ID`。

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