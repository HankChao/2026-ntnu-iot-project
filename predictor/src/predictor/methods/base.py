"""預測方法的共同介面。新增方法：在 methods/ 加一個檔案實作 Method，再到 methods/__init__.py 的 REGISTRY 註冊，
predictor.yaml 的 chain／shadow 就能用它的名稱。網站只讀 session_predictions，不需要改。"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from ..session import Session

MIN_MINUTES = 10   # 掛上後前 10 分鐘不預測（和實驗的 evaluate.eval_steps、ml.MIN_K 相同）


@dataclass
class Prediction:
    method: str
    t_dry_h: float                       # 預測「乾」的時間（掛上後小時數）
    progress: float | None = None        # 目前乾燥進度 0~1；方法沒有就 None
    past_t: list[float] = field(default_factory=list)     # 濾波後的過去重量曲線（小時、公克），可以空
    past_w: list[float] = field(default_factory=list)
    future_t: list[float] = field(default_factory=list)   # 預測的未來重量曲線
    future_w: list[float] = field(default_factory=list)
    model_version: str | None = None


class Method(Protocol):
    name: str

    def available(self, session: Session, profile: dict) -> bool:
        """這一場現在能不能用這個方法（資料夠不夠、需要的乾重或模型有沒有）。"""
        ...

    def predict(self, session: Session, profile: dict) -> Prediction | None:
        """用 session.m 的全部資料（到現在為止）預測。算不出來回 None，出錯可以直接丟例外（方法鏈會換下一個）。"""
        ...


def enough_data(session: Session) -> bool:
    return session.minutes > MIN_MINUTES


def thin(t, w, n=200):
    """曲線最多留 n 點（存進資料庫用）。"""
    if len(t) <= n:
        return [float(x) for x in t], [float(x) for x in w]
    idx = [round(i * (len(t) - 1) / (n - 1)) for i in range(n)]
    return [float(t[i]) for i in idx], [float(w[i]) for i in idx]
