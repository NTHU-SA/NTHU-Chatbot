# Agent 開發指引

本文件適用於整個 repository，提供 coding agent 修改程式時的專案慣例。
使用者入口在 [README.md](README.md)，詳細操作說明按任務閱讀，不必把整份文件當成 prompt。

## 專案與文件導航

此專案是清華大學學生會的純 LINE 校園助理：
FastAPI LINE Messaging API webhook（`src/chatbot/`）、LINE Flex 與 Firestore（`BOT_STORE`）。
AI 對話後端與網頁前端已抽離至獨立子目錄 [`chat/`](chat/README.md)，根目錄 CI 與 Cloud Build 只建置與部署純 LINE Bot。

| 任務 | 先讀文件 | 主要程式位置 |
| --- | --- | --- |
| 本機開發、依賴、測試、PR | [開發指南](docs/development.md) | `pyproject.toml`、`uv.lock`、`tests/`、`.github/workflows/ci.yml` |
| 環境變數、LINE / LIFF、Rich Menu | [設定指南](docs/configuration.md) | `src/chatbot/core/config.py`、`.env.template`、`scripts/rich_menu.py` |
| 路由、事件、資料儲存 | [架構與資料](docs/architecture.md) | `src/chatbot/app/`、`src/chatbot/application/`、`src/chatbot/infrastructure/` |
| 隱私、資安、記錄邊界 | [隱私權與資安](docs/privacy-security.md) | `src/chatbot/app/routes/callback.py`、`src/chatbot/infrastructure/firebase/`、`firestore.rules` |
| 校園查詢、API 格式 | [校園 API](docs/campus-api.md) | `src/chatbot/modules/`、`src/chatbot/utils/nthuapi.py`、`src/chatbot/application/models/transport.py` |
| LINE Flex 與離線預覽 | [介面設計](design.md) | `src/chatbot/templates/messages/`、`flex-preview/`、`scripts/build_flex_preview.py` |
| 部署、環境隔離、Secret、監測 | [部署與維運](infra/README.md) | `infra/`、`cloudbuild.yaml`、`cloudbuild.release.yaml` |
| 倉庫拆分與切換流程 | [拆分遷移手冊](docs/migration-split.md) | `docs/migration-split.md`、`chat/README.md` |
| AI 對話子專案（暫存） | [Chat 子專案](chat/README.md) | `chat/`（維持內部 `from src.*` import 與獨立 `chat/pyproject.toml`） |

## 修改慣例

- 保留既有 `src/chatbot/{app,application,core,infrastructure,modules,templates,utils}` 分層，不為符合新專案目錄慣例而搬移整個 repo。資料模型與儲存介面在 `src/chatbot/application/`；記憶體與 Firestore 實作須維持相同行為。
- 若同時修改 `chat/` 子專案，保留 `chat/src/**` 內部的 `from src.*` import（配合 `chat/pyproject.toml` 的 `pythonpath = ["."]`），與根目錄 `src/chatbot/`（`chatbot.*`）各自獨立、不跨目錄匯入。
- Python 版本由 `.python-version` 指定（3.15）。依賴只用 `pyproject.toml` + `uv.lock`；用 `uv add` / `uv lock` 更新，禁止手動編輯鎖定檔或新增另一套 requirements.txt。
- Python lint、import 順序與格式一律使用 Ruff（行寬 100）。設定在 `pyproject.toml`（已排除 `chat`），本機與 CI 共用 `.pre-commit-config.yaml`。
- 離線預覽（`flex-preview/`）使用原生 HTML / CSS / JS，沿用現有 `flex-preview/tokens.css` CSS tokens 與預覽腳本，不為一般介面修改新增 UI 套件或字型下載。
- 保留既有 LINE URI、postback、message、Quick Reply 與分頁行為，尤其舊 postback 的相容轉換；校園資料格式與公車路線規則見[校園 API](docs/campus-api.md)。
- 修改行為時更新直接相關的文件與測試，不將詳細維運或設計說明重新塞回 README。

## 不可破壞的邊界

- 憑證只從環境變數讀取；本機 `.env`、金鑰與真實 token 不得提交。雲端用 Secret Manager 與服務帳號 ADC，不新增服務帳號金鑰檔。
- LINE webhook 須驗簽 `X-Line-Signature`；聊天室不讀取或儲存個人資料、對話內容、學號或 LINE `userId`。`usageStats` 只記每日匿名總數，加好友顯示名稱只用於當次歡迎問候不保存。
- 群組內只處理 `@` 指令，自由輸入只回傳不帶 `q` 與 `s` 的 LIFF 開啟卡片（保留一對一與群組的隱私邊界）。
- log 不記訊息內容、token 或任何 ID；例外只記型別名稱。不可讓 Firestore rules 開放瀏覽器直接存取。
- webhook 的並行寫入（`BackgroundWrites` 使用統計等）必須在回應前 `drain()` 收尾，避免 Cloud Run 回應後 CPU 被暫停而遺失工作。
- staging（`line-staging`）/ prod（`line-prod`）的資料庫、Secret、服務帳號與服務保持隔離；不得在 Cloud Run 設 `FIRESTORE_EMULATOR_HOST`。未被要求時不執行部署、Secret 輪替或取代 Rich Menu 的操作。
- **Prod 切換保護**：在 `chat.nthusa.tw` 正式切換到獨立 Chat 服務、且確認 `nthu-chatbot` 已無 `/api/*` 流量前，不得打 `vX.Y.Z` tag 發版（見[拆分遷移手冊](docs/migration-split.md)）。

## Flex 修改

- LINE Flex 的全域設定集中在 `src/chatbot/templates/messages/flex_theme.py` 的 `FLEX_THEME`，沿用共用 Python builder，不重複寫色碼、字級、間距，也不將網站 CSS 單位直接送給 LINE。
- 修改 builder 或模板後執行 `uv run python scripts\build_flex_preview.py`，並一起提交產生的 `flex-preview/flex-preview-data.js`。預覽只用假資料，不包含真實憑證；上線前仍需手機 LINE 驗收。

## 驗證與交付

按改動範圍執行相關測試；單元測試使用 `tests/conftest.py` / `tests/fakes.py`、假物件或記憶體實作（`BOT_STORE=memory`），
不得使用雲端金鑰或真實 LINE token 驗證一般單元測試。

```powershell
uv run pytest -q --cov
uv run pre-commit run --all-files
node --test tests\frontend_flex_preview.test.cjs
npx firebase-tools emulators:exec --only firestore --project demo-nthu-chatbot "uv run pytest -q --cov"
```

Firestore 整合測試需要 Firebase CLI 與 Java 21+；pytest 覆蓋率門檻為 85%，
完整 CI 與 Flex 的相關測試指令見[開發指南](docs/development.md#測試)與[設計規範](design.md#預覽與維護)。
若修改 `chat/` 子專案，另請在 `chat/` 目錄內執行對應測試（見 [chat/README.md](chat/README.md)）。
只修改文件時不需跑程式測試，但應確認相對連結與章節索引仍有效。

Commit / PR 標題使用 conventional commits；PR 必須保留
[PR template](.github/pull_request_template.md) 的章節，沒有的填 N/A，Validation 只列實際執行過的檢查與結果。
版本只在發版時遞增，prod tag 必須對應 `pyproject.toml` 的 version 與已在 staging 驗證過的 commit；
流程見[分支與發版](docs/development.md#分支與發版)。
