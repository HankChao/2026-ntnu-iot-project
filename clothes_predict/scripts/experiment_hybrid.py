"""實驗 C2：EKF 和 ML 的混合方法。

    uv run python scripts/experiment_hybrid.py

問題：ML（隨機森林）只輸出剩餘時間，畫不出過去的乾燥曲線、也沒有進度 %；EKF 有狀態（剩餘水分 m、速率 R、乾重 Wd），
但沒有乾重時（N0）會壞掉。兩者能不能互補？

EKF 一律用 C1 比較好的「純重量」版（兩段式，不用風、ADS）；RF 用 C1 選出的輕量設定 RF-30/d6
（30 棵、深度 6，準確度和 300 棵無限深度相同，見 out/csv/cost_accuracy.csv）。

方法：
    EKF         ：純重量 EKF（對照）
    RF          ：RF-30/d6，原本 20 個特徵（對照）。RF 沒有進度，進度 MAE 欄用「經過時間 ÷ 預測乾燥時間」近似
    Hybrid-1    ：EKF 當狀態估計器，RF 預測。EKF 每分鐘的狀態當成 RF 的額外特徵：
                  ekf_eta_rem（EKF 自己的剩餘時間）、ekf_progress、ekf_m、ekf_rate、ekf_m_sd、ekf_wd_sd。
                  訓練場的 EKF 用訓練場自己的 profile（和測試場同一種情境），不會看到測試場。
                  曲線：過去的曲線用 EKF 濾波結果；進度用 EKF 的（N0 時不可靠）。
    Hybrid-2    ：ML 估乾重，EKF 預測（只在 N0 有意義，H／N1 本來就有乾重）。
                  另訓練一個 RF-30/d6 回歸「目前重量 − 乾平台」（剩餘水量，g），特徵同 RF（N0：沒有乾重）。
                  每次預測（第 k 分鐘）：wd_hat = 目前重量 − 預測剩餘水量，sd = max(樹間標準差, 6 g)，
                  再用這個乾重先驗把 EKF 從頭跑到第 k 分鐘（只用到第 k 分鐘以前的資料，線上可做），
                  輸出 EKF 的乾燥時間、進度和曲線。
    Hybrid-2b   ：同 Hybrid-2，但乾重先驗故意偏重 +5 g（B3：EKF 的乾重寧可偏重、不要偏輕）。
                  這是事先依 B3 結論定的，不是在這裡調出來的。

指標同 B1（evaluate.session_metrics），和 EKF、RF 逐場配對比較；另外記單次預測成本（毫秒，無狀態整場重算）。
輸出：out/csv/hybrid_summary.csv、hybrid_sessions.csv
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from clothes_predict import ml  # noqa: E402

ml.ensure_openmp()

import time  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from benchmark_cost import feature_ms, fit_weighted  # noqa: E402
from clothes_predict.ekf import EKF  # noqa: E402

from clothes_predict import evaluate  # noqa: E402
from clothes_predict.data import CSV_DIR  # noqa: E402
from clothes_predict.evaluate import SCENARIO_NAMES, SCENARIOS, paired_vs, session_metrics  # noqa: E402

EKF_FEATS = ["ekf_eta_rem", "ekf_progress", "ekf_m", "ekf_rate", "ekf_m_sd", "ekf_wd_sd"]
ETA_CAP = 48.0          # EKF 剩餘時間算不出來（inf）時的上限（小時）
WD_SD_FLOOR = 6.0       # Hybrid-2 乾重先驗的最小不確定性（g），和實測乾重（evaluate.MEASURED_WD_SD）相同
WD_BIAS_2B = 5.0


def make_ekf(prior):
    return EKF(prior, "twophase", "off", False)


def make_rf(seed=0):
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import make_pipeline
    return make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                         RandomForestRegressor(n_estimators=30, max_depth=6, min_samples_leaf=5, max_features=1.0,
                                               random_state=seed, n_jobs=1))


# ---------------------------------------------------------------------------
# EKF 狀態特徵
# ---------------------------------------------------------------------------
_EKF_CACHE = {}


def ekf_trace(sess, m, prof, ks):
    """用 prof 跑一遍 EKF，回傳第 ks 筆時的狀態特徵（DataFrame，欄位 EKF_FEATS）。"""
    key = (sess["id"], prof["scenario"], prof.get("wd"), prof.get("wd_sd"), prof["loss"], prof["loss_sd"],
           prof.get("rate_hist"), tuple(ks))
    if key in _EKF_CACHE:
        return _EKF_CACHE[key]
    obs = evaluate.obs_records(sess, m)
    want = set(ks)
    est = make_ekf(dict(prof))
    rows = {}
    for k in range(max(ks) + 1):
        est.update(obs[k])
        if k in want:
            rows[k] = ekf_state(est, obs[k]["t_h"])
    df = pd.DataFrame([rows[k] for k in ks], columns=EKF_FEATS)
    _EKF_CACHE[key] = df
    return df


def ekf_state(est, t):
    if est.x is None:
        return dict.fromkeys(EKF_FEATS, np.nan)
    p = est.predict()
    return dict(ekf_eta_rem=float(np.clip(p.t_dry - t, 0, ETA_CAP)) if np.isfinite(p.t_dry) else ETA_CAP,
                ekf_progress=float(p.progress), ekf_m=float(est.x[0]), ekf_rate=float(np.exp(est.x[1])),
                ekf_m_sd=float(np.sqrt(est.P[0, 0])), ekf_wd_sd=float(np.sqrt(est.P[2, 2])))


def hybrid1_rows(d, prof, ks):
    s, m, _ = d
    base = ml.feature_rows(s, m, prof, ks).reset_index(drop=True)
    return pd.concat([base, ekf_trace(s, m, prof, ks)], axis=1)


def hybrid1_train(data, f):
    X, y, g = [], [], []
    for j in f["train_idx"]:
        s, m, tr = data[j]
        t = m["t_h"].to_numpy()
        ks = [k for k in range(ml.MIN_K, len(t), ml.SAMPLE_EVERY) if t[k] <= tr["t_dry"]]
        X.append(hybrid1_rows(data[j], f["train_profile"](j), ks))
        y.append(tr["t_dry"] - t[ks])
        g += [j] * len(ks)
    return fit_weighted(make_rf(), pd.concat(X, ignore_index=True), np.concatenate(y), np.asarray(g))


def run_rf(data, f, feats_fn, train_fn):
    model = train_fn(data, f)
    s, m, _ = data[f["test"]]
    ks = evaluate.eval_steps(len(m))
    X = feats_fn(data[f["test"]], f["profile"], ks)
    pred = model.predict(X)
    r = ml.result_from_pred(data, f, ks, pred)
    if feats_fn is hybrid1_rows:          # 進度用 EKF 的（曲線也是 EKF 的）
        r["log"][:, 2] = X["ekf_progress"].to_numpy()
    else:                                 # RF 沒有進度：用「經過時間 ÷ 預測乾燥時間」當近似（和歷史平均同一種算法）
        r["log"][:, 2] = r["log"][:, 0] / np.maximum(r["log"][:, 1], 1e-6)
    return r, model, X


def rf_rows(d, prof, ks):
    s, m, _ = d
    return ml.feature_rows(s, m, prof, ks)


def rf_train(data, f):
    X, y, g = [], [], []
    for j in f["train_idx"]:
        Xj, yj = ml.samples(data[j], f["train_profile"](j))
        X.append(Xj)
        y.append(yj)
        g += [j] * len(yj)
    return fit_weighted(make_rf(), pd.concat(X, ignore_index=True), np.concatenate(y), np.asarray(g))


# ---------------------------------------------------------------------------
# Hybrid-2：RF 估乾重 → EKF
# ---------------------------------------------------------------------------
def rem_train(data, f):
    """RF 回歸「目前重量（5 分鐘中位數）− 乾平台」= 剩餘水量（g）。"""
    X, y, g = [], [], []
    for j in f["train_idx"]:
        s, m, tr = data[j]
        t = m["t_h"].to_numpy()
        ks = [k for k in range(ml.MIN_K, len(t), ml.SAMPLE_EVERY) if t[k] <= tr["t_dry"]]
        X.append(ml.feature_rows(s, m, f["train_profile"](j), ks))
        y.append(ml.base_table(s, m)["_w_now"].to_numpy()[ks] - tr["w_end"])
        g += [j] * len(ks)
    return fit_weighted(make_rf(), pd.concat(X, ignore_index=True), np.concatenate(y), np.asarray(g))


def tree_mean_sd(model, X):
    imp, rf = model.steps[0][1], model.steps[-1][1]
    Xi = imp.transform(X)
    per_tree = np.stack([t.predict(Xi) for t in rf.estimators_])
    return per_tree.mean(axis=0), per_tree.std(axis=0)


def ekf_until(obs, prior, k):
    est = make_ekf(prior)
    for i in range(k + 1):
        est.update(obs[i])
    return est.predict()


def run_hybrid2(data, f, bias=0.0, model=None):
    s, m, tr = data[f["test"]]
    model = model or rem_train(data, f)
    ks = evaluate.eval_steps(len(m))
    X = ml.feature_rows(s, m, f["profile"], ks)
    rem, sd = tree_mean_sd(model, X)
    w_now = ml.base_table(s, m)["_w_now"].to_numpy()[ks]
    obs = evaluate.obs_records(s, m)
    t = m["t_h"].to_numpy()
    log, wd_err = [], []
    for k, r_hat, sd_k, w in zip(ks, rem, sd, w_now):
        prior = dict(f["profile"], wd=float(w - r_hat + bias), wd_sd=max(float(sd_k), WD_SD_FLOOR))
        p = ekf_until(obs, prior, k)
        log.append((t[k], p.t_dry, p.progress, tr["progress"][k]))
        wd_err.append(prior["wd"] - tr["w_end"])
    res = dict(sess=s, m=m, truth=tr, log=np.array(log), snaps={}, prior=f["profile"])
    return res, model, np.array(wd_err)


# ---------------------------------------------------------------------------
def call_cost_ms(data, f, kind, model):
    """單次預測（整場最後一個預測點，無狀態整場重算）的成本。"""
    s, m, _ = data[f["test"]]
    k = evaluate.eval_steps(len(m))[-1]
    obs = evaluate.obs_records(s, m)
    feat = feature_ms(s, m)
    t0 = time.perf_counter()
    if kind == "Hybrid-1":
        _EKF_CACHE.clear()
        X = hybrid1_rows(data[f["test"]], f["profile"], [k])
        model.predict(X)
    else:
        X = ml.feature_rows(s, m, f["profile"], [k])
        rem, sd = tree_mean_sd(model, X)
        ekf_until(obs, dict(f["profile"], wd=50.0, wd_sd=6.0), k)
    return feat + (time.perf_counter() - t0) * 1e3


def main():
    CSV_DIR.mkdir(parents=True, exist_ok=True)
    data = evaluate.all_sessions()
    rows, per_rows = [], []
    for sc in SCENARIOS:
        tests = evaluate.test_indices(data, sc)
        folds = [evaluate.fold(data, i, sc) for i in tests]
        print(f"\n==== 情境 {sc}（{SCENARIO_NAMES[sc]}），{len(tests)} 場 ====", flush=True)
        per, cost = {}, {}
        res = evaluate.replay(make_ekf, data, sc)
        per["EKF"] = [session_metrics(r) for r in res]
        per["RF"] = [session_metrics(run_rf(data, f, rf_rows, rf_train)[0]) for f in folds]
        h1, c1 = [], []
        for f in folds:
            r, model, _ = run_rf(data, f, hybrid1_rows, hybrid1_train)
            h1.append(session_metrics(r))
            c1.append(call_cost_ms(data, f, "Hybrid-1", model))
        per["Hybrid-1"], cost["Hybrid-1"] = h1, c1
        if sc == "N0":
            for name, bias in (("Hybrid-2", 0.0), ("Hybrid-2b", WD_BIAS_2B)):
                h2, c2, errs = [], [], []
                for f in folds:
                    r, model, wd_err = run_hybrid2(data, f, bias)
                    h2.append(session_metrics(r))
                    c2.append(call_cost_ms(data, f, "Hybrid-2", model))
                    errs.append(wd_err)
                per[name], cost[name] = h2, c2
                e = np.concatenate(errs)
                print(f"  {name} 乾重先驗誤差（預測 − 實際平台，g）：中位數 {np.median(e):+.1f}，"
                      f"|誤差| 中位數 {np.median(np.abs(e)):.1f}，偏輕 >5 g 的比例 {np.mean(e < -5):.0%}")
        print(f"\n  {'方法':10} {'ETA MAE':>8} {'不含S4':>7} {'進度MAE':>7} {'單次ms':>7}   vs EKF                    vs RF")
        for name, p in per.items():
            sm = evaluate.summarize(p)
            row = dict(scenario=sc, method=name, n=len(p), **sm,
                       call_ms=float(np.median(cost[name])) if name in cost else np.nan)
            txt = []
            for ref in ("EKF", "RF"):
                if name == ref:
                    txt.append(f"{'（對照）':24}")
                    continue
                pv = paired_vs(p, per[ref])
                row.update({f"vs_{ref.lower()}_{k}": v for k, v in pv.items()})
                txt.append(f"{pv['wins']:>2}/{pv['n']:<2} {pv['mean_diff']:+.2f} [{pv['ci_lo']:+.2f},{pv['ci_hi']:+.2f}] {pv['verdict']}")
            rows.append(row)
            per_rows += [dict(scenario=sc, method=name, **x) for x in p]
            print(f"  {name:10} {sm['eta_mae']:8.2f} {sm['eta_mae_nofan']:7.2f} {sm['progress_mae']:7.3f}"
                  f" {row['call_ms']:7.1f}   " + "  ".join(txt))
        wide = pd.DataFrame([dict(method=n, **{x["id"].split("_")[0]: x["eta_mae"] for x in p}) for n, p in per.items()])
        print("\n  每場 ETA MAE（小時）\n  " + wide.set_index("method").round(2).to_string().replace("\n", "\n  "))
    pd.DataFrame(rows).to_csv(CSV_DIR / "hybrid_summary.csv", index=False)
    pd.DataFrame(per_rows).to_csv(CSV_DIR / "hybrid_sessions.csv", index=False)
    print(CSV_DIR / "hybrid_summary.csv")


if __name__ == "__main__":
    main()
