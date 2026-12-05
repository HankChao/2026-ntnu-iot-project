"""實驗 C1：各方法的運算量 × 準確度（部署前選型用）。

    uv run python scripts/benchmark_cost.py

交叉驗證和 B1 完全相同（evaluate.fold：H 留一場、N0／N1 留一件衣物），ML 只跑 seed 0。
方法：
    歷史平均、EKF（兩段式＋風＋ADS，B1 用的版本）、EKF-純重量（兩段式，不用風、ADS）、
    隨機森林大小網格 n_estimators ∈ {30, 100, 300} × max_depth ∈ {6, 10, 無}（其餘同 ml.make_model）、
    RF-30/d6 −溫濕度（拿掉 temp、humi、vpd、vpd_x_rate，正式環境不用接空氣盒子）、
    XGBoost、LightGBM、Ridge（ml.make_model 的設定）。
運算量（全部單執行緒，n_jobs=1，在本機量）：
    train_s      ：一折的訓練時間（秒，中位數）。EKF／歷史平均不用訓練 = 0
    call_ms      ：「一次預測」的成本（毫秒）。對應 Phase B 的無狀態預測服務：每次都用整場資料重算。
                   EKF：整場逐筆 update 一遍 + predict 一次；ML：整場特徵（ml.base_table）+ 預測一筆。
                   取每場的值，報中位數（p50）和最大值（max，= 最長那場）
    step_us      ：有狀態時「每分鐘多一筆」的成本（微秒）。EKF：一次 update 的中位數；ML：同 call_ms 的預測部分
    size_kb      ：模型 pickle 大小（KB，中位數）；nodes：樹模型的總節點數（之後匯出 JSON 的大小參考）
準確度：evaluate.session_metrics／summarize（ETA MAE 等），和 EKF、RF-300 逐場配對比較（bootstrap 95% CI）。

輸出：out/csv/cost_accuracy.csv（方法 × 情境）、cost_sessions.csv（逐場）
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from clothes_predict import ml  # noqa: E402

ml.ensure_openmp()

import pickle  # noqa: E402
import platform  # noqa: E402
import time  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from predict_history_mean import HistoryMean  # noqa: E402
from clothes_predict.ekf import EKF  # noqa: E402

from clothes_predict import evaluate  # noqa: E402
from clothes_predict.data import CSV_DIR  # noqa: E402
from clothes_predict.evaluate import SCENARIO_NAMES, SCENARIOS, paired_vs, session_metrics  # noqa: E402

RF_GRID = [(n, d) for n in (30, 100, 300) for d in (6, 10, None)]
RF_REF = "RF-300/d∞"          # = B1 的隨機森林
NO_CLIMATE = "RF-30/d6 −溫濕度"  # 正式環境候選：不接空氣盒子（B5 溫濕度重要度 ≈ 0）
FEATS_NO_CLIMATE = [c for c in ml.FEATURES if c not in ml.GROUPS["溫濕度"]]
LATENCY_ROWS = 10             # 每場抽幾筆量單筆預測延遲
LATENCY_REPEAT = 5


def rf_name(n, d):
    return f"RF-{n}/d{d if d else '∞'}"


# ---------------------------------------------------------------------------
# 估計器（EKF、歷史平均）：包一層計時
# ---------------------------------------------------------------------------
class Timed:
    def __init__(self, inner, log):
        self.inner, self.log = inner, log
        self.upd = []

    def update(self, obs):
        t0 = time.perf_counter()
        self.inner.update(obs)
        self.upd.append(time.perf_counter() - t0)

    def predict(self):
        t0 = time.perf_counter()
        p = self.inner.predict()
        self.log["predict"].append(time.perf_counter() - t0)
        return p


def run_estimator(make, data, sc):
    log = {"predict": []}
    res = evaluate.replay(lambda p: Timed(make(p), log), data, sc)
    pred_s = float(np.median(log["predict"]))
    per = []
    for r in res:
        upd = np.array(r["est"].upd)
        cost = dict(train_s=0.0, call_ms=(upd.sum() + pred_s) * 1e3, step_us=float(np.median(upd)) * 1e6,
                    size_kb=0.0, nodes=0)
        per.append(dict(session_metrics(r), **cost))
    return per


ESTIMATORS = [
    ("歷史平均", HistoryMean),
    ("EKF", lambda p: EKF(p, "twophase", "inflate", True)),
    ("EKF-純重量", lambda p: EKF(p, "twophase", "off", False)),
]


# ---------------------------------------------------------------------------
# 特徵式模型
# ---------------------------------------------------------------------------
def feats_of(name):
    return FEATS_NO_CLIMATE if name == NO_CLIMATE else ml.FEATURES


def make_ml(name):
    if name == NO_CLIMATE:
        name = "RF-30/d6"
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import make_pipeline
    if name.startswith("RF-"):
        n, d = name[3:].split("/d")
        return make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                             RandomForestRegressor(n_estimators=int(n), max_depth=None if d == "∞" else int(d),
                                                   min_samples_leaf=5, max_features=1.0, random_state=0, n_jobs=1))
    model = ml.make_model(name, 0)
    est = model.steps[-1][1]
    if "n_jobs" in est.get_params():
        est.set_params(n_jobs=1)
    return model


def train_xy(data, f, feats=ml.FEATURES):
    X, y, g = [], [], []
    for j in f["train_idx"]:
        Xj, yj = ml.samples(data[j], f["train_profile"](j))
        X.append(Xj)
        y.append(yj)
        g += [j] * len(yj)
    return pd.concat(X, ignore_index=True)[list(feats)], np.concatenate(y), np.asarray(g)


def fit_weighted(model, X, y, g):
    counts = pd.Series(g).map(pd.Series(g).value_counts()).to_numpy()
    return model.fit(X, y, **{f"{model.steps[-1][0]}__sample_weight": 1.0 / counts})


def n_nodes(model):
    est = model.steps[-1][1]
    if hasattr(est, "estimators_"):
        return int(sum(t.tree_.node_count for t in est.estimators_))
    if hasattr(est, "get_booster"):
        return int(est.get_booster().trees_to_dataframe().shape[0])
    if hasattr(est, "booster_"):
        return int(est.booster_.trees_to_dataframe().shape[0])
    return 0


def feature_ms(sess, m):
    """整場的特徵（不用快取）要算多久：無狀態服務每次預測都要重算一次。"""
    ml._BASE.pop(sess["id"], None)
    t0 = time.perf_counter()
    ml.base_table(sess, m)
    return (time.perf_counter() - t0) * 1e3


def single_row_ms(model, X):
    rows = np.linspace(0, len(X) - 1, min(LATENCY_ROWS, len(X))).round().astype(int)
    out = []
    for k in rows:
        x = X.iloc[[k]]
        model.predict(x)   # 暖機
        t0 = time.perf_counter()
        for _ in range(LATENCY_REPEAT):
            model.predict(x)
        out.append((time.perf_counter() - t0) / LATENCY_REPEAT * 1e3)
    return float(np.median(out))


def run_ml(name, data, folds, feat_ms):
    per = []
    for f in folds:
        X, y, g = train_xy(data, f, feats_of(name))
        model = make_ml(name)
        t0 = time.perf_counter()
        fit_weighted(model, X, y, g)
        train_s = time.perf_counter() - t0
        Xt, ks = ml.test_rows(data, f, feats_of(name))
        r = ml.result_from_pred(data, f, ks, model.predict(Xt))
        one = single_row_ms(model, Xt)
        sid = data[f["test"]][0]["id"]
        cost = dict(train_s=train_s, call_ms=feat_ms[sid] + one, step_us=one * 1e3,
                    size_kb=len(pickle.dumps(model)) / 1024, nodes=n_nodes(model))
        per.append(dict(session_metrics(r), **cost))
    return per


# ---------------------------------------------------------------------------
def main():
    CSV_DIR.mkdir(parents=True, exist_ok=True)
    data = evaluate.all_sessions()
    feat_ms = {}
    for s, m, _ in data:
        feat_ms[s["id"]] = float(np.median([feature_ms(s, m) for _ in range(3)]))
    print(f"主機：{platform.machine()} {platform.processor() or ''}，Python {platform.python_version()}，全部單執行緒")
    print("整場特徵計算（ms）：" + "、".join(f"{k.split('_')[0]} {v:.1f}" for k, v in feat_ms.items()))

    methods = [n for n, _ in ESTIMATORS] + [rf_name(n, d) for n, d in RF_GRID] + [NO_CLIMATE, "XGBoost", "LightGBM", "Ridge"]
    rows, per_rows = [], []
    for sc in SCENARIOS:
        tests = evaluate.test_indices(data, sc)
        folds = [evaluate.fold(data, i, sc) for i in tests]
        print(f"\n==== 情境 {sc}（{SCENARIO_NAMES[sc]}），{len(tests)} 場 ====")
        per_method = {}
        for name, make in ESTIMATORS:
            per_method[name] = run_estimator(make, data, sc)
        for name in methods[len(ESTIMATORS):]:
            per_method[name] = run_ml(name, data, folds, feat_ms)
            print(f"  {name} 完成", flush=True)
        print(f"\n  {'方法':12} {'ETA MAE':>8} {'不含S4':>7} {'進度MAE':>7} {'訓練s':>7} {'單次ms p50':>10} {'max':>7}"
              f" {'每步µs':>9} {'大小KB':>8} {'節點':>7}  vs EKF / vs {RF_REF}")
        for name in methods:
            per = per_method[name]
            sm = evaluate.summarize(per)
            cost = {k: float(np.median([p[k] for p in per])) for k in ("train_s", "step_us", "size_kb", "nodes")}
            cost["call_ms"] = float(np.median([p["call_ms"] for p in per]))
            cost["call_ms_max"] = float(np.max([p["call_ms"] for p in per]))
            vs = {}
            for ref in ("EKF", RF_REF):
                if name != ref:
                    pv = paired_vs(per, per_method[ref])
                    vs.update({f"vs_{'ekf' if ref == 'EKF' else 'rf300'}_{k}": v for k, v in pv.items()})
            row = dict(scenario=sc, method=name, n=len(per), **sm, **cost, **vs)
            rows.append(row)
            per_rows += [dict(scenario=sc, method=name, **p) for p in per]

            def v(key):
                return (f"{row[f'{key}_mean_diff']:+.2f}[{row[f'{key}_ci_lo']:+.2f},{row[f'{key}_ci_hi']:+.2f}]"
                        if f"{key}_mean_diff" in row else "（對照）")
            print(f"  {name:12} {sm['eta_mae']:8.2f} {sm['eta_mae_nofan']:7.2f} {sm['progress_mae']:7.3f}"
                  f" {cost['train_s']:7.2f} {cost['call_ms']:10.2f} {cost['call_ms_max']:7.1f} {cost['step_us']:9.0f}"
                  f" {cost['size_kb']:8.0f} {cost['nodes']:7.0f}  {v('vs_ekf')} / {v('vs_rf300')}")
    pd.DataFrame(rows).to_csv(CSV_DIR / "cost_accuracy.csv", index=False)
    pd.DataFrame(per_rows).to_csv(CSV_DIR / "cost_sessions.csv", index=False)
    print(CSV_DIR / "cost_accuracy.csv")


if __name__ == "__main__":
    main()
