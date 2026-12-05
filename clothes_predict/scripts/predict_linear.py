"""基準方法：直線外推 —— 最近 60 分鐘的斜率外推到「乾」。

    uv run python scripts/predict_linear.py --scenario N1

「乾」的重量：profile 有乾重 wd 時 = wd + 5% ×（W0 − wd）；沒有時 = W0 − 95% × 先驗失水量。
"""
import argparse

import numpy as np

from clothes_predict.evaluate import DRY_LEVEL, SCENARIOS, Prediction, replay

SKIP = 5   # 掛上後前 5 分鐘還在晃，不拿來算斜率


class LinearExtrap:
    def __init__(self, prior):
        self.L, self.wd = prior["loss"], prior.get("wd")
        self.t, self.w = [], []

    def update(self, obs):
        self.t.append(obs["t_h"])
        self.w.append(obs["w"])

    def predict(self):
        t, w = np.array(self.t), np.array(self.w)
        w0 = float(np.median(w[:5]))
        L = w0 - self.wd if self.wd is not None and w0 > self.wd else self.L
        k = max(SKIP, len(t) - 60)
        slope = np.polyfit(t[k:], w[k:], 1)[0] if len(t) - k >= 5 else np.nan
        w_now = float(np.median(w[-5:]))
        left = w_now - (w0 - DRY_LEVEL * L)
        if left <= 0:
            t_rem = 0.0
        elif not np.isfinite(slope) or slope >= -1e-6:
            t_rem = np.inf
        else:
            t_rem = left / -slope
        return Prediction((w0 - w_now) / L, t[-1] + t_rem, w0 - L)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", choices=list(SCENARIOS), default="H")
    a = ap.parse_args()
    replay(LinearExtrap, scenario=a.scenario, name=f"linear_{a.scenario}")
