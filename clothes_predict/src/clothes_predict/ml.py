"""特徵式模型（Ridge、隨機森林、XGBoost、LightGBM、GP）的特徵、訓練與預測。compare_ml_methods.py、experiment_stage2.py 共用。

輸入：當下的特徵向量（FEATURES，20 個），只用到「現在為止」的 obs 和這一折的 profile。
輸出：剩餘時間（小時）；預測乾燥時間 = 現在 + max(剩餘時間, 0)。不輸出進度。

訓練（每一折，見 evaluate.fold）：
- 訓練場 = fold["train_idx"]，特徵用 fold["train_profile"](j) 算（和測試場同一種情境）
- 每場從第 10 分鐘到實際乾燥時間，每 5 分鐘一筆；標籤 = 實際乾燥時間 − 現在
- 每場權重相同：sample_weight = 1 / 該場樣本數；GP 不支援權重，改成每場平均取同樣筆數
- 超參數固定（MODEL_SPECS），不在交叉驗證裡調
"""
from __future__ import annotations

import os
import sys

import numpy as np
import pandas as pd

from . import evaluate
from .data import obs_frame


def ensure_openmp():
    """xgboost／lightgbm 需要 libomp。沒裝（brew install libomp）時，借用 scikit-learn 內附的 libomp 重新啟動目前的腳本。
    要在 import 這個模組的腳本最前面呼叫。"""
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


# ---------------------------------------------------------------------------
# 特徵
# ---------------------------------------------------------------------------
GROUPS = {
    "重量": ["elapsed_h", "loss_g", "slope30", "slope60", "slope_ratio", "mean_rate", "wind"],
    "衣物資料": ["prior_loss", "rem_over_rate", "rem_wd", "has_wd"],
    "電阻": ["log_ohm", "dlog_ohm", "ohm_high", "ads_dry"],
    "電容": ["touch_drop"],
    "溫濕度": ["temp", "humi", "vpd", "vpd_x_rate"],
}
GROUP_ORDER = ["重量", "衣物資料", "電阻", "電容", "溫濕度"]
FEATURES = [f for g in GROUP_ORDER for f in GROUPS[g]]
RATE_FLOOR = 0.5          # g/h：斜率當分母時的下限（快乾時斜率接近 0，避免除以 0）
SAMPLE_EVERY = 5          # 訓練樣本每幾分鐘一筆
MIN_K = 10                # 掛上後前 10 分鐘不取樣、不預測（和 evaluate.eval_steps 一樣）

_BASE = {}


def _rolling_slope(t, w, n):
    """最近 n 筆的線性迴歸斜率（g/h），少於 5 筆為 NaN。"""
    ts, ws = pd.Series(t), pd.Series(w)
    return (ws.rolling(n, min_periods=5).cov(ts) / ts.rolling(n, min_periods=5).var()).to_numpy()


def base_table(sess, m) -> pd.DataFrame:
    """和 profile 無關的特徵，每分鐘一列；第 k 列只用到第 0~k 筆 obs。每場算一次後快取（只給離線實驗用）。"""
    if sess["id"] not in _BASE:
        _BASE[sess["id"]] = compute_base(m)
    return _BASE[sess["id"]]


def compute_base(m) -> pd.DataFrame:
    """base_table 的本體，不快取。正式預測服務每分鐘資料都在變長，用這個。"""
    o = obs_frame(m).reset_index(drop=True)
    t, w = o["t_h"].to_numpy(), o["w"].to_numpy()
    med5 = lambda c: o[c].rolling(5, min_periods=1).median().to_numpy()   # noqa: E731
    w0, w_now = float(np.median(w[:5])), med5("w")
    elapsed = t - t[0]
    s30, s60 = _rolling_slope(t, w, 30), _rolling_slope(t, w, 60)
    loss = w0 - w_now
    lo = med5("log_ohm")
    vpd = med5("vpd")
    b = pd.DataFrame(dict(
        elapsed_h=elapsed,
        loss_g=loss,
        slope30=s30,
        slope60=s60,
        slope_ratio=s30 / np.minimum(s60, -RATE_FLOOR),
        mean_rate=loss / np.maximum(elapsed, 1e-3),
        wind=med5("wind"),
        log_ohm=lo,
        dlog_ohm=lo - float(np.median(o["log_ohm"].to_numpy()[:5])),
        ohm_high=(o["ohm_high"].rolling(5, min_periods=1).mean().to_numpy() >= 0.5).astype(float),
        ads_dry=(o["ads_dry"].rolling(5, min_periods=1).mean().to_numpy() >= 0.5).astype(float),
        touch_drop=float(np.median(o["touch"].to_numpy()[:5])) - med5("touch"),
        temp=med5("temp"),
        humi=med5("humi"),
        vpd=vpd,
        vpd_x_rate=-s60 / vpd,
        _w_now=w_now,
    ))
    return b


def feature_rows(sess, m, profile, ks) -> pd.DataFrame:
    """第 ks 筆時的完整特徵（FEATURES）。profile 相關的 4 個特徵在這裡加上。"""
    return features_from_base(base_table(sess, m), profile, ks)


def features_from_base(base, profile, ks) -> pd.DataFrame:
    """compute_base／base_table 的結果 + profile → 第 ks 筆時的完整特徵（FEATURES 順序）。"""
    b = base.iloc[ks].reset_index(drop=True)
    has_wd = profile.get("wd") is not None
    b["prior_loss"] = profile["loss"]
    b["rem_over_rate"] = np.maximum(profile["loss"] - b["loss_g"], 0) / np.maximum(-b["slope60"], RATE_FLOOR)
    b["rem_wd"] = b["_w_now"] - profile["wd"] if has_wd else 0.0    # 沒秤乾重：補 0，靠 has_wd 分辨
    b["has_wd"] = float(has_wd)
    return b[FEATURES]


def samples(d, profile):
    """一場的訓練樣本：第 10 分鐘起每 5 分鐘一筆，到實際乾燥時間為止；標籤 = 剩餘時間（h）。"""
    s, m, tr = d
    t = m["t_h"].to_numpy()
    ks = [k for k in range(MIN_K, len(t), SAMPLE_EVERY) if t[k] <= tr["t_dry"]]
    return feature_rows(s, m, profile, ks), tr["t_dry"] - t[ks]


# ---------------------------------------------------------------------------
# 模型（超參數事先固定）
# ---------------------------------------------------------------------------
MODEL_NAMES = ["Ridge", "隨機森林", "LightGBM", "XGBoost", "GP"]   # 由簡單到複雜（平手時選前面的）
SEEDED = {"隨機森林", "XGBoost", "LightGBM"}


def make_model(name, seed=0, n_features=len(FEATURES)):
    import lightgbm as lgb
    import xgboost as xgb
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.gaussian_process import GaussianProcessRegressor
    from sklearn.gaussian_process.kernels import RBF, ConstantKernel, WhiteKernel
    from sklearn.impute import SimpleImputer
    from sklearn.linear_model import Ridge
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler

    # 唯一的感測器缺值是 S1 整場沒有溫濕度：用訓練集中位數補。五種模型都先補值，輸入完全相同。
    imp = SimpleImputer(strategy="median", keep_empty_features=True)
    if name == "Ridge":
        return make_pipeline(imp, StandardScaler(), Ridge(alpha=1.0))
    if name == "隨機森林":
        return make_pipeline(imp, RandomForestRegressor(n_estimators=300, min_samples_leaf=5, max_features=1.0,
                                                        random_state=seed, n_jobs=-1))
    if name == "XGBoost":
        return make_pipeline(imp, xgb.XGBRegressor(n_estimators=300, max_depth=3, learning_rate=0.05, subsample=0.8,
                                                   colsample_bytree=0.8, random_state=seed, n_jobs=4))
    if name == "LightGBM":
        return make_pipeline(imp, lgb.LGBMRegressor(n_estimators=300, num_leaves=8, learning_rate=0.05,
                                                    min_child_samples=10, subsample=0.8, subsample_freq=1,
                                                    colsample_bytree=0.8, random_state=seed, verbose=-1))
    if name == "GP":
        kernel = (ConstantKernel(1.0) * RBF(length_scale=np.ones(n_features), length_scale_bounds=(1e-2, 1e3))
                  + WhiteKernel(0.1))
        return make_pipeline(imp, StandardScaler(), GaussianProcessRegressor(kernel=kernel, normalize_y=True,
                                                                             random_state=seed))
    raise KeyError(name)


def fit(name, X, y, groups, seed=0):
    """每場權重相同。GP 不支援 sample_weight：每場平均取樣成同樣筆數（最短那場的筆數）。"""
    groups = np.asarray(groups)
    model = make_model(name, seed, X.shape[1])
    if name == "GP":
        n = min(np.sum(groups == g) for g in np.unique(groups))
        idx = np.concatenate([np.flatnonzero(groups == g)[np.linspace(0, np.sum(groups == g) - 1, n).round().astype(int)]
                              for g in np.unique(groups)])
        return model.fit(X.iloc[idx], y[idx])
    counts = pd.Series(groups).map(pd.Series(groups).value_counts()).to_numpy()
    return model.fit(X, y, **{f"{model.steps[-1][0]}__sample_weight": 1.0 / counts})


def train_fold(data, f, name, seed=0, feats=FEATURES, verbose=False):
    X, y, g = [], [], []
    for j in f["train_idx"]:
        Xj, yj = samples(data[j], f["train_profile"](j))
        X.append(Xj)
        y.append(yj)
        g += [data[j][0]["id"]] * len(yj)
    X, y = pd.concat(X, ignore_index=True)[list(feats)], np.concatenate(y)
    if verbose:
        print(f"    [{f['scenario']}] 測試 {data[f['test']][0]['id']:10} ← 訓練 {', '.join(f['profile']['train_ids'])}（{len(y)} 筆）")
    return fit(name, X, y, g, seed)


def test_rows(data, f, feats=FEATURES):
    s, m, tr = data[f["test"]]
    ks = evaluate.eval_steps(len(m))
    return feature_rows(s, m, f["profile"], ks)[list(feats)], ks


def result_from_pred(data, f, ks, pred):
    """把預測剩餘時間組成和 evaluate.replay 一樣的結果（給 session_metrics）。"""
    s, m, tr = data[f["test"]]
    t = m["t_h"].to_numpy()[ks]
    log = np.column_stack([t, t + np.maximum(pred, 0), np.full(len(t), np.nan), tr["progress"][ks]])
    return dict(sess=s, m=m, truth=tr, log=log, snaps={}, prior=f["profile"])


def run_fold(data, f, name, seed=0, feats=FEATURES, verbose=False):
    model = train_fold(data, f, name, seed, feats, verbose)
    X, ks = test_rows(data, f, feats)
    return result_from_pred(data, f, ks, model.predict(X)), model, X, ks


def permutation_importance(data, f, model, X, ks, feats=FEATURES, repeats=5, seed=0):
    """打亂測試場某一個特徵（在這一場的時間點之間互換），看 ETA MAE 增加多少（小時）。"""
    rng = np.random.default_rng(seed)
    base = evaluate.session_metrics(result_from_pred(data, f, ks, model.predict(X)))["eta_mae"]
    out = {}
    for c in feats:
        inc = []
        for _ in range(repeats):
            Xp = X.copy()
            Xp[c] = rng.permutation(Xp[c].to_numpy())
            inc.append(evaluate.session_metrics(result_from_pred(data, f, ks, model.predict(Xp)))["eta_mae"] - base)
        out[c] = float(np.mean(inc))
    return out
