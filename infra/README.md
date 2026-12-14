# 部署與維運（staging / prod）

[回到 README](../README.md) · [設定指南](../docs/configuration.md) · [分支與發版](../docs/development.md#分支與發版) · [拆分遷移手冊](../docs/migration-split.md)

本 repository 只建置與部署**純 LINE Messaging API Bot**。AI 對話前端與 `/api/*` 後端已抽離至 [`chat/`](../chat/README.md)，遷移與舊資源退役步驟見[拆分遷移手冊](../docs/migration-split.md)。

兩個環境放在**同一個 GCP 專案**（`nthusa-chatbot`），但所有資源都分開命名，權限也只授予自己那一份：

| | staging | prod |
|---|---|---|
| 設定檔 | `infra/environments/staging.conf` | `infra/environments/prod.conf` |
| GCP 專案 | `nthusa-chatbot` | `nthusa-chatbot`（同一個） |
| Firestore 資料庫 | `line-staging` | `line-prod` |
| Secret | `line-channel-secret`、`line-channel-access-token` | 同名加 `-prod` |
| Service accounts | `nthu-chatbot`、`nthu-chatbot-deployer` | `nthu-chatbot-prod`、`nthu-chatbot-prod-deployer` |
| 部署來源 | `NTHU-SA/NTHU-Chatbot` 合併進 `main` | `NTHU-SA/NTHU-Chatbot` 的版本 tag `vX.Y.Z` |
| Cloud Build | `cloudbuild.yaml`（建置映像） | `cloudbuild.release.yaml`（沿用 staging 同一個 commit 的映像，不重新建置） |
| Cloud Run | `nthu-chatbot-staging` | `nthu-chatbot` |
| LINE | DEV bot 的頻道（`LIFF_ID` 指向外部獨立 `chat` 網頁服務） | 正式 bot 的頻道（`LIFF_ID` 指向 `chat.nthusa.tw`） |
| Firestore 刪除保護 | 關 | 開 |

權限隔離：
- 執行期 SA 的 `roles/datastore.user` 帶 IAM condition，只能存取自己的 Firestore 資料庫（`line-staging` / `line-prod`）；Secret 逐一授權。
- 部署 SA 的 `roles/run.developer` 只授予自己的 Cloud Run 服務（不是整個專案），只能代理自己的執行期 SA。
- 仍共用的部分：帳單、專案層級的 Owner / Editor，以及 Artifact Registry repo（映像依服務分開路徑；prod 部署 SA 從 staging 的路徑讀取映像）。正式資料的存取請只給少數維運帳號。

staging 用 `cloudbuild.yaml` 建置；prod 用 `cloudbuild.release.yaml`：檢查 tag 等於 `pyproject.toml` 的 version，把 `nthu-chatbot-staging:<commit>` 複製成 `nthu-chatbot:<tag>`，以 digest 部署。staging 沒建過這個 commit（不在 `main` 上）時找不到映像而失敗。

> [!CAUTION]
> **Prod 發版保護**：在 `chat.nthusa.tw` 正式切換至獨立 `chat` 服務、且確認已無流量打向 `nthu-chatbot` 的 `/api/*` 之前，請勿打 `vX.Y.Z` tag 發佈 prod（詳見[拆分遷移手冊](../docs/migration-split.md)）。

## 部署流程

- **後端服務**：合併進 `main` → Cloud Build（`cloudbuild.yaml`，專用的最小權限部署 SA）建置映像 → 只更新 `nthu-chatbot-staging` 的 Cloud Run 映像。推送版本 tag → `cloudbuild.release.yaml` 提升映像並部署 `nthu-chatbot`。環境變數與 Secret 設定在服務上，每個 revision 自動沿用；純 LINE Bot 設定為 `--timeout=60 --concurrency=80`。
- **CI 驗證**：每個 PR、push 到 `main` 或版本 tag 會由 `.github/workflows/ci.yml` 執行 pre-commit（Ruff + `uv.lock`）、Flex 預覽 Node 測試、Firestore emulator pytest 與容器 `/ping` smoke test；根目錄 CI 不再部署 Firebase Hosting。
- **監測**：Cloud Run 上的 log 是帶 `severity` 的 JSON，可用 `severity>=ERROR` 篩選；`infra/monitoring.sh` 建立 5xx 與 ERROR log 告警。外部 ping 與選用 GCP uptime check 的設定見下方「`monitoring.sh` 做的事」。

發版、tag 與回滾步驟見[開發指南](../docs/development.md#分支與發版)；
環境初始化或校正則依下方的頻道設定與腳本操作。

## LINE 頻道設定（不寫在 repo）

LINE 的 ID 和金鑰都依環境注入，repo 裡的設定檔不含任何 LINE 頻道資訊：

| 值 | 放在哪裡 | 怎麼設定 |
|---|---|---|
| `LIFF_ID`（後端，聊天室自由輸入產生的入口按鈕） | 該環境 Cloud Run 的環境變數 | 第一次建立或更換 LIFF app 時：`LIFF_ID=... bash infra/bootstrap.sh infra/environments/<env>.conf`；之後重跑 bootstrap 不帶這個變數會沿用服務上的值 |
| channel secret、access token | Secret Manager（prod 的名稱加 `-prod`） | 用 stdin 加入（見下方「加入 Secret 值」） |

## 腳本

在 repo 根目錄，用 Git Bash 執行（需要已登入的 gcloud、curl、Python）：

```bash
bash infra/bootstrap.sh infra/environments/<env>.conf                                # 建立 / 校正資源
ALERT_EMAIL=you@example.com bash infra/monitoring.sh infra/environments/<env>.conf   # 5xx 與 ERROR log 告警
UPTIME_CHECK=true bash infra/monitoring.sh infra/environments/<env>.conf           # 選用：另外建 GCP uptime check
```

兩支腳本都可以重複執行：已存在的資源只會被校正。刪除類操作一律不做，由人確認後依[拆分遷移手冊](../docs/migration-split.md#階段四退役資源清理清單)手動執行。
Windows 上如果 `python` 不是正確的直譯器，可以加 `PYTHON=.venv/Scripts/python.exe`。

### `bootstrap.sh` 做的事

1. 啟用需要的 GCP API（Cloud Run、Cloud Build、Artifact Registry、Firestore、Firebase Rules、Secret Manager、IAM、Monitoring、Logging）。
2. 建立對應環境的 Firestore 資料庫（`line-staging` / `line-prod`，Native mode），發布 `firestore.rules`（全部拒絕），並檢查 `firestore.indexes.json`（純 LINE Bot 目前無自訂索引或 TTL，空白時自動略過）。
3. 建立 Artifact Registry，設定清理規則：版本 tag（`v` 開頭）的映像永久保留（回滾用），其餘保留最新 10 個、超過 7 天刪除。
4. 建立兩個 service account，只給最小權限：

   | SA | 權限 |
   |---|---|
   | `nthu-chatbot` / `nthu-chatbot-prod`（執行期） | `datastore.user`（以 IAM condition 限定自己的資料庫）；必要的 Secret **逐一**授予 `secretAccessor` |
   | `nthu-chatbot-deployer` / `nthu-chatbot-prod-deployer`（Cloud Build） | `run.developer`（只限自己的服務）、`logging.logWriter`、只限該 AR repo 的 `artifactregistry.writer`、只能代理執行期 SA 的 `iam.serviceAccountUser` |

5. 建立 Secret（只建容器，不碰值）：`line-channel-secret`、`line-channel-access-token`（prod 均加 `-prod`）。任何必要 Secret 還沒有值時會停下來。
6. 建立或更新 Cloud Run 服務：環境變數（`BOT_STORE=firestore`、`GOOGLE_CLOUD_PROJECT`、`FIRESTORE_DATABASE`、`LIFF_ID`）、Secret 掛載、`--timeout=60 --concurrency=80 --cpu=1 --memory=512Mi --cpu-boost`、`min-instances=0`，並開放公開呼叫（`/callback` 自行驗證 LINE 簽章）。
7. 建立或校正 Cloud Build trigger（`deploy-<service>`）：conf 的 `BRANCH_REGEX`（staging）或 `TAG_REGEX`（prod）擇一、`BUILD_CONFIG`（預設 `cloudbuild.yaml`）、substitutions，使用部署 SA。

### `monitoring.sh` 做的事

- Email 通知管道（`ALERT_EMAIL` 只從環境變數讀，不會寫進 repo）。
- Log-based metric：該服務 `severity>=ERROR` 的 log。Cloud Run 上 log 是帶 `severity` 的 JSON，見 `src/chatbot/log.py`。
- 告警：5 分鐘內超過 5 個 5xx、出現 ERROR log（如 `Webhook event failed`、`Reply failed`）。
- **防冷啟動與存活檢查預設交給外部 ping 服務**：設定成每 5–10 分鐘 `GET <API 網址>/ping`、檢查回應含 `pong`，或讓 UptimeRobot 使用 `HEAD <API 網址>/ping`、檢查 HTTP 狀態碼為 `200`（HEAD 無 body，不做關鍵字檢查）。Cloud Run 閒置約 15 分鐘後回收實例，間隔不要超過 10 分鐘。`/ping` 不碰資料庫。
- 只有帶 `UPTIME_CHECK=true` 時才另外建 GCP uptime check（每 5 分鐘、每月前 100 萬次執行免費）與「uptime 失敗」告警。

## 加入 Secret 值

值只從 stdin 進 Secret Manager，不會出現在指令列、shell history 或檔案裡：

```bash
# SUFFIX：staging 留空，prod 用 -prod
SUFFIX=-prod
read -rsp "line-channel-secret: " v && printf %s "$v" | gcloud secrets versions add line-channel-secret$SUFFIX --project=nthusa-chatbot --data-file=- ; unset v
read -rsp "line-channel-access-token: " v && printf %s "$v" | gcloud secrets versions add line-channel-access-token$SUFFIX --project=nthusa-chatbot --data-file=- ; unset v
```

這幾行要在**自己的終端機**執行（需要互動輸入）。Git Bash 請用 **Shift+Insert** 或右鍵貼上：Ctrl+V 只會輸入一個看不見的控制字元。輪替金鑰時加新版本，再把舊版本 disable：

```bash
gcloud secrets versions disable <舊版本號> --secret=<name> --project=<PROJECT_ID>
```

## 建立與切換環境

- Staging 切換、Prod 切換前提檢查與退役資源（舊 `(default)` / `prod` Firestore、Firebase Hosting、WIF pools、多餘 `openai-api-key*` / `auth0-m2m-client-secret*` / `tdx-client-*` IAM 與 Secret）完整步驟，請見[拆分遷移手冊](../docs/migration-split.md)。
- 首次或重新校正純 LINE Bot 環境的常用指令：
  1. `LIFF_ID=<該環境 LIFF ID> bash infra/bootstrap.sh infra/environments/<env>.conf`
  2. `ALERT_EMAIL=you@example.com bash infra/monitoring.sh infra/environments/<env>.conf`
  3. LINE Developers：Webhook URL 設為 `<服務網址>/callback`、開啟 Use webhook；用對應頻道 token 部署 Rich Menu（`uv run python -m scripts.rich_menu --apply <新的回滾記錄路徑>`）。

## 驗證

部署後把 API 網址填進 LINE Webhook，再驗證 `/ping`、LINE Verify、指令查詢（含 `@地圖`），以及聊天室自由提問開啟外部 LIFF 按鈕。
更新 Secret 後要部署新 revision 才會生效；不得在 Cloud Run 設定 `FIRESTORE_EMULATOR_HOST`。

```bash
curl -fsS <服務網址>/ping                       # {"message":"pong"}
gcloud run services describe <service> --region=<region> --project=<PROJECT_ID> \
  --format="yaml(spec.template.spec.serviceAccountName,spec.template.metadata.annotations)"
```

告警測試：暫時把 uptime check 的路徑改成不存在的頁面（例如 `/nope`），幾分鐘內應該會收到告警信；測完改回 `/ping`。
