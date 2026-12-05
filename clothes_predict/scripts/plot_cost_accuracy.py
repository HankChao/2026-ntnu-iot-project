"""實驗 C 的圖：運算量 × 準確度（讀 benchmark_cost.py、experiment_hybrid.py 的輸出）。

    uv run python scripts/plot_cost_accuracy.py

x 軸：單次預測成本（毫秒，無狀態整場重算，log 軸）；y 軸：ETA MAE（小時）。每個情境一格。
輸出：out/C_cost_accuracy.png
"""
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from clothes_predict import plotstyle as ps
from clothes_predict.data import CSV_DIR, OUT_DIR
from clothes_predict.evaluate import SCENARIO_NAMES, SCENARIOS

YMAX = 3.2
LABEL = {"RF-30/d6", "RF-300/d∞", "EKF-純重量", "歷史平均", "Hybrid-1", "Hybrid-2b"}


def color(name):
    if name.startswith("EKF"):
        return ps.EKF
    if name.startswith("RF"):
        return ps.ML
    if name.startswith("Hybrid"):
        return "#6a4ce2"
    return ps.OTHER_DARK


ps.apply()
cost = pd.read_csv(CSV_DIR / "cost_accuracy.csv")
hyb = pd.read_csv(CSV_DIR / "hybrid_summary.csv")
hyb = hyb[hyb.method.str.startswith("Hybrid")]
df = pd.concat([cost[["scenario", "method", "eta_mae", "call_ms"]], hyb[["scenario", "method", "eta_mae", "call_ms"]]])
df["call_ms"] = df["call_ms"].clip(lower=0.03)

fig, axes = plt.subplots(1, 3, figsize=(16, 5.4), sharey=True)
for ax, sc in zip(axes, SCENARIOS):
    d = df[df.scenario == sc]
    for _, r in d.iterrows():
        y = min(r.eta_mae, YMAX)
        ax.scatter(r.call_ms, y, s=46, color=color(r.method), zorder=3, marker="^" if r.eta_mae > YMAX else "o")
        if r.method in LABEL:
            txt = r.method + (f"（{r.eta_mae:.1f}）" if r.eta_mae > YMAX else "")
            ax.annotate(txt, (r.call_ms, y), xytext=(5, 4), textcoords="offset points", fontsize=8, color=ps.TEXT)
    ax.set_xscale("log")
    ax.set_ylim(0, YMAX + 0.2)
    ax.set_title(f"{sc} {SCENARIO_NAMES[sc]}")
    ax.set_xlabel("單次預測成本（ms，整場重算，單執行緒，log）")
axes[0].set_ylabel("ETA 誤差（小時）")
ps.titles(fig, "C 運算量 × 準確度：哪個方法最划算？",
          "EKF（藍）在有乾重時最準，單次 ~20 ms；RF（橘）30 棵深度 6 和 300 棵一樣準，單次 ~1.6 ms、約 150–190 KB。\n"
          "混合方法（紫）沒有比單一方法準。灰點 = Ridge、XGBoost、LightGBM；藍色未標的是預設 EKF（風＋ADS）。三角形 = 超出 y 軸（括號內為實際值）。")
ps.save(fig, OUT_DIR / "C_cost_accuracy.png")
print(OUT_DIR / "C_cost_accuracy.png")
