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
