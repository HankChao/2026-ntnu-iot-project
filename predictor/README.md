# predictor — 衣物乾燥預測服務

依情境選方法，結果寫進 iot_server 的資料庫，網站只讀結果：
- 有乾重先驗（這件衣物有紀錄，或量過乾重）：EKF（純重量版）
- 新衣物沒量乾重：隨機森林（30 棵、深度 6、不用溫濕度）
- 都不能用：不寫預測，網站顯示起始估計（後端的歷史平均）

演算法在 `../clothes_predict`（和實驗共用同一份程式碼），這裡只有方法鏈、標註、訓練。選型依據見 `clothes_predict/README.md` 的實驗 C。

```bash
cd predictor
uv sync
uv run pytest            # 含「和實驗 C 結果逐場相同」的一致性測試
```

- 方法鏈與影子方法：`predictor.yaml`（`chain`、`shadow`）
- 新增方法：在 `src/predictor/methods/` 實作 `Method`（`available`、`predict`），再到 `methods/__init__.py` 的 `REGISTRY` 註冊

## 執行

正式環境跑在 Docker（`docker-compose.yml` 的 `predictor`，`profiles: [predict]`，所以 `make up` 不會啟動它）：

```bash
make up-predict              # 啟動（需要 make up 的 postgres、app；資料表由 app 建立）
docker compose stop predictor   # 停用：5 分鐘內網站自動退回起始估計
make predict-once            # 只跑一輪並印出結果（除錯）
make predict-train           # 立刻重新訓練隨機森林（也可以在網站設定頁按「立即重新訓練」）
make logs s=predictor
```

本機直接跑（資料庫在 Docker、port 5432）：`DATABASE_URL=postgres://maps6:<密碼>@localhost:5432/maps6 uv run python -m predictor once`。

每一輪（`interval_s`，預設 60 秒）：
1. **標註**：已結束、`dry`、還沒標過的真實紀錄 → `session_labels`（規則同實驗的 `evaluate.truth`：最後 30 分鐘要走平、失水 ≥ 10 g、至少 1 小時）。
2. **重新訓練**（隨機森林）：網站排的手動訓練（`predictor_requests`）。啟動時資料庫沒有可用模型，就直接用預先訓練好的 `models/rf-seed.joblib`（只用種子 10 場，`uv run python -m predictor.seed_model` 重新產生），不用先訓練；讀不到時才訓練一次。「有新的有效紀錄 N 分鐘後」和「每天固定時間」預設關閉，在網站設定頁開啟（`app_settings` 優先於 `predictor.yaml`，兩邊預設都是 null）。資料 = 種子 10 場 + 資料庫的有效紀錄；留一件衣物交叉驗證不比現行差 0.1 h 以上才換上。模型檔在 volume `predictor_models`（`/data/models/<version>.joblib`），紀錄在 `predict_models`。
3. **預測**：每一場晾衣中的真實紀錄，照 `chain` 選方法 → `session_predictions`（`shown = true` 是網站顯示的；`shadow` 的方法 `shown = false`）。設定頁關掉「即時預測」時跳過。
4. **狀態**：`predictor_status`（設定、模型版本、各步驟錯誤、下次自動訓練、最後一次訓練、這次啟動以來的錯誤、耗時），網站設定頁和衣夾詳細頁會顯示。

任何一步出錯只記在狀態裡，不會讓服務停掉；資料庫斷線時那一輪跳過。示範資料（`is_demo`）完全不碰。
