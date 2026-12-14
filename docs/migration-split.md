# 拆分遷移執行手冊（LINE Bot 與 Chat 服務分離）

[回到 README](../README.md) · [部署與維運](../infra/README.md) · [分支與發版](development.md#分支與發版) · [Chat 子專案](../chat/README.md)

本手冊說明如何將原本合一的 `NTHU-Chatbot`（LINE Bot + AI Chat API + LIFF 前端）安全拆分並切換為兩個獨立服務：

1. **`NTHU-Chatbot`（本 repo 根目錄）**：純 LINE Messaging API Bot（`src/chatbot/`、`line-staging` / `line-prod` Firestore）。
2. **`chat/`（預計拆為獨立 repo）**：AI 對話服務 `chat.nthusa.tw`（Vite SPA on Cloudflare Workers Static Assets + Chat FastAPI/AI Cloud Run + `chat-staging` / `chat-prod` Firestore）。

> [!CAUTION]
> **關鍵保護機制（Prod 切換前提）**：
> 在 `chat.nthusa.tw` 正式切換到獨立 `chat` 服務、且確認已經沒有流量再打向 `nthu-chatbot` 的 `/api/*` 之前，**絕對不要在 `NTHU-Chatbot` 打 `vX.Y.Z` tag 發版**！
> `cloudbuild.release.yaml` 會把純 LINE Bot 映像提升部署到正式服務 `nthu-chatbot`，一旦在遷移完成前打 tag，`nthu-chatbot` 上的 `/api/*` 端點會立刻消失並中斷線上網頁對話服務。

## 切換總覽

| 階段 | 目標 | 影響範圍 | 資料庫 |
| --- | --- | --- | --- |
| 階段一 | Staging 立即切換為純 LINE Bot | `nthu-chatbot-staging` + DEV bot | `(default)` → `line-staging` |
| 階段二 | `chat/` 獨立拆出與部署 (`chat.nthusa.tw`) | 新 `chat` Cloud Run + Cloudflare Workers + DNS | `chat-staging`、`chat-prod` |
| 階段三 | LINE Prod 安全切換 | `nthu-chatbot` + 正式 LINE bot | `prod` → `line-prod` |
| 階段四 | 退役資源清理 | 舊 Secret、IAM、Hosting、WIF、舊 DB | 清除舊 `(default)` / `prod` |

---

## 階段一：Staging 立即切換為純 LINE Bot

根目錄程式已經抽出 AI / Auth0 / Chat API，並保留 `BOT_STORE` 對舊環境變數 `CHAT_STORE` 的相容讀取，因此合併到 `main` 時 staging 會先順利啟動，再以 `infra/bootstrap.sh` 完成新資料庫與環境收斂。

1. **合併 PR 至 `main` 並等待自動部署**
   - 合併進 `main` 後，GitHub Actions CI 與 Cloud Build（`cloudbuild.yaml`）會建置純 LINE Bot 映像並部署至 `nthu-chatbot-staging`。
   - 此時 `nthu-chatbot-staging` 仍暫時沿用舊環境變數（`CHAT_STORE=firestore`、`FIRESTORE_DATABASE=(default)`），程式會透過 `CHAT_STORE` fallback 正常啟動，僅會忽略已移除的 OpenAI / Auth0 設定。

2. **驗證 `/ping` 與 LINE DEV bot `@` 指令（含 `@地圖` 圖片大小檢查）**
   - 健康檢查：
     ```bash
     curl -fsS https://nthu-chatbot-staging-1008940193124.asia-northeast1.run.app/ping
     # 預期回應：{"message":"pong"}
     ```
   - 在 LINE DEV bot 聊天室實測主要 `@` 指令：`@公車`、`@餐廳`、`@圖書館`、`@公佈欄`、`@新手`、`@說明`、自由輸入開啟 LIFF 入口卡片。
   - **特別驗證 `@地圖`**：`src/chatbot/modules/map.py` 已改為直接引用 `data.nthusa.tw` 的兩張地圖圖檔（不再依賴本專案前端 Hosting）。請於手機 LINE 實測 `@地圖` 能正常顯示縮圖與原圖，並檢查兩張圖片實際 `Content-Length` 是否符合 LINE `preview_image_url` 的 **≤ 1 MB** 限制：
     ```bash
     curl -sI https://data.nthusa.tw/maps/images/NTHU_road.jpg | grep -i content-length
     curl -sI https://data.nthusa.tw/maps/images/google_nthu.jpg | grep -i content-length
     ```
     若任一張超過 1 MB（`1048576` bytes）或 LINE 手機端無法載入預覽圖，後續應補壓縮版預覽圖並更新 `map.py`。

3. **執行 `bootstrap.sh` 建立 `line-staging` 並卸除舊設定**
   - 檢查舊 staging `(default)` Firestore 資料庫的 `modules` 集合，記錄是否有任何 `{"enabled": false}` 模組停用開關。
   - 在 repo 根目錄執行（使用 DEV bot 的 LIFF ID）：
     ```bash
     LIFF_ID=<staging LIFF ID> bash infra/bootstrap.sh infra/environments/staging.conf
     ```
   - 此步驟會自動完成：
     - 建立 `line-staging` Firestore Native mode 資料庫（`DELETE_PROTECTION=false`），發布全部拒絕的 `firestore.rules`（純 LINE Bot 無需自訂複合索引或 TTL，略過 `firestore.indexes.json`）。
     - 授予執行期 SA `nthu-chatbot` 對 `line-staging` 的 `roles/datastore.user`（帶 IAM condition）。
     - 以 `--set-env-vars` 與 `--set-secrets` 整組更新 `nthu-chatbot-staging`：切換為 `BOT_STORE=firestore`、`FIRESTORE_DATABASE=line-staging`、`LIFF_ID`，並自動卸除不再需要的 `CHAT_STORE`、`TRANSPORT_ENABLED`、`OPENAI_*`、`AUTH0_*`、`CORS_ALLOWED_ORIGINS`、`WEB_SEARCH_*`、`MCP_*` 等環境變數，以及 `OPENAI_API_KEY`、`AUTH0_M2M_CLIENT_SECRET`、`TDX_CLIENT_ID`、`TDX_CLIENT_SECRET` Secret 掛載。
   - 若先前在 `(default)` 的 `modules` 有停用開關，請立即在 `line-staging` 資料庫的 `modules/{moduleId}` 補建相同的 `{"enabled": false}` 文件。
   - 再次於 LINE DEV bot 驗證 `@` 指令與 Cloud Logging（確認 `usageStats` 寫入 `line-staging` 且無權限錯誤）。

---

## 階段二：`chat/` 獨立拆出與部署（`chat.nthusa.tw`）

確認純 LINE Bot 的 staging 穩定後，將 `chat/` 拆出為獨立 repository 並部署獨立的前後端與資料庫。

1. **使用 `git subtree split` 拆出獨立 repository**
   ```bash
   # 在 NTHU-Chatbot 根目錄執行，保留 chat/ 歷史紀錄
   git subtree split --prefix=chat -b chat-extract

   # 推送到新的獨立 repository（例：NTHU-SA/NTHU-Chat）
   git push git@github.com:NTHU-SA/NTHU-Chat.git chat-extract:main
   ```
   - 在新 repo 驗證 `uv sync --locked`、`uv run pytest -q --cov`、`uv run ruff check` 與 `node --test tests/*.test.cjs`。

2. **建立獨立的 `chat` 後端（Cloud Run）與 Firestore（`chat-staging` / `chat-prod`）**
   - **Firestore**：為 chat 服務建立獨立的 `chat-staging` 與 `chat-prod` 資料庫（Native mode、`asia-northeast1`，`chat-prod` 開啟 `--delete-protection`）。
   - **規則與索引**：套用 deny-all `chat/firestore.rules`，並依 `chat/firestore.indexes.json` 建立所有複合索引（`conversations` 的 `userId` + `lastMessageAt` ASC/DESC）、單欄位索引豁免，以及 TTL 自動清理（`guestSessions`、`guestBudgets`、`usage`、`auditLog`、`users`、`quotaCarryover` 的 `expiresAt`）。
   - **既有正式資料處理（Prod）**：若舊 `prod` 資料庫已有正式會員對話、同意紀錄或記憶資料需要保留，在切換 DNS 前使用 `gcloud firestore export` / `import` 匯入 `chat-prod`（或由團隊決定是否從乾淨資料庫重新開始並重新同意政策）。
   - **Cloud Run**：建立獨立的 chat staging / prod Cloud Run 服務（與各自最小權限 Runtime SA、Secret：`OPENAI_API_KEY`、`AUTH0_M2M_CLIENT_SECRET`），設定 `CHAT_STORE=firestore`、`FIRESTORE_DATABASE=chat-staging` / `chat-prod`、`LIFF_ID`、`CORS_ALLOWED_ORIGINS`、`--timeout=180`（大於 120 秒 agent 逾時）。

3. **建立並部署 Vite SPA 前端（Cloudflare Workers Static Assets）**
   - 將前端改為 Vite SPA 並部署至 **Cloudflare Workers Static Assets**。
   - 前端直接攜帶 Auth0 JWT 以 CORS 呼叫獨立 `chat` Cloud Run 的 `/api/*`（含 SSE 串流），**不經任何反代或 Firebase Hosting rewrite**（避免 60 秒請求上限切斷串流）。
   - 確認靜態資產與回應標頭設定嚴格 CSP（`connect-src` 只允許對應環境的 chat Cloud Run origin、Auth0 domain 與 LINE 網域）。

4. **DNS 與 Auth0 Callback / Origin 驗證**
   - 將 `chat.nthusa.tw` 的 DNS 指向新的 Cloudflare Workers Static Assets 前端（staging 可另設測試子網域）。
   - 在 Auth0 Dashboard 檢查 SPA Application（Chat prod / staging）：
     - `Allowed Callback URLs`、`Allowed Logout URLs`、`Allowed Web Origins` 均對應新前端網域（含 `https://chat.nthusa.tw/` 與無結尾斜線的 origin）。
     - 確認 LINE connection 仍維持同一個 LINE Provider 下的 channel，M2M 仍僅授權 `read:users`。
   - 端對端驗證：
     - 一般瀏覽器登入、訪客試用（`/api/guest`）、LINE 聊天室自由輸入開啟 LIFF 帶入 `q` / `s` / `lang`、SSE 串流回答、MCP / `visit_webpage` 工具呼叫、隱私權同意、個人資料修改與刪除帳號。
     - 於瀏覽器開發者工具與 Cloud Run Logs 確認所有 `/api/*` 請求皆打向**新的獨立 `chat` Cloud Run 服務**，舊 `nthu-chatbot` 的 `/api/*` 流量已歸零。

---

## 階段三：LINE Prod 安全切換

> [!WARNING]
> **打版前最後檢查**：
> 請先於 GCP Console → Cloud Run → `nthu-chatbot`（prod）確認過去一段時間內已無任何 `/api/*` 請求（僅剩 `/callback` 與 `/ping`），並確認 `chat.nthusa.tw` 確實由階段二的新服務提供服務後，才可繼續以下步驟！

1. **檢查並同步舊 `prod` 資料庫的 `modules` 設定**
   - 檢查舊 `prod` Firestore 資料庫的 `modules` 集合是否有任何停用的 `@` 指令模組（`{"enabled": false}`）。若有，先記下並在建立 `line-prod` 後同步。

2. **執行 `bootstrap.sh` 建立 `line-prod` 並切換 prod Cloud Run 設定**
   - 在 `NTHU-Chatbot` 根目錄執行（注入正式環境 LIFF ID）：
     ```bash
     LIFF_ID=<prod LIFF ID> bash infra/bootstrap.sh infra/environments/prod.conf
     ```
   - 此步驟會建立啟用 `--delete-protection` 的 `line-prod` 資料庫、發布 deny-all rules、授權 `nthu-chatbot-prod` SA 存取 `line-prod`、更新 `nthu-chatbot` Cloud Run 的環境變數（`BOT_STORE=firestore`、`FIRESTORE_DATABASE=line-prod`、`LIFF_ID`，並自動卸除不再需要的 `TRANSPORT_ENABLED` 等舊變數）與 Secret 掛載（移除 `OPENAI_API_KEY`、`AUTH0_M2M_CLIENT_SECRET`、`TDX_CLIENT_ID`、`TDX_CLIENT_SECRET` 掛載），並校正 `deploy-nthu-chatbot` trigger。
   - 若步驟 1 發現舊 `prod` 的 `modules` 有停用文件，立即同步到 `line-prod` 的 `modules/{moduleId}`。

3. **依發版流程打版本 tag 部署純 LINE Bot**
   - 確認 `pyproject.toml` 的 `version` 已依 [分支與發版](development.md#分支與發版) 準備就緒，且該 commit 已於 `nthu-chatbot-staging` 建置並驗證通過：
     ```bash
     git switch main && git pull
     git tag -a vX.Y.Z -m "vX.Y.Z"
     git push origin vX.Y.Z
     ```
   - `cloudbuild.release.yaml` 會將 staging 驗證過的純 LINE Bot 映像以 digest 提升部署至 `nthu-chatbot`。

4. **正式環境手機 LINE 實測**
   - 驗證 `https://nthu-chatbot-1008940193124.asia-northeast1.run.app/ping` 回應 `{"message":"pong"}`。
   - 於手機 LINE 正式帳號實測：Rich Menu 雙語切換、`@公車`（含校巴與市公車 / 豪泰 / YouBike）、`@地圖`、`@餐廳`、`@圖書館`、`@公佈欄`、`@新手`，以及自由輸入產生 LIFF 入口按鈕並順利開啟獨立的 `chat.nthusa.tw`。
   - 檢查 Cloud Logging 與 `monitoring.sh` 告警確認無 `ERROR` log 或 5xx 異常。

---

## 階段四：退役資源清理清單

確認純 LINE Bot 與獨立 `chat.nthusa.tw` 服務均穩定運行一段觀察期、且確認不再需要回滾至舊合體版本後，依序清理以下退役資源（`bootstrap.sh` 不會自動刪除資源，以下皆須人工核對後執行）：

### 1. LINE Runtime SA、IAM 與 Secret Manager
- **移除舊 Firestore IAM binding**：檢查專案層級 IAM，移除 `nthu-chatbot`（staging）與 `nthu-chatbot-prod`（prod）對舊 `(default)` 與 `prod` 資料庫的 `roles/datastore.user` condition 綁定（只保留 `line-staging` 與 `line-prod`）。
- **移除多餘的 Secret 存取權限**：從 `nthu-chatbot` / `nthu-chatbot-prod` 移除對 `openai-api-key`、`openai-api-key-prod`、`auth0-m2m-client-secret`、`auth0-m2m-client-secret-prod`、`tdx-client-id`、`tdx-client-id-prod`、`tdx-client-secret`、`tdx-client-secret-prod` 的 `roles/secretmanager.secretAccessor` 授權。
- **清理舊 Secret**：確認獨立 `chat` 服務已使用自己的 Secret（或已不再參照聊天相關 Secret），且 staging / prod 皆已改經 `api.nthusa.tw` 取得 `/transport/*` 資料後，停用或刪除 `openai-api-key`、`openai-api-key-prod`、`auth0-m2m-client-secret`、`auth0-m2m-client-secret-prod`、`tdx-client-id`、`tdx-client-id-prod`、`tdx-client-secret`、`tdx-client-secret-prod`。
- **Cloud Run 舊環境變數**：確認 `nthu-chatbot-staging` 與 `nthu-chatbot` 皆已跑過新版 `infra/bootstrap.sh`，畫面上只剩 `BOT_STORE`、`GOOGLE_CLOUD_PROJECT`、`FIRESTORE_DATABASE`、`LIFF_ID` 與 LINE Secret（`LINE_CHANNEL_SECRET`、`LINE_CHANNEL_ACCESS_TOKEN`）。

### 2. GitHub Repo Variables 與 Workload Identity Federation
- **GitHub Repo Variables**（`NTHU-SA/NTHU-Chatbot` → Settings → Secrets and variables → Actions → Variables）：
  - 移除不再由 `ci.yml` 使用的變數：`GCP_WIF_PROVIDER_STAGING`、`GCP_WIF_PROVIDER_PROD`、`GCP_HOSTING_SA_STAGING`、`GCP_HOSTING_SA_PROD`、`AUTH0_CLIENT_ID_STAGING`、`AUTH0_CLIENT_ID_PROD`、`LIFF_ID_STAGING`、`LIFF_ID_PROD`。
- **Hosting Service Accounts 與 IAM**：
  - 移除 `nthu-chatbot-hosting` 與 `nthu-chatbot-prod-hosting` 的 `roles/firebasehosting.admin`、`roles/serviceusage.serviceUsageConsumer` 及 WIF 綁定後刪除這兩個 SA。
- **WIF Pools**：
  - 確認專案內無其他工作流程使用後，刪除 `github-actions` 與 `github-actions-prod` Workload Identity Pools：
    ```bash
    gcloud iam workload-identity-pools delete github-actions --location=global --project=nthusa-chatbot
    gcloud iam workload-identity-pools delete github-actions-prod --location=global --project=nthusa-chatbot
    ```

### 3. 舊 Firebase Hosting 與舊 Firestore 資料庫
- **舊 Firebase Hosting 網站**：確認 Cloudflare 切換完成且無流量後，刪除 `nthusa-chatbot-staging` 與 `nthusa-chatbot-prod`（以及若仍殘留的 `nthusa-chatbot`）：
  ```bash
  for site in nthusa-chatbot-staging nthusa-chatbot-prod; do
    curl -X DELETE \
      -H "Authorization: Bearer $(gcloud auth print-access-token)" \
      -H "x-goog-user-project: nthusa-chatbot" \
      "https://firebasehosting.googleapis.com/v1beta1/projects/nthusa-chatbot/sites/${site}"
  done
  ```
- **舊 Firestore 資料庫**：確認所有需要保留的資料皆已遷移／備份完成後再處理：
  - `prod` 資料庫有開啟刪除保護（`DELETE_PROTECTION=true`），刪除前須先解除：
    ```bash
    gcloud firestore databases update --database=prod --no-delete-protection --project=nthusa-chatbot
    gcloud firestore databases delete --database=prod --project=nthusa-chatbot
    ```
  - `(default)` 資料庫：視 GCP 專案需求決定刪除或清空舊集合（`users`、`conversations`、`identityLookup`、`quotaCarryover`、`guestSessions`、`guestBudgets`、`usageStats`、`modules`）。
- **清理 `NTHU-Chatbot` 中的暫存 `chat/` 目錄**（選用）：待獨立 Chat repository 正式運作穩定後，可另開 PR 自 `NTHU-Chatbot` 移除 `chat/`。
