"""隨機森林：新衣物沒量乾重（N0）時用。實驗 C1：30 棵、深度 6、不用溫濕度，N0 1.91 h，單次約 1.6 ms，模型約 150–190 KB。

特徵是 clothes_predict.ml 的 FEATURES 拿掉溫濕度（16 個）；一律用 N0 的 profile（沒有乾重），和訓練一致。
輸出剩餘時間；進度用「經過時間 ÷ 預測乾燥時間」近似（實驗 C2：N0 進度誤差 0.109）。模型由 train.py 訓練。
"""
from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
from clothes_predict import ml

from .. import profile as profiles
from ..session import Session
from .base import Prediction, enough_data

FEATURES = [c for c in ml.FEATURES if c not in ml.GROUPS["溫濕度"]]


class RfMethod:
    name = "rf"

    def __init__(self, bundle: dict | None = None):
        self.bundle = bundle

    @classmethod
    def from_file(cls, path: Path) -> "RfMethod":
        return cls(joblib.load(path) if Path(path).exists() else None)

    @property
    def version(self) -> str | None:
        return self.bundle["version"] if self.bundle else None

    def available(self, session: Session, profile: dict) -> bool:
        return self.bundle is not None and enough_data(session) and profile.get("loss") is not None

    def predict(self, session: Session, profile: dict) -> Prediction | None:
        k = session.minutes - 1
        X = ml.features_from_base(ml.compute_base(session.m), profiles.without_dry_weight(profile), [k])[FEATURES]
        rem = float(self.bundle["model"].predict(X)[0])
        t_now = float(session.m["t_h"].iloc[k])
        t_dry = t_now + max(rem, 0.0)
        if not np.isfinite(t_dry):
            return None
        progress = min(t_now / t_dry, 1.0) if t_dry > 0 else 1.0
        return Prediction(self.name, t_dry, progress, model_version=self.version)
