# 清華校園情報員 · AI 對話服務 (`chat.nthusa.tw`)

本目錄是從 `NTHU-Chatbot` 單體倉庫抽離出來的獨立 Chat 子專案（AI 對話後端、網頁前端、Firestore 索引與規則、測試與獨立設定），為拆分成獨立 repository 做準備。

## 目前狀態

- **暫存於 `NTHU-Chatbot/chat/`**：已完成與純 LINE Bot（根目錄）的程式碼與依賴解耦，已移除 `/callback` webhook、`line-bot-sdk`、`module_registry` 與 `usage_stats`。
- **不由根目錄部署**：根目錄的 GitHub Actions CI（`../.github/workflows/ci.yml`）與 Cloud Build（`../cloudbuild.yaml`、`../cloudbuild.release.yaml`）只負責純 LINE Bot，不會建置、測試或部署 `chat/`。
- **保留內部匯入慣例**：`chat/src/**` 維持原有的 `from src.*` 匯入路徑，搭配 `pyproject.toml` 的 `pythonpath = ["."]` 與 `source = ["src"]`，拆出獨立 repository 後可直接沿用，無需全案改寫 import。
- **歷史參考檔**：`chat/infra/` 與 `chat/frontend/` 目前仍保留拆分前的原生 JS 頁與 Firebase Hosting 部署腳本（其中 `chat/infra/bootstrap.sh`、`chat/infra/environments/*.conf` 仍為舊環境快照），供階段二獨立上線時對照使用。

## 目標架構

獨立拆出並完成遷移後的目標架構如下：

| 層次 | 目標架構 |
| --- | --- |
| **前端** | **Vite SPA**，建置後部署至 **Cloudflare Workers Static Assets**。前端直接攜帶 Auth0 JWT 以 CORS 呼叫後端 SSE 串流，不經反代或 Firebase Hosting rewrite（避開 60 秒請求逾時切斷串流）。 |
| **後端** | 沿用既有 **Python FastAPI + OpenAI Agents SDK + MCP + 網頁內文讀取** 服務，部署為獨立的 **Cloud Run** 服務（`/api/*` 對話、個人資料、訪客試用與 `/ping`）。 |
| **資料庫** | 獨立的 **Firestore Native mode** 資料庫（`chat-staging` / `chat-prod`），維持全部拒絕的 `firestore.rules`（僅後端服務帳號透過 Admin SDK / ADC 存取）與 `firestore.indexes.json` 的複合索引、單欄位豁免及 TTL 設定。 |
| **身分驗證** | 維持 **Auth0 JWT** 驗證（RS256 JWKS + `aud` / `azp` / `sub`）與唯讀 Management API 反查 LINE 綁定；`LIFF_ID` 保留供前端與 `/api/me` 的 LIFF client metadata 記錄使用，不再需要 LINE Messaging API Channel Secret / Access Token。 |
| **未來可選演進** | 若日後需要多裝置或多瀏覽器分頁之間的即時對話同步，再評估導入 CQRS 或即時同步層；現階段維持直接 REST + SSE 串流設計。 |

## 本機開發與測試

請先切換工作目錄到 `chat/`，再使用 [uv](https://docs.astral.sh/uv/)（Python 3.15 由 `.python-version` 指定）：

```bash
cd chat
uv sync --locked
cp .env.template .env
cp frontend/config.example.json frontend/config.json
```

本機無 GCP 憑證時，可在 `.env` 設定 `CHAT_STORE=memory`、`CORS_ALLOWED_ORIGINS=http://localhost:5500`，並填入測試用 `LIFF_ID`、`OPENAI_API_KEY`（以及選用的 Auth0 設定）：

```bash
# 終端一：啟動 Chat API（http://localhost:5000，健康檢查 /ping）
uv run main.py

# 終端二：啟動前端靜態測試頁（http://localhost:5500）
uv run python -m http.server 5500 --directory frontend
```

執行測試與靜態檢查（皆於 `chat/` 目錄內執行）：

```bash
# 單元測試與覆蓋率（不需雲端金鑰；無 emulator 時自動略過 @pytest.mark.firestore）
uv run pytest -q --cov

# Ruff lint、import 排序與格式檢查
uv run ruff check
uv run ruff format --check

# 前端 Node 無相依測試
node --test tests/*.test.cjs

# Firestore 整合測試（需要 Firebase CLI 與 Java 21+）
npx firebase-tools emulators:exec --only firestore --project demo-nthu-chatbot "uv run pytest -q --cov"
```

> `uv.lock` 已由 `uv lock` 產生，`Dockerfile` 會以 `uv sync --locked --no-build --no-default-groups --no-cache` 安裝執行期依賴。

## 拆出為獨立 Repository

確認準備建立獨立的 Chat repository 時，在 `NTHU-Chatbot` 根目錄使用 `git subtree split` 保留 `chat/` 歷史紀錄並獨立推送（完整上線與切換步驟見 [docs/migration-split.md](../docs/migration-split.md)）：

```bash
# 在 NTHU-Chatbot 根目錄執行
git subtree split --prefix=chat -b chat-extract

# 推送到新的獨立 repository（例：NTHU-SA/NTHU-Chat）
git push git@github.com:NTHU-SA/NTHU-Chat.git chat-extract:main
```
