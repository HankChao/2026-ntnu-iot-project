"""把各方法放在一起比：預測乾燥時間的誤差隨「經過時間 / 實際乾燥時間」的變化。

    uv run python scripts/compare_methods.py

指標（只看還沒乾的期間 20%~90%）：
    ETA MAE：|預測乾燥時間 - 實際| 的平均（小時）
    相對誤差：同上除以實際乾燥時間
    進度 MAE：線上估計進度和真值的平均差
另外分開列出舊 5 場（參數是看它們調的）與 S6 以後（參數凍結後的外部驗證），以及 S4（有開電風扇）在「最後一次開風扇後 15/30/60 分鐘」的預測：
開風扇前不可能知道之後會開，所以看的是開了以後多快修正。
"""
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).parent))
from predict_curve_fit import CurveFit  # noqa: E402
from predict_history_mean import HistoryMean  # noqa: E402
from predict_kalman import EKF  # noqa: E402

from clothes_predict import evaluate  # noqa: E402
from clothes_predict.data import OUT_DIR, setup_font  # noqa: E402

# (名稱, 建立估計器, 失水量先驗是否只用同一件衣物, 乾重先驗來源)
METHODS = [
    ("EKF 兩段式 風+ADS", lambda p: EKF(p, "twophase", "inflate", True), True, "measured"),
    ("EKF 兩段式 風+ADS 乾重先驗(量乾重)", lambda p: EKF(p, "twophase", "inflate", True, wd_prior=True), True, "measured"),
    ("EKF 兩段式 風+ADS 乾重先驗(歷史)", lambda p: EKF(p, "twophase", "inflate", True, wd_prior=True), True, "history"),
    ("EKF 兩段式 風+ADS 先驗不分", lambda p: EKF(p, "twophase", "inflate", True), False, "measured"),
    ("EKF 兩段式 ADS", lambda p: EKF(p, "twophase", "off", True), True, "measured"),
    ("EKF 兩段式 風", lambda p: EKF(p, "twophase", "inflate", False), True, "measured"),
    ("EKF 兩段式 純重量", lambda p: EKF(p, "twophase", "off", False), True, "measured"),
    ("EKF 指數 純重量", lambda p: EKF(p, "exp", "off", False), True, "measured"),
    ("擬合 兩段式+先驗", lambda p: CurveFit(p, "twophase", True), True, "measured"),
    ("擬合 兩段式 無先驗", lambda p: CurveFit(p, "twophase", False), True, "measured"),
    ("歷史平均", HistoryMean, True, "measured"),
]


def fan_onset(m):
    """最後一次「連續 3 分鐘以上有風」開始的時間（小時），沒有就回 None。"""
    windy = (m["wind"] > evaluate.WIND_ON).to_numpy()
    t = m["t_h"].to_numpy()
    onset = None
    for k in range(10, len(t) - 2):
        if windy[k] and windy[k + 1] and windy[k + 2] and not windy[k - 1]:
            onset = t[k]
    return onset


# 記錄每場 EKF 的 ADS 觀測在什麼時候觸發（只看第一個方法）
ads_fired = {}


def tracking(make):
    def wrap(prior):
        est = make(prior)
        ads_fired[prior["_session"]["id"]] = est
        return est
    return wrap


setup_font()
data = evaluate.all_sessions()
evaluate.plot_results = lambda *a, **k: None   # 這裡不畫各方法的大圖
evaluate.print_summary = lambda *a, **k: None
bins = np.linspace(0.1, 1.0, 10)
fig, ax = plt.subplots(figsize=(9, 5))
rows = []
print(f"{'方法':26} {'ETA MAE':>8} {'排除S4':>7} {'S1–S5':>7} {'S6–S10':>7} {'進度MAE':>8}   S4 開風扇後 +15/+30/+60 分（實際 {data[3][2]['t_dry']:.2f}h）")
for idx, (name, make, same_garment, dry) in enumerate(METHODS):
    evaluate.PRIOR_MODE.update(same_garment=same_garment, dry=dry)
    res = evaluate.replay(tracking(make) if idx == 0 else make, data, name)
    fan = []
    for r in res:
        on = fan_onset(r["m"]) if r["sess"].get("fan") else None
        if on is not None:
            log = r["log"]
            for dt in (0.25, 0.5, 1.0):
                k = min(np.searchsorted(log[:, 0], on + dt), len(log) - 1)
                fan.append(log[k, 1])
    per = [evaluate.session_metrics(r) for r in res]
    sm = evaluate.summarize(per)
    rows += [dict(method=name, **p) for p in per]
    print(f"{name:26} {sm['eta_mae']:8.2f} {sm['eta_mae_nofan']:7.2f} {sm['eta_mae_old']:7.2f} {sm['eta_mae_new']:7.2f} {sm['progress_mae']:8.3f}   "
          + " ".join(f"{v:5.2f}" for v in fan))
    frac, rel_e = [], []
    for r in res:
        log, td = r["log"], r["truth"]["t_dry"]
        f = log[:, 0] / td
        ok = (f >= evaluate.EVAL_FROM) & (f <= evaluate.EVAL_TO)
        frac += list(f[ok]); rel_e += list(np.abs(np.clip(log[ok, 1], 0, 5 * td) - td) / td)
    frac, rel_e = np.array(frac), np.array(rel_e)
    idx_b = np.digitize(frac, bins)
    ys = [np.mean(rel_e[idx_b == i]) if np.any(idx_b == i) else np.nan for i in range(1, len(bins))]
    ax.plot((bins[:-1] + bins[1:]) / 2, ys, marker="o", label=name)

# 每場 ETA MAE（方法 × 場次），場次少，看每場比看平均可靠
table = pd.DataFrame(rows)
wide = table.pivot(index="method", columns="id", values="eta_mae").reindex([m[0] for m in METHODS])[[d[0]["id"] for d in data]]
print("\n每場 ETA MAE（小時；實際乾燥時間 20%~90% 期間）")
print(wide.round(2).to_string())
print("\nEKF 兩段式 風+ADS 的 ADS 觀測觸發時間（掛上後小時數 / 實際乾燥時間）")
for s, m, tr in data:
    t = ads_fired[s["id"]].ads_t
    when = "未觸發" if t is None else f"{t:5.2f}h（進度真值 {np.interp(t, m['t_h'], tr['progress']):.2f}）"
    print(f"  {s['id']:10} {when} / {tr['t_dry']:.2f}h")
table.to_csv(OUT_DIR / "compare_methods_sessions.csv", index=False)

ax.set_xlabel("經過時間 / 實際乾燥時間")
ax.set_ylabel("預測乾燥時間相對誤差（越低越好）")
ax.set_ylim(0, 1.5)
ax.grid(alpha=0.3)
ax.legend(fontsize=7)
ax.set_title(f"各方法比較（{len(data)} 場；先驗用留一法）")
fig.tight_layout()
out = OUT_DIR / "compare_methods.png"
fig.savefig(out, dpi=110)
print(out)
