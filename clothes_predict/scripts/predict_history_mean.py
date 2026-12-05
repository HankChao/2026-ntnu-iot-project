"""基準方法：歷史平均 —— 整場都預測「過去乾燥時間的平均」，不看即時資料。

    uv run python scripts/predict_history_mean.py --scenario H

過去乾燥時間來自 profile["t_hist"]：H 是同一件衣物的其他場，N0／N1 是其他衣物的所有場（見 evaluate.profile）。
"""
import argparse

import numpy as np

from clothes_predict.evaluate import SCENARIOS, Prediction, replay


class HistoryMean:
    def __init__(self, prior):
        self.t_dry = float(np.mean(prior["t_hist"]))
        self.t = 0.0

    def update(self, obs):
        self.t = obs["t_h"]

    def predict(self):
        return Prediction(min(self.t / self.t_dry, 1.0), max(self.t_dry, self.t), np.nan)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenario", choices=list(SCENARIOS), default="H")
    a = ap.parse_args()
    replay(HistoryMean, scenario=a.scenario, name=f"history_mean_{a.scenario}")
