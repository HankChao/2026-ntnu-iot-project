# 網站前後端架構重構任務說明（Agent Prompt）

本文件為 `HankChao/2026-ntnu-iot-project`（智慧衣夾與 MAPS 空氣盒子 IoT 伺服器）全站重構的執行指引，方便協作者或 AI Coding Agent 快速上手並依序完成重構與開立 PR。

## 相關 GitHub Issues 總覽

| 執行順序 | Issue | 標題 | 說明 |
| :---: | :---: | :--- | :--- |
| **1** | [#26](https://github.com/HankChao/2026-ntnu-iot-project/issues/26) | `[Backend] 後端依 Hono 官方架構重構分層與資料庫效能優化` | Phase 1：Routes / Services / Repositories / Schema 分層 + 消除 DB N+1 與雙重查詢 |
| **2** | [#25](https://github.com/HankChao/2026-ntnu-iot-project/issues/25) | `[Realtime] 統一單例 WebSocket 通訊與衣夾即時推送（取代高頻輪詢）` | Phase 2：後端擴充 `/ws` 事件 + 前端單例 `wsClient` + 衣夾頁有新讀值才更新 |
| **3** | [#27](https://github.com/HankChao/2026-ntnu-iot-project/issues/27) | `[Frontend] 前端 API 層統一、消除多餘輪詢與路由懶載入優化` | Phase 3A：統一 `web/src/api/`、移除多餘輪詢、路由 Code Splitting |
| **4** | [#28](https://github.com/HankChao/2026-ntnu-iot-project/issues/28) | `[Frontend] 空氣盒子舊頁面（DeviceDetailView / HistoryView）元件拆解與即時化` | Phase 3B：拆解破千行空氣盒子頁面為 `components/airbox/*` 並接入 WS |

---

## 給 AI Agent 的任務 Prompt

你現在要協助重構 `HankChao/2026-ntnu-iot-project`（智慧衣夾與 MAPS 空氣盒子 IoT 伺服器）的網站前後端架構、即時通訊與效能。

### 1. 先讀專案規範與 Issue
開始寫任何程式碼前，請先完成以下閱讀：
1. 閱讀專案根目錄的 `AGENTS.md`（`CLAUDE.md` 為指向它的 symlink），務必嚴格遵守裡面的所有規則（特別是：不得用假資料冒充真資料、DB 失敗回 503、UUID 參數寫 `${id}::uuid`、JSONB 寫 `${JSON.stringify(v)}::text::jsonb`、不破壞既有資料表與 API 契約）。
2. 使用 `gh issue view <編號>` 或至 GitHub 查看本次重構的四張 Issue（依相依順序排列）：
   - **Step 1 — #26**：`[Backend] 後端依 Hono 官方架構重構分層與資料庫效能優化`
   - **Step 2 — #25**：`[Realtime] 統一單例 WebSocket 通訊與衣夾即時推送（取代高頻輪詢）`
   - **Step 3 — #27**：`[Frontend] 前端 API 層統一、消除多餘輪詢與路由懶載入優化`
   - **Step 4 — #28**：`[Frontend] 空氣盒子舊頁面（DeviceDetailView / HistoryView）元件拆解與即時化`

> 若你是單獨接手其中一張 Issue，請確認前置 Issue 是否已合併進 `dev`；若一次負責全部，請按 **#26 → #25 → #27 → #28** 順序，**每張 Issue 獨立開一個分支與一張 PR**，避免 PR 過大難以 review。

### 2. Git 分支與 PR 流程
一律從最新的 `dev` 分支切出 feature/refactor 分支，完成後開 PR 合併回 `dev`（**不要直接推 `dev` 或 `main`**）：

```bash
git fetch origin
git checkout dev
git pull origin dev
# 依你負責的 Issue 命名分支，例如：
# refactor/backend-hono-layers    (#26)
# feat/unified-ws-clothes-raw     (#25)
# refactor/frontend-api-perf      (#27)
# refactor/airbox-views-split     (#28)
git checkout -b <branch-name>
```

### 3. 核心技術約束（不可破壞）
- **API 100% 向後相容**：所有 `/api/v1/*` 路徑、回應 JSON 欄位、HTTP 狀態碼（400/404/409/503）、MQTT topic（`clothes/+/raw`、`clothes/+/fw`、`MAPS/+/...`）與 ESP32 OTA 下載端點必須維持相容。
- **通訊原則**：初始載入／歷史查詢／CSV 匯出／CRUD 寫入走 REST；即時狀態與感測增量更新統一走全站單例 WebSocket `/ws`（不引入 SSE，不額外加複雜套件）。
- **保持簡潔**：依 Hono 官方建議與 Vue 3 實務分層即可，不要引入 ORM 或過度抽象。

### 4. 完成前必跑的驗證
每次開 PR 前請確認以下指令全數通過（無任何錯誤）：
```bash
# 1. 後端單元測試（不需要啟動資料庫）
cd app && bun test

# 2. 前端型別檢查（請用 Makefile 的指令，不要直接跑 web/node_modules 的舊 vue-tsc）
make typecheck

# 3. 前端正式建置（確認無 build 錯誤與 chunk 拆分正常）
cd web && bun run build
```

### 5. 提交 PR 規範
1. Push 分支至 `origin`：
   ```bash
   git push -u origin <branch-name>
   ```
2. 使用 `gh pr create --base dev`（或在 GitHub 網頁）開啟 Pull Request，目標分支選 **`dev`**：
   - PR 內容第一行加上 `Closes #<Issue編號>`（合併後自動關閉對應 Issue）。
   - 簡述變更架構、效能改善點、以及上述測試／建置驗證結果。
   - 若有修改通訊協定或目錄架構，請一併更新 `AGENTS.md`（及必要時更新 `docs/`）。
