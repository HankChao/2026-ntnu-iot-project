"""預測服務裡的一場晾衣。資料來源可以是資料庫（正式）或實驗的種子資料（clothes_predict/data）。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

import pandas as pd


@dataclass
class Label:
    """一場已結束晾衣的離線真值（labels.label 產生）。valid=False 的不能當紀錄或訓練資料。"""
    valid: bool
    reason: str               # 無效的原因；有效時是 "ok"
    w0: float = float("nan")      # 掛上時的重量（g）
    w_end: float = float("nan")   # 乾平台（g），= 這件衣物含夾的乾重
    loss: float = float("nan")    # 失水量（g）
    t_dry_h: float = float("nan") # 乾的時間（掛上後小時數）
    rate: float = float("nan")    # 等速期速率（g/h）


@dataclass
class Session:
    id: str
    garment_id: str
    m: pd.DataFrame                    # clothes_predict.data.load_session 格式（每分鐘一列，t_h 從掛上起算）
    started_at: datetime | None = None # 使用者按下開始的時間（UTC）；種子資料沒有
    label: Label | None = None         # 已結束而且標註過才有

    @property
    def minutes(self) -> int:
        return len(self.m)
