"""實驗 B1（第一階段）：所有預測方法 × 三種情境，並依事先定好的規則選出「最佳 ML」給第二階段用。

    uv run python scripts/compare_ml_methods.py

情境（evaluate.fold）：
    H  有紀錄          ：測試 8 場（抹布 5、運動衫 3），profile 來自同衣物其他場，ML 訓練 = 測試場以外 9 場
    N0 新衣物・沒量     ：測試 10 場，拿掉這件衣物的所有場次（留一件衣物）
    N1 新衣物・有量乾重 ：測試 8 場，同 N0，profile 多一個實測乾重
方法：歷史平均、直線外推、EKF（兩段式＋風＋ADS）、Ridge、隨機森林、XGBoost、LightGBM、GP。
    方法只從 profile 拿衣物資訊；ML 的特徵、訓練、超參數見 clothes_predict/ml.py。
    隨機森林、XGBoost、LightGBM 各跑 5 個 seed，逐場誤差取平均，另報 5 個 seed 的平均誤差標準差。
指標：ETA MAE（實際乾燥時間 20%~90% 期間）；和 EKF 逐場配對比較（贏幾場、平均差、bootstrap 95% 信賴區間）。
選模型規則（事先定好）：5 個 ML 在 H、N0、N1 各自依平均 ETA MAE 排名，平均名次最小者為最佳；
    平手時選比較簡單的（Ridge < 隨機森林 < LightGBM < XGBoost < GP）。

輸出：out/B1_methods.png；out/csv/ml_summary.csv、ml_sessions.csv、ml_{H,N0,N1}_sessions.csv、best_ml.json
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from clothes_predict import ml  # noqa: E402

ml.ensure_openmp()

import json  # noqa: E402

import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from predict_history_mean import HistoryMean  # noqa: E402
from clothes_predict.ekf import EKF  # noqa: E402
from predict_linear import LinearExtrap  # noqa: E402

from clothes_predict import evaluate  # noqa: E402
from clothes_predict import plotstyle as ps  # noqa: E402
from clothes_predict.data import CSV_DIR, OUT_DIR  # noqa: E402
from clothes_predict.evaluate import SCENARIO_NAMES, SCENARIOS  # noqa: E402

SEEDS = [0, 1, 2, 3, 4]
BASELINES = [
    ("歷史平均", HistoryMean),
    ("直線外推", LinearExtrap),
    ("EKF", lambda p: EKF(p, "twophase", "inflate", True)),
]
METHOD_ORDER = [b[0] for b in BASELINES] + ml.MODEL_NAMES


def plot_b1(per_by_sc, best):
    """每個情境一格：每個方法一條長條（平均 ETA MAE）＋每場一個點。EKF、最佳 ML 上色，其他灰色。"""
    XMAX = 10
    fig, axes = plt.subplots(1, 3, figsize=(16, 5.2), sharex=True)
    names = METHOD_ORDER[::-1]
    for ax, sc in zip(axes, SCENARIOS):
        per_method = per_by_sc[sc]
        for y, name in enumerate(names):
            vals = np.array([p["eta_mae"] for p in per_method[name]])
            c = ps.EKF if name == "EKF" else ps.ML if name == best else ps.OTHER
            mu = vals.mean()
            ax.barh(y, min(mu, XMAX), 0.6, color=c)
            ax.scatter(np.minimum(vals, XMAX), y + np.linspace(-0.18, 0.18, len(vals)), s=9, color=ps.TEXT, zorder=3,
                       alpha=0.7, lw=0)
            out = int((vals > XMAX).sum())
            txt = f"{mu:.2f}" + (f"（{out} 場 > {XMAX} h）" if out else "")
            inside = mu > XMAX - 2.5
            ax.text(XMAX - 0.1 if inside else mu + 0.15, y + 0.36, txt, va="center", fontsize=8.5, color=ps.TEXT,
                    ha="right" if inside else "left")
        ax.set_yticks(range(len(names)), names)
        ax.set_xlim(0, XMAX)
        ax.grid(axis="y", visible=False)
        ax.set_title(f"{sc} {SCENARIO_NAMES[sc]}（{len(per_method['EKF'])} 場）")
        ax.set_xlabel("ETA 誤差（小時；長條 = 平均，點 = 每場）")
    ps.titles(fig, "B1 哪個方法預測乾燥時間最準？",
              "有紀錄（H）和新衣物有量乾重（N1）：EKF 平均最準，但和樹模型的差距不顯著。新衣物沒量（N0）：EKF 壞掉，ML 都比較好。\n"
              f"依三種情境的平均名次選出最佳 ML：{best}（橘色），第二階段只用它和 EKF。")
    ps.save(fig, OUT_DIR / "B1_methods.png")


ps.apply()
CSV_DIR.mkdir(parents=True, exist_ok=True)
data = evaluate.all_sessions()
summary, per_rows, per_by_sc = [], [], {}

for sc in SCENARIOS:
    tests = evaluate.test_indices(data, sc)
    ids = [data[i][0]["id"] for i in tests]
    print(f"\n==== 情境 {sc}（{SCENARIO_NAMES[sc]}）：測試 {len(tests)} 場 ====")
    folds = [evaluate.fold(data, i, sc) for i in tests]
    for f in folds:
        p = f["profile"]
        wd = f"{p['wd']:.1f} g（{p['wd_source']}）" if p["wd"] is not None else "無"
        print(f"  測試 {p['id']:10} ← 訓練 {', '.join(p['train_ids'])}")
        print(f"  {'':15} 失水量先驗 {p['loss']:.0f}±{p['loss_sd']:.0f} g（{p['source']}）；乾重先驗 {wd}")
    per_method, seed_sd = {}, {}
    for name, make in BASELINES:
        res = evaluate.replay(make, data, sc)
        per_method[name] = [evaluate.session_metrics(r) for r in res]
    for name in ml.MODEL_NAMES:
        by_seed = []
        for seed in (SEEDS if name in ml.SEEDED else [0]):
            res = [ml.run_fold(data, f, name, seed)[0] for f in folds]
            by_seed.append([evaluate.session_metrics(r) for r in res])
        per = []                      # 逐場取 seed 平均
        for k in range(len(tests)):
            row = dict(by_seed[0][k])
            for key in ("eta_mae", "err@25", "err@50", "err@75"):
                row[key] = float(np.mean([s[k][key] for s in by_seed]))
            per.append(row)
        per_method[name] = per
        if name in ml.SEEDED:
            seed_sd[name] = float(np.std([np.mean([p["eta_mae"] for p in s]) for s in by_seed]))

    ekf = per_method["EKF"]
    print(f"\n  {'方法':10} {'ETA MAE':>9} {'seed sd':>8} {'S1–S5':>7} {'S6–S10':>7}   和 EKF 比：贏/場數  平均差 [95% CI]  結論")
    for name in METHOD_ORDER:
        per = per_method[name]
        sm = evaluate.summarize(per)
        pv = evaluate.paired_vs(per, ekf) if name != "EKF" else None
        sd = f"{seed_sd[name]:8.2f}" if name in seed_sd else " " * 8
        cmp = (f"{pv['wins']:>2}/{pv['n']:<2}  {pv['mean_diff']:+5.2f} [{pv['ci_lo']:+5.2f}, {pv['ci_hi']:+5.2f}]  {pv['verdict']}"
               if pv else "（對照組）")
        print(f"  {name:10} {sm['eta_mae']:9.2f} {sd} {sm['eta_mae_old']:7.2f} {sm['eta_mae_new']:7.2f}   {cmp}")
        summary.append(dict(scenario=sc, method=name, **sm, seed_sd=seed_sd.get(name, np.nan),
                            **({f"vs_ekf_{k}": v for k, v in pv.items()} if pv else {})))
        per_rows += [dict(scenario=sc, method=name, **p) for p in per]
    wide = pd.DataFrame([dict(method=n, **{p["id"]: p["eta_mae"] for p in per_method[n]}) for n in METHOD_ORDER])
    wide = wide.set_index("method")[ids]
    print("\n  每場 ETA MAE（小時）")
    print("  " + wide.round(2).to_string().replace("\n", "\n  "))
    wide.to_csv(CSV_DIR / f"ml_{sc}_sessions.csv")
    per_by_sc[sc] = per_method

# 選模型：5 個 ML 在三種情境各自排名，取平均名次；平手選簡單的
sm_df = pd.DataFrame(summary)
mlr = sm_df[sm_df.method.isin(ml.MODEL_NAMES)].copy()
mlr["rank"] = mlr.groupby("scenario")["eta_mae"].rank(method="min")
ranks = mlr.pivot(index="method", columns="scenario", values="rank")[list(SCENARIOS)]
ranks["平均名次"] = ranks.mean(axis=1)
ranks["簡單順序"] = [ml.MODEL_NAMES.index(n) for n in ranks.index]
ranks = ranks.sort_values(["平均名次", "簡單順序"])
best = ranks.index[0]
print("\n==== 選模型（各情境依平均 ETA MAE 排名）====")
print(ranks.drop(columns="簡單順序").to_string())
print(f"最佳 ML：{best}")
(CSV_DIR / "best_ml.json").write_text(json.dumps(dict(best=best, mean_rank=ranks["平均名次"].to_dict()),
                                                 ensure_ascii=False, indent=2))

sm_df.to_csv(CSV_DIR / "ml_summary.csv", index=False)
pd.DataFrame(per_rows).to_csv(CSV_DIR / "ml_sessions.csv", index=False)
plot_b1(per_by_sc, best)
print(OUT_DIR / "B1_methods.png")
for f in ("ml_summary.csv", "ml_sessions.csv", "best_ml.json"):
    print(CSV_DIR / f)
