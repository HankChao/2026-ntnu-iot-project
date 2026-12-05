"""預測服務的一輪（每 interval_s 秒）：標註新紀錄 → 需要時重新訓練 → 預測所有晾衣中的真實場次 → 寫狀態。

每一步出錯都只記 log、寫進狀態，不會讓服務停掉；資料庫斷線時這一輪跳過，下一輪重連。
"""
from __future__ import annotations

import logging
import math
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import joblib
import pandas as pd
from clothes_predict.data import frame_from_raw

from . import chain, labels, train
from . import profile as profiles
from .config import Config
from .methods import REGISTRY, RfMethod
from .seed import seed_sessions
from .session import Label, Session

log = logging.getLogger(__name__)
TAIPEI = ZoneInfo("Asia/Taipei")
VERSION = "0.1.0"


def build_session(store, sid: str, garment_id: str, clip_id: str, started_at: datetime,
                  ended_at: datetime | None = None, label: Label | None = None) -> Session | None:
    """資料庫的原始讀值 → Session。重量用晾衣開始時生效的校正（換算和 app 的 weight.ts、resistance.ts 相同）。
    沒有讀值或沒有重量校正時回 None（這一場不能預測）。沒有分壓電阻設定時電阻是 NaN（只影響隨機森林的電阻特徵）。"""
    scale = store.scale_at(clip_id, started_at)
    if scale is None:
        return None
    df = store.readings(clip_id, started_at, ended_at)
    if df.empty or df["hx711_raw"].notna().sum() == 0:
        return None
    divider = store.divider_at(clip_id, started_at) or (math.nan, math.nan)
    m = frame_from_raw(df, *scale, *divider)
    if m.empty:
        return None
    return Session(sid, garment_id, m, started_at=started_at, label=label)


def label_from_row(r: dict) -> Label:
    f = lambda k: float(r[k]) if r[k] is not None else math.nan   # noqa: E731
    return Label(True, "ok", f("w0_g"), f("w_end_g"), f("loss_g"), f("t_dry_h"), f("rate_gph"))


class Service:
    def __init__(self, cfg: Config, store_factory, clock=lambda: datetime.now(timezone.utc)):
        self.cfg, self.store_factory, self.clock = cfg, store_factory, clock
        self.seeds = seed_sessions() if cfg.use_seed_data else []
        self.rf = RfMethod(None)
        self.methods = {name: (self.rf if cls is RfMethod else cls()) for name, cls in REGISTRY.items()}
        self.retrain_at: datetime | None = None
        self.last_daily: str | None = None
        self.loaded = False
        self.last_train: dict | None = None

    # ----- 模型 -----
    def model_path(self, version: str) -> Path:
        return Path(self.cfg.model_dir) / f"{version}.joblib"

    def load_active_model(self, store) -> None:
        row = store.active_model("rf")
        if row:
            path = self.model_path(row["version"])
            self.rf.bundle = joblib.load(path) if path.exists() else None
            if self.rf.bundle is None:
                log.warning("active model %s has no file at %s; retraining", row["version"], path)
            else:
                self.last_daily = self.daily_slot(datetime.fromisoformat(self.rf.bundle["trained_at"]))
        self.loaded = True

    def daily_slot(self, at: datetime) -> str:
        """at 屬於哪一天的「每日重新訓練」（台北時間 retrain_daily_hour 點換日）。重啟服務不會因此多訓練一次。"""
        return (at.astimezone(TAIPEI) - timedelta(hours=self.cfg.retrain_daily_hour)).date().isoformat()

    def training_sessions(self, store) -> list[Session]:
        out = list(self.seeds)
        for r in store.labelled():
            s = build_session(store, r["id"], r["garment_id"], r["clip_id"], r["started_at"], r["ended_at"], label_from_row(r))
            if s is not None:
                out.append(s)
        return out

    def train(self, store, reason: str) -> None:
        sessions = self.training_sessions(store)
        bundle = train.train_bundle(sessions, self.clock())
        promote = train.should_promote(bundle, self.rf.bundle, self.cfg.promote_tolerance_h)
        if promote:
            path = self.model_path(bundle["version"])
            path.parent.mkdir(parents=True, exist_ok=True)
            joblib.dump(bundle, path)
            self.rf.bundle = bundle
        store.save_model("rf", bundle, promote)
        self.last_train = dict(at=self.clock().isoformat(), reason=reason, version=bundle["version"],
                               cv_mae_h=bundle["cv_mae"], n_sessions=bundle["n_sessions"], promoted=promote)
        log.info("trained %s (%s): cv %.2f h on %d sessions, promoted=%s", bundle["version"], reason,
                 bundle["cv_mae"], bundle["n_sessions"], promote)

    def maybe_train(self, store, force: bool = False) -> None:
        now = self.clock()
        slot = self.daily_slot(now)
        reason = None
        if force:
            reason = "manual"
        elif self.rf.bundle is None:
            reason = "no_model"
        elif self.retrain_at and now >= self.retrain_at:
            reason = "new_records"
        elif self.last_daily != slot:
            reason = "daily"
        if reason is None:
            return
        self.train(store, reason)
        self.retrain_at = None
        self.last_daily = slot

    # ----- 標註 -----
    def label_pending(self, store) -> int:
        new_valid = 0
        for r in store.unlabelled():
            s = build_session(store, r["id"], r["garment_id"], r["clip_id"], r["started_at"], r["ended_at"])
            lab = labels.label(s.m, r["outcome"]) if s is not None else Label(False, "no_data")
            store.save_label(r["id"], lab)
            new_valid += lab.valid
        if new_valid:
            self.retrain_at = self.clock() + timedelta(minutes=self.cfg.retrain_delay_min)
        return new_valid

    # ----- 預測 -----
    def history(self, store) -> list[Session]:
        db = [Session(r["id"], r["garment_id"], m=None, label=label_from_row(r)) for r in store.labelled()]
        return self.seeds + db

    def predict_active(self, store) -> dict:
        history = self.history(store)
        stats = dict(sessions=0, predicted=0, by_method={}, errors={})
        for r in store.active_sessions():
            stats["sessions"] += 1
            s = build_session(store, r["id"], r["garment_id"], r["clip_id"], r["started_at"])
            if s is None:
                continue
            dry = float(r["dry_weight_g"]) if r["dry_weight_g"] is not None else None
            prof = profiles.build(r["garment_id"], history, dry, r["dry_weight_source"])
            res = chain.run(s, prof, self.methods, self.cfg.chain, self.cfg.shadow)
            for name, err in res.errors.items():
                stats["errors"][name] = err
            if res.shown is None and not res.shadows:
                continue
            origin = s.m.index[0].to_pydatetime()
            offset_h = (pd.Timestamp(origin) - pd.Timestamp(r["started_at"])).total_seconds() / 3600
            store.save_predictions(r["id"], origin, offset_h, prof["scenario"], res)
            if res.shown:
                stats["predicted"] += 1
                stats["by_method"][res.shown.method] = stats["by_method"].get(res.shown.method, 0) + 1
        return stats

    # ----- 一輪 -----
    def cycle(self, force_train: bool = False) -> dict:
        t0 = time.perf_counter()
        info = dict(version=VERSION, chain=self.cfg.chain, shadow=self.cfg.shadow, errors={})
        with self.store_factory() as store:
            if not self.loaded:
                self.load_active_model(store)
            for step, fn in (("label", lambda: info.update(new_labels=self.label_pending(store))),
                             ("train", lambda: self.maybe_train(store, force_train))):
                try:
                    fn()
                except Exception as exc:   # noqa: BLE001
                    log.exception("%s step failed", step)
                    info["errors"][step] = f"{type(exc).__name__}: {exc}"
            enabled = store.prediction_enabled()
            info["prediction_enabled"] = enabled
            if enabled:
                try:
                    stats = self.predict_active(store)
                    info["errors"].update(stats.pop("errors"))
                    info.update(stats)
                except Exception as exc:   # noqa: BLE001
                    log.exception("predict step failed")
                    info["errors"]["predict"] = f"{type(exc).__name__}: {exc}"
            info.update(model=self.rf.version, last_train=self.last_train,
                        cycle_ms=round((time.perf_counter() - t0) * 1000, 1))
            store.heartbeat(info)
        return info
