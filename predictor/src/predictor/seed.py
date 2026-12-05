"""實驗的種子資料（clothes_predict/data 的 10 場）轉成 Session，給隨機森林訓練、失水量先驗用。

種子場次的衣物 id 用 "seed:<名稱>"，不會和資料庫的衣物（UUID）混在一起，所以不會被當成網站某件衣物的紀錄。
"""
from __future__ import annotations

from clothes_predict.data import SESSIONS, load_session

from . import labels
from .session import Session


def seed_sessions() -> list[Session]:
    out = []
    for s in SESSIONS:
        m = load_session(s)
        out.append(Session(id=f"seed:{s['id']}", garment_id=f"seed:{s['garment']}", m=m, label=labels.label(m, "dry")))
    return out
