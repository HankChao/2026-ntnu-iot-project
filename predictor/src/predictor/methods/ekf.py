"""EKF（純重量版）：有乾重先驗（H、N1）時用。實驗 C1：H 1.47 h、N1 1.41 h，單次整場重算約 20 ms。

每次都用整場資料從頭濾波（不保存狀態），所以服務重啟、換衣物都不用特別處理。
"""
from __future__ import annotations

import math

from clothes_predict.data import obs_frame
from clothes_predict.ekf import EKF

from ..session import Session
from .base import Prediction, enough_data, thin


class EkfMethod:
    name = "ekf"

    def available(self, session: Session, profile: dict) -> bool:
        return enough_data(session) and profile.get("wd") is not None

    def predict(self, session: Session, profile: dict) -> Prediction | None:
        est = EKF(dict(profile), "twophase", wind="off", ads=False)
        for obs in obs_frame(session.m).to_dict("records"):
            est.update(obs)
        if est.x is None:
            return None
        p = est.predict()
        if not math.isfinite(p.t_dry):
            return None
        past_t, past_w = thin(p.past_t, p.past_w)
        fut_t, fut_w = thin(p.future_t, p.future_w, 120)
        progress = float(min(max(p.progress, 0.0), 1.0)) if math.isfinite(p.progress) else None
        return Prediction(self.name, float(p.t_dry), progress, past_t, past_w, fut_t, fut_w)
