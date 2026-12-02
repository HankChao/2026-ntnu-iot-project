"""實驗 B：其他預測方法的比較（為什麼選 EKF 要有證據）。

    uv run python scripts/compare_ml_methods.py

全部用和 compare_methods.py 相同的線上回放（1 分鐘一筆、每 10 分鐘問一次、只用到當下為止的資料）與相同指標
（evaluate.session_metrics：實際乾燥時間 20%~90% 期間的 ETA MAE、@25/50/75% 誤差）。單位公克。

| #   | 方法               | 跨場訓練 | 作法 |
| B0  | EKF 兩段式＋風＋ADS  | 否 | 基準，乾重先驗（compare_methods 裡最好的變體） |
| B0b | 歷史平均            | 否 | 同衣物過去的乾燥時間平均 |
| B1  | 直線外推            | 否 | 最近 60 分鐘斜率外推到「乾重 + 5% 的水」（沒有乾重時用「先驗失水量 × 95%」） |
| B2  | Newton 擬合         | 否 | W = Wd + (W0 − Wd)·e^(−kt)，加失水量先驗（= predict_curve_fit --model exp） |
| B3  | Page 擬合           | 否 | W = Wd + (W0 − Wd)·e^(−k·tⁿ)，加失水量先驗 |
| B4  | Ridge              | 是 | 特徵 → 剩餘時間 |
| B5  | 隨機森林            | 是 | 同上 |
| B6  | XGBoost            | 是 | max_depth 3 |
| B7  | LightGBM           | 是 | num_leaves 8 |
| B8  | 高斯過程回歸（GP）   | 是 | 常數 × RBF（每個特徵各自的長度）＋白雜訊 |
| B9  | 特徵重要度          |    | 隨機森林與 LightGBM 的重要度（各折平均） |

所有方法拿到同樣的先驗（evaluate.loo_prior，dry="measured"）：抹布、運動衫假設掛之前量過不含夾子的乾重，
夾子重量用另一件衣物實測的值（模擬新衣物）；運動長褲、短褲沒量過，沒有乾重先驗。特徵式模型的 rem_wd、
直線外推、EKF 的乾重都來自這個先驗。

驗證（避免偷看答案）：
- 留一場：測試場不進訓練，也不進任何先驗。訓練場的特徵所用的先驗，也是「排除測試場與它自己」算的。每一折印出訓練場次。
- 超參數事先固定（上表），不在交叉驗證裡調。
- 標籤 = 剩餘時間（實際乾燥時間 − 現在），每場每 5 分鐘一筆樣本，只取還沒乾的時間點。

xgboost／lightgbm 需要 OpenMP（libomp）。沒有 `brew install libomp` 時，這支腳本會借用 scikit-learn 內附的 libomp 重新啟動自己。
輸出（out/）：ml_summary.csv、ml_sessions.csv、ml_predictions.csv、ml_importance.csv、compare_ml_methods.png
"""
import os
import sys


def _ensure_openmp():
    try:
        import lightgbm  # noqa: F401
        import xgboost  # noqa: F401
    except Exception:
        if os.environ.get("_CLOTHES_OMP_RETRY"):
            raise
        import sklearn
        libdir = os.path.join(os.path.dirname(sklearn.__file__), ".dylibs")
        env = dict(os.environ, _CLOTHES_OMP_RETRY="1",
                   DYLD_LIBRARY_PATH=libdir + os.pathsep + os.environ.get("DYLD_LIBRARY_PATH", ""))
        os.execve(sys.executable, [sys.executable, *sys.argv], env)


_ensure_openmp()

from pathlib import Path  # noqa: E402

import lightgbm as lgb  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import xgboost as xgb  # noqa: E402
from scipy.optimize import least_squares  # noqa: E402
from sklearn.ensemble import RandomForestRegressor  # noqa: E402
from sklearn.gaussian_process import GaussianProcessRegressor  # noqa: E402
from sklearn.gaussian_process.kernels import RBF, ConstantKernel, WhiteKernel  # noqa: E402
from sklearn.impute import SimpleImputer  # noqa: E402
from sklearn.linear_model import Ridge  # noqa: E402
from sklearn.pipeline import make_pipeline  # noqa: E402
from sklearn.preprocessing import StandardScaler  # noqa: E402

sys.path.insert(0, str(Path(__file__).parent))
from predict_curve_fit import FORGET_H, MEAS_SD, SKIP, CurveFit  # noqa: E402
from predict_history_mean import HistoryMean  # noqa: E402
from predict_kalman import EKF  # noqa: E402

from clothes_predict import evaluate  # noqa: E402
from clothes_predict.data import OUT_DIR, setup_font  # noqa: E402
from clothes_predict.evaluate import DRY_LEVEL, Prediction  # noqa: E402

SAMPLE_EVERY = 5     # 訓練樣本每幾分鐘一筆
MIN_SAMPLES = 10     # 掛上後前 10 分鐘不預測（和 replay 一樣）


# ---------------------------------------------------------------------------
# B1 直線外推
# ---------------------------------------------------------------------------
class LinearExtrap:
    """最近 60 分鐘的斜率外推，直到剩下 5% 的水。有乾重先驗時「乾」= 乾重 + 5% × (W0 − 乾重)，
    沒有時用「先驗失水量 × 95%」。"""

    def __init__(self, prior):
        self.L, self.wd = prior["loss"], prior.get("wd")
        self.t, self.w = [], []

    def update(self, t, w, aux=None):
        self.t.append(t)
        self.w.append(w)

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


# ---------------------------------------------------------------------------
# B3 Page 擬合（B2 Newton 擬合就是 CurveFit 的指數模型）
# ---------------------------------------------------------------------------
class PageFit:
    """W(t) = Wd + (W0 − Wd)·exp(−k·tⁿ)。參數 Wd、W0、log k、log n；殘差和先驗與 CurveFit 相同。"""

    def __init__(self, prior):
        self.prior = prior
        self.t, self.w = [], []
        self.theta = None

    def update(self, t, w, aux=None):
        self.t.append(t)
        self.w.append(w)

    @staticmethod
    def _m(theta, t):
        wd, ws, lk, ln = theta
        return max(ws - wd, 1e-6) * np.exp(-np.exp(lk) * np.power(np.maximum(t, 0), np.exp(ln)))

    def predict(self):
        t = np.array(self.t[SKIP:]) - self.t[SKIP]
        w = np.array(self.w[SKIP:])
        L, sd = self.prior["loss"], self.prior["loss_sd"]
        weight = np.exp(-(t[-1] - t) / FORGET_H / 2)

        def resid(th):
            r = (w - (th[0] + self._m(th, t))) / MEAS_SD * weight
            return np.append(r, [(th[1] - th[0] - L) / sd, (th[2] - np.log(0.25)) / 1.5, th[3] / 0.7])

        lo = [w.min() - 5 * L, w.max() - 2 * L, np.log(0.25) - 6, -2.0]
        hi = [w.min(), w.max() + 2 * L, np.log(0.25) + 6, 2.0]
        x0 = self.theta if self.theta is not None else np.array([w[0] - L, w[0], np.log(0.25), 0.0])
        x0 = np.clip(x0, np.array(lo) + 1e-6, np.array(hi) - 1e-6)
        self.theta = least_squares(resid, x0, bounds=(lo, hi), loss="soft_l1", f_scale=3.0).x
        wd, ws, lk, ln = self.theta
        k, n = np.exp(lk), np.exp(ln)
        t_dry_rel = (np.log(1 / (1 - DRY_LEVEL)) / k) ** (1 / n)    # m/m0 = 5%
        m_now = float(self._m(self.theta, t[-1]))
        t_off = self.t[SKIP]
        fut = np.linspace(t[-1], max(t_dry_rel, t[-1]) + 1, 100)
        return Prediction((ws - wd - m_now) / max(ws - wd, 1e-6), t_off + max(t_dry_rel, t[-1]), wd,
                          fut + t_off, wd + self._m(self.theta, fut))


# ---------------------------------------------------------------------------
# B4–B8 特徵式模型
# ---------------------------------------------------------------------------
FEATURES = ["elapsed_h", "loss_g", "slope30", "slope60", "slope_ratio", "mean_rate", "prior_loss",
            "rem_over_rate", "rem_wd", "log_ohm", "dlog_ohm", "ads_open", "touch_drop", "temp", "humi", "vpd"]


def vpd_kpa(temp, humi):
    es = 0.6108 * np.exp(17.27 * temp / (temp + 237.3))
    return es * (1 - humi / 100)


def slope(t, w, n):
    k = max(0, len(t) - n)
    return np.polyfit(t[k:], w[k:], 1)[0] if len(t) - k >= 5 else np.nan


def features(t, w, aux, prior):
    """只用「到現在為止」的資料。aux 是 load_session 的欄位紀錄（evaluate.AUX_COLS）。"""
    t, w = np.asarray(t), np.asarray(w)
    w0, w_now = float(np.median(w[:5])), float(np.median(w[-5:]))
    loss = w0 - w_now
    s30, s60 = slope(t, w, 30), slope(t, w, 60)
    log_ohm = np.array([a["log_ohm"] for a in aux], dtype=float)
    fin = log_ohm[np.isfinite(log_ohm)]
    opened = np.array([bool(a["ads_open"]) for a in aux[-5:]])
    touch = np.array([a["touch_raw"] for a in aux], dtype=float)
    last = aux[-5:]
    temp = np.nanmedian([a["air_temp_c"] for a in last]) if any(np.isfinite(a["air_temp_c"]) for a in last) else np.nan
    humi = np.nanmedian([a["air_humi_pct"] for a in last]) if any(np.isfinite(a["air_humi_pct"]) for a in last) else np.nan
    lo_now = np.nanmedian(log_ohm[-5:]) if np.isfinite(log_ohm[-5:]).any() else np.nan
    return dict(
        elapsed_h=t[-1] - t[0],
        loss_g=loss,
        slope30=s30,
        slope60=s60,
        slope_ratio=s30 / s60 if np.isfinite(s60) and abs(s60) > 1e-3 else np.nan,
        mean_rate=loss / max(t[-1] - t[0], 1e-3),
        prior_loss=prior["loss"],
        rem_over_rate=max(prior["loss"] - loss, 0) / max(-s60, 0.5) if np.isfinite(s60) else np.nan,
        rem_wd=w_now - prior["wd"] if prior.get("wd") is not None else np.nan,   # 同衣物有乾重紀錄才有
        log_ohm=lo_now,
        dlog_ohm=lo_now - np.median(fin[:5]) if len(fin) and np.isfinite(lo_now) else np.nan,
        ads_open=float(opened.mean() >= 0.5),
        touch_drop=np.nanmedian(touch[:5]) - np.nanmedian(touch[-5:]),
        temp=temp, humi=humi, vpd=vpd_kpa(temp, humi),
    )


def session_samples(sess_data, prior):
    """一場的訓練樣本：每 SAMPLE_EVERY 分鐘一筆，標籤 = 剩餘時間，只取還沒乾的時間點。"""
    s, m, tr = sess_data
    t, w = m["t_h"].to_numpy(), m["w"].to_numpy()
    aux = m[evaluate.AUX_COLS].to_dict("records")
    X, y = [], []
    for k in range(MIN_SAMPLES, len(t), SAMPLE_EVERY):
        if t[k] > tr["t_dry"]:
            break
        X.append(features(t[:k + 1], w[:k + 1], aux[:k + 1], prior))
        y.append(tr["t_dry"] - t[k])
    return X, y


MODELS = {
    "Ridge": lambda: make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), Ridge(alpha=1.0)),
    "隨機森林": lambda: make_pipeline(SimpleImputer(strategy="median"),
                                  RandomForestRegressor(n_estimators=300, min_samples_leaf=5, random_state=0, n_jobs=-1)),
    "XGBoost": lambda: xgb.XGBRegressor(n_estimators=300, max_depth=3, learning_rate=0.05, subsample=0.8,
                                        colsample_bytree=0.8, random_state=0, n_jobs=4),
    "LightGBM": lambda: lgb.LGBMRegressor(n_estimators=300, num_leaves=8, learning_rate=0.05, min_child_samples=10,
                                          subsample=0.8, subsample_freq=1, colsample_bytree=0.8, random_state=0, verbose=-1),
    "GP": lambda: make_pipeline(SimpleImputer(strategy="median"), StandardScaler(), GaussianProcessRegressor(
        kernel=ConstantKernel(1.0) * RBF(length_scale=np.ones(len(FEATURES)), length_scale_bounds=(1e-2, 1e3))
        + WhiteKernel(0.1), normalize_y=True, random_state=0)),
}


class FeatureModel:
    """把訓練好的模型包成 evaluate 的估計器：每次 predict 都用到現在為止的資料算特徵，輸出剩餘時間。不輸出進度。"""

    def __init__(self, prior, model):
        self.prior, self.model = prior, model
        self.t, self.w, self.aux = [], [], []

    def update(self, t, w, aux=None):
        self.t.append(t)
        self.w.append(w)
        self.aux.append(aux)

    def predict(self):
        f = features(self.t, self.w, self.aux, self.prior)
        X = pd.DataFrame([f])[FEATURES]
        t_rem = max(float(self.model.predict(X)[0]), 0.0)
        return Prediction(np.nan, self.t[-1] + t_rem, np.nan)


# ---------------------------------------------------------------------------
setup_font()
data = evaluate.all_sessions()
evaluate.plot_results = lambda *a, **k: None
evaluate.print_summary = lambda *a, **k: None
ids = [d[0]["id"] for d in data]

# 每個測試場各訓練一次（每種模型），先把訓練集建好
print("留一場交叉驗證：每一折的訓練場次")
trained = {name: {} for name in MODELS}
importance = []
for i, (s, m, tr) in enumerate(data):
    rest = [d for j, d in enumerate(data) if j != i]            # 測試場完全不出現
    X, y = [], []
    for j, d in enumerate(rest):
        prior_j = evaluate.loo_prior(rest, j, **evaluate.PRIOR_MODE)   # 排除測試場與它自己
        Xj, yj = session_samples(d, prior_j)
        X += Xj
        y += yj
    X = pd.DataFrame(X)[FEATURES]
    y = np.array(y)
    print(f"  測試 {s['id']:10} ← 訓練 {', '.join(d[0]['id'] for d in rest)}（{len(y)} 筆樣本）")
    for name, make in MODELS.items():
        model = make().fit(X, y)
        trained[name][s["id"]] = model
        if name == "隨機森林":
            importance.append(dict(fold=s["id"], model=name, **dict(zip(FEATURES, model[-1].feature_importances_))))
        elif name == "LightGBM":
            gain = model.booster_.feature_importance(importance_type="gain")
            importance.append(dict(fold=s["id"], model=name, **dict(zip(FEATURES, gain / gain.sum()))))


def feature_method(name):
    return lambda prior: FeatureModel(prior, trained[name][prior["_session"]["id"]])


METHODS = [
    ("B0 EKF", lambda p: EKF(p, "twophase", "inflate", True, wd_prior=True)),
    ("B0b 歷史平均", HistoryMean),
    ("B1 直線外推", LinearExtrap),
    ("B2 Newton 擬合", lambda p: CurveFit(p, "exp", True)),
    ("B3 Page 擬合", PageFit),
    ("B4 Ridge", feature_method("Ridge")),
    ("B5 隨機森林", feature_method("隨機森林")),
    ("B6 XGBoost", feature_method("XGBoost")),
    ("B7 LightGBM", feature_method("LightGBM")),
    ("B8 GP", feature_method("GP")),
]

summary, per_rows, pred_rows = [], [], []
bins = np.linspace(0.1, 1.0, 10)
fig, ax = plt.subplots(figsize=(10, 5.5))
print(f"\n{'方法':28} {'ETA MAE':>8} {'排除S4':>7} {'S1–S5':>7} {'S6–S10':>7} {'S7新衣物':>8} {'S9較乾':>7} {'S10':>6}")
for name, make in METHODS:
    res = evaluate.replay(make, data, name)
    per = [evaluate.session_metrics(r) for r in res]
    sm = evaluate.summarize(per)
    by = {p["id"]: p for p in per}
    summary.append(dict(method=name, **sm))
    per_rows += [dict(method=name, **p) for p in per]
    for r in res:
        for t, pt, pp, tp in r["log"]:
            pred_rows.append(dict(method=name, id=r["sess"]["id"], t_h=t, t_dry_pred=pt, t_dry_true=r["truth"]["t_dry"]))
    print(f"{name:28} {sm['eta_mae']:8.2f} {sm['eta_mae_nofan']:7.2f} {sm['eta_mae_old']:7.2f} {sm['eta_mae_new']:7.2f} "
          f"{by['S7_1126']['eta_mae']:8.2f} {by['S9_1201a']['eta_mae']:7.2f} {by['S10_1201b']['eta_mae']:6.2f}")
    if name.startswith(("B2", "B3")):   # Newton、Page 誤差 9–14 h，畫上去會把其他線壓扁，只留在表與 CSV
        continue
    frac, rel = [], []
    for r in res:
        log, td = r["log"], r["truth"]["t_dry"]
        f = log[:, 0] / td
        ok = (f >= evaluate.EVAL_FROM) & (f <= evaluate.EVAL_TO)
        frac += list(f[ok]); rel += list(np.abs(np.clip(log[ok, 1], 0, 5 * td) - td) / td)
    frac, rel = np.array(frac), np.array(rel)
    b = np.digitize(frac, bins)
    ys = [np.mean(rel[b == i]) if np.any(b == i) else np.nan for i in range(1, len(bins))]
    style = "-" if name.startswith("B0") else "--" if int(name[1]) >= 4 else ":"
    ax.plot((bins[:-1] + bins[1:]) / 2, ys, marker="o", ls=style, lw=2.6 if name == "B0 EKF" else 1.4, label=name)

per_df = pd.DataFrame(per_rows)
wide = per_df.pivot(index="method", columns="id", values="eta_mae").reindex([m[0] for m in METHODS])[ids]
print("\n每場 ETA MAE（小時）")
print(wide.round(2).to_string())
print("\n@25/50/75% 的誤差（預測 − 實際，小時；各場平均絕對值）")
for name, _ in METHODS:
    sub = per_df[per_df.method == name]
    print(f"  {name:28} " + "  ".join(f"@{q}: {sub[f'err@{q}'].abs().mean():5.2f}" for q in (25, 50, 75)))

imp = pd.DataFrame(importance)
print("\nB9 特徵重要度（各折平均，總和 = 1）")
mean_imp = imp.groupby("model")[FEATURES].mean().T
mean_imp["平均"] = mean_imp.mean(axis=1)
print(mean_imp.sort_values("平均", ascending=False).round(3).to_string())

pd.DataFrame(summary).to_csv(OUT_DIR / "ml_summary.csv", index=False)
per_df.to_csv(OUT_DIR / "ml_sessions.csv", index=False)
pd.DataFrame(pred_rows).to_csv(OUT_DIR / "ml_predictions.csv", index=False)
imp.to_csv(OUT_DIR / "ml_importance.csv", index=False)

ax.set_xlabel("經過時間 / 實際乾燥時間")
ax.set_ylabel("預測乾燥時間相對誤差（越低越好）")
ax.set_ylim(0, 1.5)
ax.grid(alpha=0.3)
ax.legend(fontsize=7, ncol=2)
ax.set_title(f"其他方法比較（{len(data)} 場，留一場）")
fig.tight_layout()
fig.savefig(OUT_DIR / "compare_ml_methods.png", dpi=110)
for f in ("ml_summary.csv", "ml_sessions.csv", "ml_predictions.csv", "ml_importance.csv", "compare_ml_methods.png"):
    print(OUT_DIR / f)
