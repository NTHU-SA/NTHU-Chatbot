# 部署與維運（staging / prod）

[回到 README](../README.md) · [設定指南](../docs/configuration.md) · [分支與發版](../docs/development.md#分支與發版)

兩個環境放在**同一個 GCP 專案**（`nthusa-chatbot`），但所有資源都分開命名，權限也只授予自己那一份：

| | staging | prod |
|---|---|---|
| 設定檔 | `infra/environments/staging.conf` | `infra/environments/prod.conf` |
| GCP 專案 | `nthusa-chatbot` | `nthusa-chatbot`（同一個） |
| Firestore 資料庫 | `(default)` | `prod` |
| Secret | `openai-api-key`、`line-channel-secret`、`line-channel-access-token`；啟用 TDX 時另有 `tdx-client-id`、`tdx-client-secret` | 同名加 `-prod` |
| Service accounts | `nthu-chatbot`、`nthu-chatbot-deployer`、`nthu-chatbot-hosting` | `nthu-chatbot-prod`、`nthu-chatbot-prod-deployer`、`nthu-chatbot-prod-hosting` |
| WIF pool（GitHub Actions 部署前端） | `github-actions`（只信任 `refs/heads/main`） | `github-actions-prod`（只信任 `refs/tags/v*`） |
| 部署來源 | `NTHU-SA/NTHU-Chatbot` 合併進 `main` | `NTHU-SA/NTHU-Chatbot` 的版本 tag `vX.Y.Z` |
| Cloud Build | `cloudbuild.yaml`（建置映像） | `cloudbuild.release.yaml`（沿用 staging 同一個 commit 的映像，不重新建置） |
| Cloud Run | `nthu-chatbot-staging` | `nthu-chatbot` |
| LINE | DEV bot 的頻道 | 正式 bot 的頻道（兩個 bot 和 Auth0 LINE 連線的 channel 都在**同一個 Provider**，LINE userId 才相同） |
| Firestore 刪除保護 | 關 | 開 |
| 前端（Firebase Hosting） | `nthusa-chatbot-staging.web.app` | `chat.nthusa.tw`（自訂網域；`nthusa-chatbot-prod.web.app` 也能連） |
| Auth0（唯一的登入方式） | 學生會 tenant（`auth.nthusa.tw`）的 Application「Chat (staging)」，API `https://chat.nthusa.tw/api/staging` | 同一個 tenant 的「Chat (prod)」，API `https://chat.nthusa.tw/api` |

權限隔離：
- 執行期 SA 的 `roles/datastore.user` 帶 IAM condition，只能存取自己的 Firestore 資料庫；Secret 逐一授權。
- 部署 SA 的 `roles/run.developer` 只授予自己的 Cloud Run 服務（不是整個專案），只能代理自己的執行期 SA。
- WIF 每個環境一個 pool：principalSet 是以 pool 為範圍，共用 pool 時 `main` 的 token 也能代理 prod 的 SA。
- 仍共用的部分：帳單、專案層級的 Owner / Editor、Artifact Registry repo（映像依服務分開路徑；prod 部署 SA 從 staging 的路徑讀取映像），以及 Hosting 部署 SA 的 `firebasehosting.admin`（專案層級，靠 branch protection、tag ruleset 與 WIF 的 ref 限制保護）。正式資料的存取請只給少數維運帳號。

staging 用 `cloudbuild.yaml` 建置；prod 用 `cloudbuild.release.yaml`：檢查 tag 等於 `pyproject.toml` 的 version，把 `nthu-chatbot-staging:<commit>` 複製成 `nthu-chatbot:<tag>`，以 digest 部署。staging 沒建過這個 commit（不在 `main` 上）時找不到映像而失敗。
前端由 CI（`.github/workflows/ci.yml` 的 `deploy-frontend`）部署到 Firebase Hosting；`infra/build_frontend.py` 依環境設定檔產生 `config.json`（只有公開的 LIFF ID、API 網址與 Auth0 設定）和 CSP（`connect-src` 只允許該環境的 API 與 Auth0 網域）。

## 部署流程

- **API**：合併進 `main` → Cloud Build（`cloudbuild.yaml`，專用的最小權限部署 SA）建置映像 → 只更新 staging 的 Cloud Run 映像。推送版本 tag → `cloudbuild.release.yaml` 提升映像並部署 prod。環境變數與 Secret 設定在服務上，每個 revision 自動沿用；`--timeout=180` 必須大於 120 秒的 agent 上限。
- **前端**：push 到 `main`（staging）或版本 tag（prod）且測試與容器 smoke test 通過後，CI 以 Workload Identity Federation 部署到 Hosting；版本 tag 同樣先檢查版本號與是否在 `main` 上。手動部署在 repo 根目錄用 Git Bash 執行 `bash infra/deploy_frontend.sh infra/environments/<env>.conf`。
- **監測**：Cloud Run 上的 log 是帶 `severity` 的 JSON，可用 `severity>=ERROR` 篩選；`infra/monitoring.sh` 建立 5xx 與 ERROR log 告警。外部 ping 與選用 GCP uptime check 的設定見下方「`monitoring.sh` 做的事」。

發版、tag 與回滾步驟見[開發指南](../docs/development.md#分支與發版)；
首次建置環境則依下方的頻道設定、腳本與「建立 prod」操作。

## LINE 頻道設定（不寫在 repo）

LINE 的 ID 和金鑰都依環境注入，repo 裡的設定檔不含任何 LINE 頻道資訊：

| 值 | 放在哪裡 | 怎麼設定 |
|---|---|---|
| `LIFF_ID`（後端，聊天室按鈕的網址） | 該環境 Cloud Run 的環境變數 | 第一次建立或更換 LIFF app 時：`LIFF_ID=... bash infra/bootstrap.sh infra/environments/<env>.conf`；之後重跑 bootstrap 不帶這個變數會沿用服務上的值 |
| `LIFF_ID`（前端 `config.json`） | GitHub repo variable `LIFF_ID_STAGING` / `LIFF_ID_PROD` | `gh variable set LIFF_ID_<ENV> -R NTHU-SA/NTHU-Chatbot --body <LIFF ID>`；沒設定時 CI 跳過前端部署。手動部署（`deploy_frontend.sh`）沒給 `LIFF_ID` 時讀 Cloud Run 上的值 |
| channel secret、access token、TDX client credentials | Secret Manager（prod 的名稱加 `-prod`） | 用 stdin 加入（見下方「加入 Secret 值」） |

更換 LIFF app 時後端與前端要一起換。登入不用 LIFF 的 id_token，後端不需要 LINE Login channel ID。

## Auth0（NTHUSA ID 登入）

會員登入會先嘗試沿用 Auth0 工作階段。沒有可用的登入狀態時，一般瀏覽器可選 Universal Login 或訪客體驗，LINE 裡（LIFF）直接帶到 Auth0 的 LINE 連線（`AUTH0_LINE_CONNECTION`）。後端以驗證過的 access token 的 `sub`（Auth0 主帳號的完整 `user_id`）存取 `users/{sub}`。chat 使用學生會的 Auth0 tenant（custom domain `auth.nthusa.tw`），staging / prod 各自一組 Application 與 API，audience 不同，staging 的 token 不能呼叫 prod 的 API。

| 值 | 放在哪裡 |
|---|---|
| `AUTH0_DOMAIN`、`AUTH0_AUDIENCE`、`AUTH0_LINE_CONNECTION` | 環境設定檔（公開值；`AUTH0_LINE_CONNECTION` 前後端共用） |
| `AUTH0_CLIENT_ID`（後端） | Cloud Run 環境變數：`AUTH0_CLIENT_ID=... bash infra/bootstrap.sh infra/environments/<env>.conf`；之後重跑會沿用服務上的值 |
| `AUTH0_CLIENT_ID`（前端 `config.json`） | GitHub repo variable `AUTH0_CLIENT_ID_STAGING` / `AUTH0_CLIENT_ID_PROD` |

後端另需下列三個值。首次 bootstrap 用環境變數提供 `AUTH0_MANAGEMENT_DOMAIN`（原始 tenant 網域，例如 `example.jp.auth0.com`）與 `AUTH0_M2M_CLIENT_ID`，之後可沿用 Cloud Run 設定。`AUTH0_M2M_CLIENT_SECRET` 由 Secret Manager 的 `auth0-m2m-client-secret`（prod 加 `-prod`）注入，切勿放進 Hosting 或前端編譯參數。

Auth0 Dashboard（每個環境各一次）：

1. **APIs → Create API**：Identifier 填該環境的 `AUTH0_AUDIENCE`（建立後不能改）、Signing Algorithm RS256；Settings 開啟 **Allow Offline Access**（refresh token）。
2. **Applications → Create Application → Single Page Application**，名稱「Chat (staging)」/「Chat (prod)」：
   - Allowed Callback URLs、Allowed Logout URLs：前端網址（staging `https://nthusa-chatbot-staging.web.app/`、prod `https://chat.nthusa.tw/`；bootstrap 最後會印出）
   - Allowed Web Origins：同上但不含結尾斜線
   - Refresh Token Rotation 開啟、設定 Absolute Lifetime；Grant Types 只留 Authorization Code 與 Refresh Token
   - Connections 分頁只開要給 chat 用的登入方式（含 LINE）
3. 把 Application 的 Client ID 依上表設定到 Cloud Run 與 repo variable。

整個 tenant 一次（staging、prod 共用）：

4. LINE 連線：**Authentication → Social → LINE**。整個 tenant 只能有一個 LINE 連線（Dashboard 一種社群登入只能建一個；兩個連線遇到同一個 LINE 帳號會產生重複的 `line|U…` 使用者），staging、prod 與學生會其他系統共用。Channel ID / Secret 目前用**正式 bot 的 LINE Login channel**（已發佈，所有人都能登入；DEV channel 是 Developing，只有 tester 能登入）。之後要換成別的 channel（例如另開「NTHUSA ID」channel，讓同意畫面顯示學生會而不是 bot 名稱），只要新 channel 也在 bot 的 Provider：同一個 Provider 的 LINE userId 相同，Auth0 的 `line|U…` 不會變，帳號與綁定都保留，使用者只會再看到一次同意畫面。
   - Login channel 的 secret 只放在 Auth0。不要勾 email（LINE 的 email 權限要另外申請，隱私權政策也沒寫）。
   - 對 Chat (staging)、Chat (prod)（以及要用 LINE 登入的其他學生會 Application）啟用。
   - LINE Developers 那邊在該 channel 的 Callback URL 加上 `https://auth.nthusa.tw/login/callback`（LIFF 的 Endpoint URL 不用改）。
   - 連線名稱（預設 `line`）就是環境設定檔的 `AUTH0_LINE_CONNECTION`。
5. **Applications → Create Application → Machine to Machine**。staging 與 prod 各建一個，授權 Auth0 Management API，僅勾選 `read:users`。後端以 client credentials 取得權杖，audience 是 `https://<tenant 原始網域>/api/v2/`。SPA 持續使用原本的自訂網域與 Chat API audience。
6. 在測試帳號驗證網頁登入、LIFF 登入與 LINE 反查。新版不依賴 Custom Action，舊服務停止後可從 Post Login 流程移除本專案舊 Action。tenant 由多個應用程式共用，請保留其他應用程式的設定。帳號綁定也會跨環境生效。

### 切換主鍵與合併帳號

測試期從空的聊天資料開始，無舊 `usr_…` 自動遷移。前後端同步使用第 1 版隱私權政策，切換前清除舊同意資料，避免誤用同版號的舊紀錄。請勿記錄可能含學號或 LINE ID 的文件路徑。

日後合併帳號時，先確認使用者能驗證雙方登入方式，若只有一方有資料，優先選它為 primary。重新登入後確認 `sub` 與 LINE 反查均指向 primary。換綁只更新關聯，原帳號保留對話、偏好、同意和用量。兩邊都有資料時，不會自動合併或以 email、學號推斷所有權。

### 清空測試聊天資料

`scripts/reset_chat_data.py` 預設只列出各集合文件數，包含子集合。請先停寫並核對目標，清除無法復原。請勿對已有正式使用者的資料庫執行清空。

```bash
uv run python scripts/reset_chat_data.py --target staging
# 確認是 nthusa-chatbot 的 (default) 測試資料庫才執行
uv run python scripts/reset_chat_data.py --target staging --confirm 'nthusa-chatbot/(default)'
```

`--target` 必填，staging 對應 `(default)`，prod 對應 `prod`。雲端使用 ADC，指定模擬器時會拒絕雲端目標。`--target emulator` 僅接受本機模擬器，使用 `demo-chat-reset/(default)`。腳本只清除 `users`、`identityLookup`、`conversations`、`quotaCarryover`、`guestSessions`、`guestBudgets` 及其所有子集合，並再次核對空集合。保留 `modules`、匿名 `usageStats` 及 Auth0 帳號。

上線前以 bootstrap 套用 `firestore.indexes.json` 的訪客 TTL 設定。每個 UTC 日的全站試用名額由 `GUEST_DAILY_SESSIONS` 控制（預設 100，可在環境設定檔覆寫）。

## 網域

- staging：Firebase Hosting 網站 `nthusa-chatbot-staging`（site ID 不能改名，所以另建網站）。舊網站 `nthusa-chatbot` 在 DEV LIFF 的 Endpoint URL 改過去、確認可用後再刪除：`curl -X DELETE -H "Authorization: Bearer $(gcloud auth print-access-token)" -H "x-goog-user-project: nthusa-chatbot" https://firebasehosting.googleapis.com/v1beta1/projects/nthusa-chatbot/sites/nthusa-chatbot`
- prod：`chat.nthusa.tw` 是 `nthusa-chatbot-prod` 網站的自訂網域（`prod.conf` 的 `CUSTOM_DOMAIN`，bootstrap 會把它加進 CORS）。DNS 在 Cloudflare，照 Firebase Console → Hosting → 自訂網域顯示的記錄新增，並設為 **DNS only（灰雲）**，否則 Firebase 簽不到憑證。網域生效後把正式 LIFF 的 Endpoint URL 改成 `https://chat.nthusa.tw/`。

## 腳本

在 repo 根目錄，用 Git Bash 執行（需要已登入的 gcloud、curl、Python）：

```bash
bash infra/bootstrap.sh infra/environments/<env>.conf                          # 建立 / 校正資源
ALERT_EMAIL=you@example.com bash infra/monitoring.sh infra/environments/<env>.conf  # 5xx 與 ERROR log 告警
UPTIME_CHECK=true bash infra/monitoring.sh infra/environments/<env>.conf          # 選用：另外建 GCP uptime check
```

兩支腳本都可以重複執行：已存在的資源只會被校正。刪除類操作一律不做，只在下面列出指令，由人確認後手動執行。
Windows 上如果 `python` 不是正確的直譯器，可以加 `PYTHON=.venv/Scripts/python.exe`。

### `bootstrap.sh` 做的事

1. 啟用需要的 API；把專案加入 Firebase（**不可逆**，只能刪除整個專案）並建立 Hosting 網站。
2. 建立 Firestore `(default)`（Native mode），發布 `firestore.rules`（全部拒絕），套用 `firestore.indexes.json` 的索引豁免。
3. 建立 Artifact Registry，設定清理規則：版本 tag（`v` 開頭）的映像永久保留（回滾用），其餘保留最新 10 個、超過 7 天刪除。
4. 建立兩個 service account，只給最小權限：

   | SA | 權限 |
   |---|---|
   | `nthu-chatbot`（執行期） | `datastore.user`；必要的 Secret **逐一**授予 `secretAccessor` |
   | `nthu-chatbot-deployer`（Cloud Build） | `run.developer`、`logging.logWriter`、只限該 AR repo 的 `artifactregistry.writer`、只能代理執行期 SA 的 `iam.serviceAccountUser` |

5. GitHub Actions 部署前端用的 Workload Identity Federation：provider 只信任 `GITHUB_OWNER/GITHUB_REPO` 在 `DEPLOY_REF` 上的 workflow（結尾 `*` 為前綴比對，prod 是 `refs/tags/v*`），換到的身分是只有 `firebasehosting.admin` 的 `nthu-chatbot-hosting` SA；不產生任何金鑰。
6. 建立 Secret（只建容器，不碰值）；任何必要 Secret 還沒有值時會停下來。`TRANSPORT_ENABLED=true` 時，也會建立並檢查 TDX 兩個 Secret。
7. 建立或更新 Cloud Run 服務：環境變數（含 `CORS_ALLOWED_ORIGINS` = Hosting 的兩個預設網域）、Secret 掛載、`--timeout=180 --concurrency=40 --cpu-boost`、`min-instances=0`，並開放公開呼叫（webhook 與 API 自己驗證簽章和 Auth0 access token）。
8. 建立或校正 Cloud Build trigger（`deploy-<service>`）：conf 的 `BRANCH_REGEX`（staging）或 `TAG_REGEX`（prod）擇一、`BUILD_CONFIG`（預設 `cloudbuild.yaml`）、substitutions，使用部署 SA。
9. 最後印出要設定的 GitHub repo variables（`GCP_WIF_PROVIDER_<ENV>`、`GCP_HOSTING_SA_<ENV>`，不是機密）。設定後 CI 才會部署前端，沒設定時該 job 會略過。

### `monitoring.sh` 做的事

- Email 通知管道（`ALERT_EMAIL` 只從環境變數讀，不會寫進 repo）。
- Log-based metric：該服務 `severity>=ERROR` 的 log。Cloud Run 上 log 是帶 severity 的 JSON，見 `log.py`。
- 告警：5 分鐘內超過 5 個 5xx、出現 ERROR log。
- **防冷啟動與存活檢查預設交給外部 ping 服務**：設定成每 5–10 分鐘 `GET <API 網址>/ping`、檢查回應含 `pong`，或讓 UptimeRobot 使用 `HEAD <API 網址>/ping`、檢查 HTTP 狀態碼為 `200`（HEAD 無 body，不做關鍵字檢查）。Cloud Run 閒置約 15 分鐘後回收實例，間隔不要超過 10 分鐘。`/ping` 不碰資料庫也不呼叫 OpenAI。
- 只有帶 `UPTIME_CHECK=true` 時才另外建 GCP uptime check（每 5 分鐘、每月前 100 萬次執行免費）與「uptime 失敗」告警。

## 加入 Secret 值

值只從 stdin 進 Secret Manager，不會出現在指令列、shell history 或檔案裡：

```bash
# SUFFIX：staging 留空，prod 用 -prod
SUFFIX=-prod
read -rsp "openai-api-key: " v && printf %s "$v" | gcloud secrets versions add openai-api-key$SUFFIX --project=nthusa-chatbot --data-file=- ; unset v
read -rsp "line-channel-secret: " v && printf %s "$v" | gcloud secrets versions add line-channel-secret$SUFFIX --project=nthusa-chatbot --data-file=- ; unset v
read -rsp "line-channel-access-token: " v && printf %s "$v" | gcloud secrets versions add line-channel-access-token$SUFFIX --project=nthusa-chatbot --data-file=- ; unset v
# 只在該環境設定 TRANSPORT_ENABLED=true 時需要
read -rsp "tdx-client-id: " v && printf %s "$v" | gcloud secrets versions add tdx-client-id$SUFFIX --project=nthusa-chatbot --data-file=- ; unset v
read -rsp "tdx-client-secret: " v && printf %s "$v" | gcloud secrets versions add tdx-client-secret$SUFFIX --project=nthusa-chatbot --data-file=- ; unset v
```

這幾行要在**自己的終端機**執行（需要互動輸入）。Git Bash 請用 **Shift+Insert** 或右鍵貼上：Ctrl+V 只會輸入一個看不見的控制字元。輪替金鑰時加新版本，再把舊版本 disable：

```bash
gcloud secrets versions disable <舊版本號> --secret=<name> --project=<PROJECT_ID>
```

## 建立 prod

1. `prod.conf` 已填好（與 staging 同一個專案，資源分開命名）。
2. 在 LINE Developers 的**正式 Provider** 建立 Messaging API 與 LINE Login channel；LINE Login 底下建立 LIFF app。記下 LIFF ID（不寫進 repo，見「LINE 頻道設定」）。
3. Cloud Build 已連結 `NTHU-SA/NTHU-Chatbot`（staging 用的同一個連結）。
4. `LIFF_ID=<正式 LIFF ID> bash infra/bootstrap.sh infra/environments/prod.conf`：第一次會停在 Secret 沒有值的那一步。
5. 依上一節加入必要的 Secret 值，再跑一次 bootstrap（同樣帶上 `LIFF_ID`；TDX 開啟時也包含兩個 TDX Secret）。
6. `ALERT_EMAIL=... bash infra/monitoring.sh infra/environments/prod.conf`，並把外部 ping 服務指向 prod 的 `/ping`
7. 確認 bootstrap 印出的服務網址與 `prod.conf` 的 `API_ORIGIN` 相同；在 GitHub repo 設定印出的兩個 variables（`..._PROD`），以及 `LIFF_ID_PROD`。
8. LINE Developers：Webhook URL 設為 `<服務網址>/callback`、開啟 Use webhook；LIFF Endpoint URL 設為 `https://chat.nthusa.tw/`（網域生效前用 `https://nthusa-chatbot-prod.web.app/`）；用正式 bot 的 token 部署 rich menu（`uv run python -m scripts.rich_menu --apply <新的回滾記錄路徑>`）。
9. 依[分支與發版](../docs/development.md#分支與發版)打第一個版本 tag，觸發 API 與前端的第一次部署，再用 `/ping` 和 LINE 實測。

## 把 staging 校正到同一套設定

staging 是在這套腳本之前手動建的。跑一次 `bootstrap.sh` 會補上部署 SA 與新 trigger（`deploy-nthu-chatbot-staging`），服務設定也會被校正成和 prod 相同。
確認新 trigger 能成功部署後，再手動清掉舊設定：

```bash
# 舊 trigger（部署 fork 的 feat/liff-chat）
gcloud builds triggers delete rmgpgab-nthu-chatbot-staging-asia-northeast1-ChiuKuanHsun-NTrrv --project=nthusa-chatbot
# 舊 trigger 用的 default compute SA 權限過大（專案層級 run.admin 與 serviceAccountUser）
for role in roles/run.admin roles/run.builder roles/iam.serviceAccountUser roles/artifactregistry.writer roles/logging.logWriter; do
  gcloud projects remove-iam-policy-binding nthusa-chatbot \
    --member=serviceAccount:1008940193124-compute@developer.gserviceaccount.com --role="$role" --condition=None
done
```

## 驗證

部署後把 API 網址填進 LINE Webhook、Hosting 網址填進 LIFF Endpoint URL，
再驗證 `/ping`、LINE Verify、指令查詢，以及聊天室提問 → 開啟 LIFF → 串流回覆。
更新 Secret 後要部署新 revision 才會生效；不得在 Cloud Run 設定 `FIRESTORE_EMULATOR_HOST`。
建議設定 GCP 與 LLM 供應商的預算告警。

```bash
curl -fsS <服務網址>/ping                       # {"message":"pong"}
curl -fsS https://<HOSTING_SITE>.web.app/config.json   # 只有 liffId、apiBase、privacyPolicyVersion 與 auth0（domain / clientId / audience）
curl -sI -X OPTIONS <服務網址>/api/sessions -H "Origin: https://evil.example" -H "Access-Control-Request-Method: GET"   # 不應有 access-control-allow-origin
gcloud run services describe <service> --region=<region> --project=<PROJECT_ID> \
  --format="yaml(spec.template.spec.serviceAccountName,spec.template.metadata.annotations)"
```

告警測試：暫時把 uptime check 的路徑改成不存在的頁面（例如 `/nope`），幾分鐘內應該會收到告警信；測完改回 `/ping`。
