"""predictor.yaml 設定（沒寫的用預設值）。路徑可用環境變數 PREDICTOR_CONFIG 指定。"""
from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path

import yaml

from .methods import REGISTRY


@dataclass
class Config:
    chain: list[str] = field(default_factory=lambda: ["ekf", "rf"])   # 依序嘗試，第一個成功的顯示在網站
    shadow: list[str] = field(default_factory=lambda: ["rf"])         # 另外算、只存不顯示（線上比較用）
    interval_s: int = 60                  # 多久預測一次
    use_seed_data: bool = True            # 隨機森林訓練、失水量先驗要不要加上實驗的 10 場
    retrain_delay_min: int | None = None  # 有新的有效紀錄後，等多久再重新訓練（None = 不自動）
    retrain_daily_hour: int | None = None # 每天幾點（台北時間）固定重新訓練一次（None = 不自動）
    promote_tolerance_h: float = 0.1      # 新模型交叉驗證誤差最多可以比現行的差多少（小時）
    model_dir: str = "/data/models"       # 模型檔（joblib）放哪裡
    # 預先用種子資料訓練好的模型（相對於 predictor/）；資料庫沒有可用模型時直接用它，不用先訓練。null = 不用
    seed_model: str | None = "models/rf-seed.joblib"

    def __post_init__(self):
        unknown = [n for n in [*self.chain, *self.shadow] if n not in REGISTRY]
        if unknown:
            raise ValueError(f"predictor.yaml 有未知的方法：{unknown}（可用：{sorted(REGISTRY)}）")


def load(path: str | Path | None = None) -> Config:
    path = Path(path or os.environ.get("PREDICTOR_CONFIG") or Path(__file__).resolve().parents[2] / "predictor.yaml")
    raw = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    known = {f.name for f in fields(Config)}
    extra = set(raw or {}) - known
    if extra:
        raise ValueError(f"predictor.yaml 有未知的設定：{sorted(extra)}")
    return Config(**(raw or {}))
