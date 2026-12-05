"""隨機森林的訓練、交叉驗證與上線判斷。

訓練資料：有效標註的場次（labels.label），可以包含實驗的種子資料（seed.py）。
每場的特徵用 N0 的 profile 算（失水量先驗只看「其他衣物」），和實驗 C 的 N0 情境完全相同：
    第 10 分鐘起每 5 分鐘一筆，到乾的時間為止；標籤 = 剩餘時間（h）；每場權重相同（1 / 該場筆數）
交叉驗證：留一件衣物（拿掉這件衣物的所有場次訓練，再測它的每一場），指標同實驗（evaluate.session_metrics 的 ETA MAE）。
上線判斷：新模型的交叉驗證 MAE 不比目前的差超過 tolerance 才換。
"""
from __future__ import annotations

from datetime import datetime, timezone

import numpy as np
import pandas as pd
from clothes_predict import evaluate, ml

from . import profile as profiles
from .methods.rf import FEATURES
from .session import Session

N_ESTIMATORS, MAX_DEPTH, MIN_SAMPLES_LEAF = 30, 6, 5


def make_model():
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.impute import SimpleImputer
    from sklearn.pipeline import make_pipeline
    return make_pipeline(SimpleImputer(strategy="median", keep_empty_features=True),
                         RandomForestRegressor(n_estimators=N_ESTIMATORS, max_depth=MAX_DEPTH,
                                               min_samples_leaf=MIN_SAMPLES_LEAF, max_features=1.0,
                                               random_state=0, n_jobs=1))


def usable(sessions: list[Session]) -> list[Session]:
    return [s for s in sessions if s.label is not None and s.label.valid]


def n0_profile(s: Session, pool: list[Session]) -> dict:
    return profiles.build(s.garment_id, [x for x in pool if x.garment_id != s.garment_id])


def rows(s: Session, pool: list[Session]):
    t = s.m["t_h"].to_numpy()
    ks = [k for k in range(ml.MIN_K, len(t), ml.SAMPLE_EVERY) if t[k] <= s.label.t_dry_h]
    X = ml.features_from_base(ml.compute_base(s.m), n0_profile(s, pool), ks)[FEATURES]
    return X, s.label.t_dry_h - t[ks]


def fit(sessions: list[Session]):
    pool = usable(sessions)
    if len({s.garment_id for s in pool}) < 2:
        raise ValueError("至少要有兩件衣物的有效紀錄才能訓練（失水量先驗要用其他衣物）")
    X, y, g = [], [], []
    for i, s in enumerate(pool):
        Xi, yi = rows(s, pool)
        X.append(Xi)
        y.append(yi)
        g += [i] * len(yi)
    X, y, g = pd.concat(X, ignore_index=True), np.concatenate(y), np.asarray(g)
    w = 1.0 / pd.Series(g).map(pd.Series(g).value_counts()).to_numpy()
    model = make_model()
    model.fit(X, y, randomforestregressor__sample_weight=w)
    return model


def predict_steps(model, s: Session, pool: list[Session]) -> dict:
    """在第 10 分鐘起每 10 分鐘預測一次（和實驗回放相同），回傳 evaluate.session_metrics 的輸入格式。"""
    t = s.m["t_h"].to_numpy()
    ks = evaluate.eval_steps(len(t))
    X = ml.features_from_base(ml.compute_base(s.m), n0_profile(s, pool), ks)[FEATURES]
    pred = t[ks] + np.maximum(model.predict(X), 0)
    prog = evaluate.truth(s.m)["progress"][ks]
    log = np.column_stack([t[ks], pred, t[ks] / np.maximum(pred, 1e-6), prog])
    return dict(sess=dict(id=s.id, garment=s.garment_id), m=s.m, log=log,
                truth=dict(t_dry=s.label.t_dry_h))


def cross_validate(sessions: list[Session]) -> dict:
    """留一件衣物交叉驗證。回傳 dict(eta_mae, per_session=[...])；衣物少於 3 件時（拿掉一件就不能訓練）回 eta_mae=NaN。"""
    pool = usable(sessions)
    garments = sorted({s.garment_id for s in pool})
    per = []
    if len(garments) >= 3:
        for gid in garments:
            train = [s for s in pool if s.garment_id != gid]
            model = fit(train)
            for s in (x for x in pool if x.garment_id == gid):
                per.append(evaluate.session_metrics(predict_steps(model, s, train)))
    mae = float(np.mean([p["eta_mae"] for p in per])) if per else float("nan")
    return dict(eta_mae=mae, per_session=per)


def train_bundle(sessions: list[Session], now: datetime | None = None) -> dict:
    """訓練全部資料的模型 + 交叉驗證成績，打包成 RfMethod 讀得懂的 bundle。"""
    now = now or datetime.now(timezone.utc)
    pool = usable(sessions)
    cv = cross_validate(pool)
    return dict(model=fit(pool), version=now.strftime("rf-%Y%m%dT%H%M%SZ"), trained_at=now.isoformat(),
                n_sessions=len(pool), n_garments=len({s.garment_id for s in pool}), cv_mae=cv["eta_mae"],
                features=FEATURES, params=dict(n_estimators=N_ESTIMATORS, max_depth=MAX_DEPTH,
                                               min_samples_leaf=MIN_SAMPLES_LEAF))


def should_promote(new: dict, current: dict | None, tolerance_h: float = 0.1) -> bool:
    """沒有現行模型就上線；兩邊都有交叉驗證成績時，新模型不能差超過 tolerance_h。"""
    if current is None:
        return True
    a, b = new.get("cv_mae"), current.get("cv_mae")
    if a is None or not np.isfinite(a):
        return False
    if b is None or not np.isfinite(b):
        return True
    return a <= b + tolerance_h
