# 清華校園情報員 · NTHU-Chatbot

清華大學學生會的純 LINE Messaging API 校園助理。聊天室裡用 `@` 指令快速查公車、餐廳、圖書館、地圖與公告；
自由提問則回傳開啟獨立網頁對話服務（`chat.nthusa.tw`）的 LIFF 按鈕。

[加入 LINE 好友](https://line.me/R/ti/p/@741vdfol) · [網頁對話](https://chat.nthusa.tw/)

> AI 對話後端、網頁前端與對應的 Firestore 設定已抽離至 [`chat/`](chat/README.md) 子專案（不隨根目錄 CI 與 Cloud Build 部署）。完整拆分與線上切換步驟見[拆分遷移手冊](docs/migration-split.md)。

## 功能與技術

- **校園查詢**：`@` 指令查公車（校巴、新竹市公車、豪泰 2011、YouBike）、餐廳、圖書館、地圖與公告，也提供洗衣機、體育場館的 NTHU Mods 深層連結；輸入「說明」、「help」或 `@說明` 查看依 `bot_config.yaml` 產生的指令清單。群組裡只用 `@` 指令，不讀取私人對話。
- **網頁對話入口**：聊天室自由提問回傳一顆按鈕，開啟外部獨立的網頁對話（`https://liff.line.me/<LIFF_ID>`）；一對一對話保留問題預覽與 `session_key`，群組只帶語系參數。
- **雙語與隱私**：支援繁體中文與英文介面（Rich Menu 切換頁籤與指令／按鈕 `lang`），不保存個人對話紀錄或 LINE 使用者識別資料，僅累計每日匿名總數（`usageStats`）。
- **介面**：LINE Flex 訊息採用 Soft Glass 視覺語言，離線訊息預覽位於 [`flex-preview/`](flex-preview/index.html)。

| 層次 | 技術 |
| --- | --- |
| 後端 | FastAPI on Cloud Run（LINE Messaging API webhook `/callback` 與健康檢查 `/ping`） |
| 校園資料 | NTHU Data API（`api.nthusa.tw`，含校巴與市公車／豪泰／YouBike）、NTHU Mods 深層連結 |
| 資料與設定 | Firestore Native mode（`line-staging` / `line-prod`，僅後端 ADC 存取：`modules` 停用開關與匿名每日計數 `usageStats`） |
| AI 對話子專案 | 已抽離至 [`chat/`](chat/README.md)，待拆出為獨立 repository |

## 快速開始

需要 [uv](https://docs.astral.sh/uv/)；Python 3.15 由 `.python-version` 指定，uv 會自動準備。
在 repo 根目錄執行以下 PowerShell 指令；若已有設定檔，請勿覆蓋：

```powershell
uv sync --locked
uv run pre-commit install
if (-not (Test-Path .env)) { Copy-Item .env.template .env }
```

填入 `.env` 的 `LINE_CHANNEL_ACCESS_TOKEN`、`LINE_CHANNEL_SECRET` 與 `LIFF_ID`（指向獨立網頁對話服務的 LIFF ID）；沒有 GCP 憑證時改用 `BOT_STORE=memory`（資料不保存）。
`.env` 已被 Git 排除，不要提交。

```powershell
uv run main.py                    # API：http://localhost:5000；健康檢查：/ping
```

本機檢視 LINE Flex 離線預覽，可啟動靜態伺服器後開啟 `http://localhost:5500/flex-preview/index.html`：

```powershell
uv run python -m http.server 5500 --bind 127.0.0.1 --directory .
```

LINE 裡測試需要公開 HTTPS 網址與 LINE Developers 設定，詳見
[本機開發](docs/development.md#本機開發)與[LINE 設定](docs/configuration.md#line-developers-設定)。

## 文件索引

| 文件 | 內容 |
| --- | --- |
| [開發指南](docs/development.md) | 本機開發、Firestore emulator、依賴管理、測試、CI、PR 與發版 |
| [設定指南](docs/configuration.md) | 環境變數、憑證、LINE / LIFF 設定與 Rich Menu |
| [架構與資料](docs/architecture.md) | 系統資料流、程式分層、webhook 處理流程與 Firestore 路徑 |
| [隱私權與資安](docs/privacy-security.md) | 匿名計數、群組邊界、webhook 驗簽、安全標頭與最小權限 |
| [校園 API](docs/campus-api.md) | NTHU Data API 端點、校巴路線參數、校外交通時效與路線規則 |
| [拆分遷移手冊](docs/migration-split.md) | LINE Bot 與 `chat.nthusa.tw` 四階段拆分、切換與退役清理流程 |
| [介面設計](design.md) | LINE Flex 規範、共用主題、離線預覽與手機端驗收 |
| [部署與維運](infra/README.md) | `line-staging` / `line-prod` 資源、部署腳本、Secret 與監測 |
| [Agent 開發指引](AGENTS.md) | Coding agent 應遵守的專案慣例、修改限制與驗證入口 |
| [Chat 子專案](chat/README.md) | 抽離出的 AI 對話子專案說明、目標架構與獨立開發指令 |

部署流程：合併進 `main` 自動部署 staging（`nthu-chatbot-staging`）；在 `chat.nthusa.tw` 正式切換至獨立服務並確認無 `/api/*` 流量後，才依[分支與發版](docs/development.md#分支與發版)與[拆分遷移手冊](docs/migration-split.md)推送版本 tag `vX.Y.Z` 提升部署 prod（`nthu-chatbot`）。
