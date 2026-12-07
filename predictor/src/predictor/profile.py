"""一場晾衣可用的衣物資料（profile），規則和實驗的 clothes_predict.evaluate.profile 相同，單位公克／小時。

情境（scenario）：
    H ：這件衣物有有效紀錄 → 乾重先驗 = 這些紀錄的乾平台平均，sd = max(標準差, 5 g)
    N1：沒有紀錄、但有量乾重（garments.dry_weight_g）→ 乾重先驗 = 量到的值，
        sd = 3 g（用衣夾量，含夾子）或 6 g（手動輸入 + 夾子重量，實驗的 MEASURED_WD_SD）
    N0：兩者都沒有 → 沒有乾重先驗（EKF 不能用，交給隨機森林）
失水量先驗 loss（隨機森林的特徵、EKF 沒乾重時的先驗）：H 用這件衣物的紀錄，其他用「其他衣物」的紀錄。
    loss_sd：H = max(標準差, 平均的 10%)；其他 = max(標準差, 平均的 40%)
history：有效紀錄的場次（Session.label.valid），可以包含實驗的種子資料。
"""
from __future__ import annotations

import numpy as np

from .session import Session

WD_SD_MIN = 5.0
WD_SD_CLIP = 3.0
WD_SD_MANUAL = 6.0   # = clothes_predict.evaluate.MEASURED_WD_SD


def build(garment_id: str, history: list[Session], dry_weight_g: float | None = None,
          dry_weight_source: str | None = None) -> dict:
    hist = [s for s in history if s.label is not None and s.label.valid]
    same = [s for s in hist if s.garment_id == garment_id]
    others = [s for s in hist if s.garment_id != garment_id]
    pr = dict(scenario="N0", garment=garment_id, wd=None, wd_sd=None, wd_source="none", loss=None, loss_sd=None,
              rate_hist=None, n_same=len(same), n_others=len(others))
    if same:
        loss = np.array([s.label.loss for s in same])
        ends = np.array([s.label.w_end for s in same])
        rates = [s.label.rate for s in same if np.isfinite(s.label.rate)]
        pr.update(scenario="H", loss=float(loss.mean()), loss_sd=max(float(loss.std()), 0.10 * float(loss.mean())),
                  wd=float(ends.mean()), wd_sd=max(float(ends.std()), WD_SD_MIN), wd_source="history",
                  rate_hist=float(np.mean(rates)) if rates else None)
        return pr
    if others:
        loss = np.array([s.label.loss for s in others])
        pr.update(loss=float(loss.mean()), loss_sd=max(float(loss.std()), 0.40 * float(loss.mean())))
    if dry_weight_g is not None:
        pr.update(scenario="N1", wd=float(dry_weight_g), wd_source=dry_weight_source or "manual",
                  wd_sd=WD_SD_CLIP if dry_weight_source == "clip" else WD_SD_MANUAL)
    return pr


def without_dry_weight(pr: dict) -> dict:
    """同一場、假裝沒有乾重（N0）。隨機森林只用這種 profile（它是用 N0 的特徵訓練的）。"""
    return dict(pr, wd=None, wd_sd=None, wd_source="none")
