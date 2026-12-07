# 衣物乾燥預測

晾衣中，網站的「預計乾燥時間」和「剩餘水分」由獨立的 Python 預測服務（`predictor/`）依重量即時算出。預測服務是選用的：沒有啟動、停掉或壞掉時，網站自動改用起始估計，其他功能不受影響。

選這兩個方法的實驗和數字見 `clothes_predict/README.md` 的實驗 C。

## 架構

```
ESP32 ──MQTT──▶ app（Bun）──▶ PostgreSQL ◀──讀原始資料、寫預測── predictor（Python，每 60 秒一輪）
                   │              ▲
                   │              └── session_predictions / session_labels / predict_models / predictor_status
                   ▼                  （predictor_requests：網站排的手動重新訓練）
                 web：GET /sessions/active 的 live 欄位、/sessions/:id/prediction、/prediction/status、設定頁
```

| 誰 | 做什麼 |
| --- | --- |
| `app/src/services/clothes/prediction.ts` | **起始估計**：這件衣物過去 `dry` 紀錄的平均，沒有就用材質預設值。開始晾衣時存成 `predicted_min`，也是後備 |
| `app/src/services/clothes/livePrediction.ts` | 替晾衣中的紀錄加上 `live`、預測服務狀態、重新訓練；表由 `app/src/db/schema/prediction.schema.ts`（`ensurePredictionSchema`，migration `014_prediction.sql`）建立，SQL 在 `db/repositories/prediction.repo.ts`，API 在 `routes/prediction.route.ts`、`garments.route.ts`（乾重）、`sessions.route.ts`（預測歷史） |
| `predictor/`（Python） | 標註、訓練、預測；演算法 import `clothes_predict/src/clothes_predict`（和實驗同一份程式碼） |
| `web/src/composables/usePrediction.ts` | 畫面規則（來源標籤、剩餘水分、已乾、收集資料中）和 API |

### 資料表歸屬

資料表都由 app 建立。predictor **只寫**下面的表，其他表一律只讀，示範資料（`is_demo`）完全不碰。

| 表 | 內容 |
| --- | --- |
| `session_predictions` | 每輪每場一筆（顯示的方法 `shown = true`，比較用的 shadow 方法 `false`）：`eta_at`、`progress`（0–1，隨機森林是時間比例）、`curve`（EKF 的濾波重量和未來重量，小時從 `started_at` 算）、`scenario`、`model_version` |
| `session_labels` | 已結束 `dry` 紀錄的離線真值：`valid`、`reason`、`w0_g`、`w_end_g`（乾平台）、`loss_g`、`t_dry_h`、`rate_gph`。改紀錄時間時 app 會刪掉，讓 predictor 重新標 |
| `predict_models` | 每次訓練一筆，每個方法最多一個 `active` |
| `predictor_status` | 單列（`id = 1`）：最後一輪的時間、設定、模型版本、各步驟錯誤、`schedule`（下次自動訓練）、`last_train`、`recent_errors` |
| `predictor_requests` | 網站排的手動重新訓練（`kind = 'retrain'`）。app 新增，predictor 只填 `started_at`、`done_at`、`result`（訓練結果或 `{error}`） |

app 只在 `garments`（`dry_weight_g`、`dry_weight_source`、`dry_weight_at`）和 `clips`（`clip_weight_g`）加欄位。

## 方法怎麼選

| 情境 | 條件 | 方法 | 實驗 C 的 ETA 誤差 |
| --- | --- | --- | --- |
| H | 這件衣物有有效紀錄 | **EKF**（純重量，乾重先驗 = 乾平台平均，sd = max(std, 5 g)） | 1.47 h |
| N1 | 沒紀錄，但量過乾重 | **EKF**（用衣夾量 sd 3 g，手動輸入 sd 6 g） | 1.41 h |
| N0 | 都沒有 | **隨機森林**（30 棵、深度 6、16 個特徵，不用溫濕度） | 1.89 h |
| — | 剛開始（不到 10 分鐘資料）、沒有重量校正、預測服務停止或關閉、示範衣夾 | 起始估計 | 2.3–2.8 h |

`predictor/predictor.yaml`：

```yaml
chain: [ekf, rf]   # 依序嘗試，第一個可用而且成功的顯示在網站
shadow: [rf]       # 另外算、只存不顯示，累積線上比較的資料
```

任一方法丟例外、回傳 None 或算不出有限的時間，就換下一個；全部失敗時這一場不寫預測，網站顯示起始估計。

### 網站什麼時候退回起始估計

`live.source = 'baseline'`，`eta_at` = `started_at + predicted_min`：

- 最新一筆 `shown` 預測超過 5 分鐘（`LIVE_MAX_AGE_MS`），例如預測服務停了
- 設定頁關掉「即時預測」（`app_settings.prediction_enabled = false`）
- 示範晾衣（一律）

剩餘水分 = 100 − 進度 %。EKF 的進度來自重量；隨機森林的進度只是「已晾時間 ÷ 預測時間」，畫面標「估計」，也不會據此說「已乾」。只有 EKF 進度 ≥ 95% 而且過了預計時間才顯示「已乾，可以收了」。

## 新衣物、舊衣物

| 狀況 | 預測 | 這次「已乾」收衣後 |
| --- | --- | --- |
| 新衣物，沒量乾重 | 隨機森林（估算） | 標註有效就有了乾平台，下次自動用 EKF |
| 新衣物，量過乾重 | EKF（N1） | 之後以紀錄的乾平台為主 |
| 舊衣物 | EKF（H） | 乾平台平均更新 |
| 提早收起、取消 | — | 不當紀錄 |
| 示範衣夾 | 起始估計＋原本的示範曲線 | 不變 |

**乾重**在衣物詳細頁設定（`POST /garments/:id/dry-weight`）：

- `{"source":"clip","clip_id":…}`（推薦）：乾衣服掛在衣夾上，讀這支衣夾最新的重量。含衣夾，和晾乾時的重量直接比較；衣夾正在晾衣、資料超過 3 分鐘、沒有重量校正、讀到 ≤ 1 g 時回 409。
- `{"source":"manual","clip_id":…,"grams":…}`：廚房秤的克數加上這支衣夾的 `clip_weight_g`（衣夾詳細頁設定，沒設回 409）。
- EKF 對乾重**偏輕**很敏感：先驗比實際輕，會以為還有很多水，預計時間拉得很長。所以推薦用衣夾量。

## 標註規則（`predictor/src/predictor/labels.py`）

和實驗的 `evaluate.truth` 相同。W_end = 最後 30 分鐘的中位數；乾的時間 = 進度 ≥ 0.95 持續 10 分鐘的起點。以下都成立才算有效紀錄：

- 結束方式是 `dry`
- 至少 1 小時、失水 ≥ 10 g
- 最後 30 分鐘斜率 ≥ −2 g/h（真的走平了）
- 乾的時間早於結束

**已知限制**：衣服一乾就收，最後沒有走平，標註會無效（`no_plateau`），這次不會變成紀錄。乾了以後多掛約 30 分鐘再收，紀錄才用得上。

## 訓練

- 預先訓練：`predictor/models/rf-seed.joblib` 是只用 10 場種子資料訓練好的模型（4 件衣物，交叉驗證 1.91 h，約 70 KB），跟著程式碼和 image 發布。資料庫沒有可用的 active 模型時（第一次啟動、模型檔不見）直接用它並記成 active，不用先訓練。種子資料、特徵、模型參數或 scikit-learn 版本改了要重新產生：`cd predictor && uv run python -m predictor.seed_model`（`tests/test_seed_model.py` 會檢查是否過期；過期或讀不到時服務退回啟動時訓練一次）。
- 時機：**預設只有手動**。自動訓練要自己開：「每天固定訓練」（例如台北時間 3 點，重啟不會多訓練一次；當天改成較晚的時間，當天仍會訓練）和「有新紀錄後」（新增有效紀錄 N 分鐘後）。
- 兩個時間在**設定頁「乾燥預測」**開啟（`app_settings` 的 `predict_retrain_hour`、`predict_retrain_delay_min`，`null` = 不自動，預設都是 `null`），優先於 `predictor.yaml` 的 `retrain_daily_hour`、`retrain_delay_min`。predictor 每輪開頭讀設定，所以最多約 1 分鐘生效。
- 手動：設定頁「立即重新訓練」（`POST /prediction/retrain` 新增一筆 `predictor_requests`，已有等待中的就沿用），predictor 下一輪處理，多筆等待中的只訓練一次；或 `make predict-train`。
- 資料：實驗的 10 場種子資料（`clothes_predict/data/*.csv`，`use_seed_data: true`）＋資料庫裡所有有效紀錄，每場權重相同。
- 上線判斷：留一件衣物交叉驗證，新模型的 MAE 不比現行的差 0.1 h 以上（`promote_tolerance_h`）才換上。每次都記一筆 `predict_models`。
- 模型檔：volume `predictor_models` 的 `/data/models/<version>.joblib`（約 150 KB）。檔案不見時改用預先訓練的模型。
- EKF 不需要訓練；它用的先驗（乾平台、失水量）每輪從紀錄現算。

## 操作

```bash
make up-predict                 # 啟動（make up 的 postgres、app 要先在跑）
docker compose stop predictor   # 停用，5 分鐘內網站退回起始估計
make predict-once               # 只跑一輪，印出結果
make predict-train              # 立刻重新訓練
make logs s=predictor
make test-predict               # pytest（本機需要 uv）
```

不想停服務、只想讓網站不用即時預測：設定頁關掉「即時預測」。預測服務仍會標註和訓練，只是不寫預測。

狀態：設定頁的「服務健康檢測」和「乾燥預測」區塊（模型、自動訓練排程、手動訓練、錯誤）、實體衣夾的詳細頁，或 `GET /api/v1/clothes/prediction/status`（`online` = 3 分鐘內有跑過一輪）。

錯誤：每一步（標註、手動訓練、自動訓練、預測、各方法）出錯只記在狀態裡，服務不會停。`recent_errors` 依「步驟 + 訊息」合併，記次數和第一次、最後一次的時間，最多 20 種，只保留這次啟動以來的（存在記憶體）；完整紀錄看 `make logs s=predictor`。

## API（`/api/v1/clothes`）

| API | 說明 |
| --- | --- |
| `GET /sessions/active` 等 | 每筆晾衣中的紀錄多 `live: {source, scenario, eta_at, progress, updated_at}`；已結束的是 `null` |
| `GET /sessions/:id/prediction` | 這場所有預測（`history`，含 shadow）和最新一條 EKF 曲線（`curve`） |
| `GET /prediction/status` | `{status: {enabled, online, updated_at, info, models, requests}}`（`requests` = 最近 5 筆手動訓練） |
| `POST /prediction/retrain` | 排一次手動重新訓練：新增回 201，沿用等待中的回 200，沒有資料庫回 503 |
| `POST /garments/:id/dry-weight`、`DELETE …` | 設定、清除乾重 |
| `PATCH /clips/:id` | 多接受 `clip_weight_g`（0–1000 或 null） |
| `GET/PATCH /api/v1/settings` | 多 `prediction_enabled`（預設 true）、`predict_retrain_hour`（0–23 或 null，預設 null）、`predict_retrain_delay_min`（0–1440 或 null，預設 null） |

現有欄位都沒改（`predicted_min` 照舊是起始估計），只加欄位。

## 新增或換掉一個方法

1. 在 `clothes_predict` 裡實驗，和現有方法比較（實驗 C 的流程）。
2. 在 `predictor/src/predictor/methods/` 新增一個檔案，實作 `Method`（`name`、`available(session, profile)`、`predict(session, profile) -> Prediction | None`）。
3. 在 `methods/__init__.py` 的 `REGISTRY` 註冊。
4. 先放進 `shadow` 累積線上資料，比較 `session_predictions` 裡 `shown = false` 的結果；確定比較好再放進 `chain`。

網站不用改：來源標籤沒有對應的名稱時直接顯示方法名稱（`usePrediction.ts` 的 `sourceLabel`）。

## 驗證

- `predictor/tests/test_parity.py`：EKF（H、N1）和隨機森林（N0）逐場等於實驗 C 的結果。
- `predictor/tests/test_service.py`：資料庫形狀的原始讀值和實驗的 `load_session` 一致、重量換算等於 app（衣夾-01：(169540 − 105836) ÷ 393.2 ≈ 162.0 g）、一輪的流程、每日重訓排程、網站設定改排程、手動訓練只跑一次、錯誤合併。
- `app/tests/prediction.test.ts`：`live` 的來源、逾時退回、乾重 API 檢查、重新訓練設定的檢查、沒有資料庫時回 503。
