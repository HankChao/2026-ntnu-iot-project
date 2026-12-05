"""已結束晾衣的自動標註（離線真值）。使用者按「已乾」的時間通常比真的乾晚，不能當真值。

規則和實驗相同（clothes_predict.evaluate.truth）：
    W0     ：第 3~8 分鐘的中位數
    W_end  ：最後 30 分鐘的中位數（乾平台）
    乾的時間：重量進度 >= 0.95 而且持續 10 分鐘的第一分鐘
另外檢查這場能不能用：
    - 只有 outcome = "dry" 的才標（"early" 提早收、沒乾；"cancel" 會被刪掉）
    - 至少 1 小時、失水量至少 10 g
    - 最後 30 分鐘要走平：斜率 >= -2 g/h（實驗 10 場的平台最陡 -1.44 g/h，等速期 5.7~35.8 g/h）
    - 乾的時間要落在結束之前（找不到「持續 10 分鐘 >= 0.95」代表還沒乾就收了）
乾了以後至少要再掛 30 分鐘，平台才量得到；太早收的「已乾」紀錄會是無效。
"""
from __future__ import annotations

import numpy as np
from clothes_predict import evaluate

from .session import Label

MIN_HOURS = 1.0
MIN_LOSS_G = 10.0
PLATEAU_MIN = 30
PLATEAU_MIN_SLOPE = -2.0   # g/h


def label(m, outcome: str = "dry") -> Label:
    if outcome != "dry":
        return Label(False, f"outcome={outcome}")
    if len(m) < 2 or m["t_h"].iloc[-1] < MIN_HOURS:
        return Label(False, "too_short")
    t, w = m["t_h"].to_numpy(), m["w"].to_numpy()
    tail = t >= t[-1] - PLATEAU_MIN / 60
    slope = float(np.polyfit(t[tail], w[tail], 1)[0]) if tail.sum() >= 5 else np.nan
    tr = evaluate.truth(m)
    out = Label(False, "", tr["w0"], tr["w_end"], tr["loss"], tr["t_dry"], tr["rate"])
    if not tr["loss"] >= MIN_LOSS_G:
        out.reason = "small_loss"
    elif not slope >= PLATEAU_MIN_SLOPE:
        out.reason = "no_plateau"
    elif tr["t_dry"] >= t[-1]:
        out.reason = "not_dry"
    else:
        out.valid, out.reason = True, "ok"
    return out
