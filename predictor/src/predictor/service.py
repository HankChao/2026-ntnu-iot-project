"""預測服務的一輪（每 interval_s 秒）：標註新紀錄 → 需要時重新訓練 → 預測所有晾衣中的真實場次 → 寫狀態。

每一步出錯都只記 log、寫進狀態，不會讓服務停掉；資料庫斷線時這一輪跳過，下一輪重連。
"""
from __future__ import annotations

import logging
import math
import time
from collections import deque
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import joblib
import pandas as pd
from clothes_predict.data import frame_from_raw

from . import chain, labels, seed_model, train
from . import profile as profiles
from .config import Config
from .methods import REGISTRY, RfMethod
from .seed import seed_sessions
from .session import Label, Session

log = logging.getLogger(__name__)
TAIPEI = ZoneInfo("Asia/Taipei")
VERSION = "0.2.0"
RECENT_ERRORS = 20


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
        self.retrain_at: datetime | None = None     # 有新紀錄後排定的重新訓練時間
        self.retrain_scheduled_from: datetime | None = None   # 出現新紀錄的時間（改延遲時重算用）
        self.last_train_at: datetime | None = None  # 最後一次訓練（任何原因），每日重新訓練看它
        self.loaded = False
        self.last_train: dict | None = None
        self.recent_errors: deque[dict] = deque(maxlen=RECENT_ERRORS)
        # 網站設定（app_settings）每輪讀一次；沒設定的用 predictor.yaml
        self.retrain_hour: int | None = cfg.retrain_daily_hour
        self.retrain_delay_min: int | None = cfg.retrain_delay_min

    # ----- 設定 -----
    def apply_settings(self, settings: dict) -> bool:
        """網站設定：predict_retrain_hour / predict_retrain_delay_min（null = 不自動）、prediction_enabled。"""
        self.retrain_hour = settings.get("predict_retrain_hour", self.cfg.retrain_daily_hour)
        delay = settings.get("predict_retrain_delay_min", self.cfg.retrain_delay_min)
        if delay != self.retrain_delay_min and self.retrain_scheduled_from is not None:
            # 有新紀錄在等、而且改了延遲：照新的延遲重算（改成不自動就取消，從不自動改成有延遲就排上）
            self.retrain_at = None if delay is None else self.retrain_scheduled_from + timedelta(minutes=delay)
        self.retrain_delay_min = delay
        return settings.get("prediction_enabled", True) is not False

    def daily_due_at(self, now: datetime) -> datetime | None:
        """最近一次（≤ now）的每日重新訓練時間；沒設定每日重新訓練時是 None。"""
        if self.retrain_hour is None:
            return None
        local = now.astimezone(TAIPEI)
        at = local.replace(hour=self.retrain_hour, minute=0, second=0, microsecond=0)
        return at if at <= local else at - timedelta(days=1)

    def schedule(self, now: datetime) -> dict:
        due = self.daily_due_at(now)
        nxt = None if due is None else (due if self.last_train_at is None or self.last_train_at < due else due + timedelta(days=1))
        return dict(daily_hour=self.retrain_hour, delay_min=self.retrain_delay_min,
                    new_records_at=self.retrain_at.isoformat() if self.retrain_at else None,
                    next_daily_at=nxt.isoformat() if nxt else None)

    # ----- 模型 -----
    def model_path(self, version: str) -> Path:
        return Path(self.cfg.model_dir) / f"{version}.joblib"

    def load_active_model(self, store) -> None:
        row = store.active_model("rf")
        if row:
            path = self.model_path(row["version"])
            self.rf.bundle = joblib.load(path) if path.exists() else None
            if self.rf.bundle is None:
                log.warning("active model %s has no file at %s", row["version"], path)
        if self.rf.bundle is None:
            self.use_seed_model(store, row)
        if self.rf.bundle is not None:
            # 重啟服務不會因此多訓練一次：每日重新訓練從這個模型的訓練時間算
            self.last_train_at = datetime.fromisoformat(self.rf.bundle["trained_at"])
        self.loaded = True

    def use_seed_model(self, store, row: dict | None) -> None:
        """資料庫沒有可用的模型：改用預先訓練好的種子模型（seed_model.py），記成 active，不用先訓練。
        讀不到（沒有檔案、版本對不上）時什麼都不做，maybe_train 會因為 no_model 訓練一次。"""
        if not self.cfg.use_seed_data or not self.cfg.seed_model:
            return
        path = Path(self.cfg.seed_model)
        bundle = seed_model.load(path if path.is_absolute() else seed_model.ROOT / path)
        if bundle is None:
            return
        target = self.model_path(bundle["version"])
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            joblib.dump(bundle, target)
        if not row or row["version"] != bundle["version"]:
            store.save_model("rf", bundle, True)
        self.rf.bundle = bundle
        log.info("using pre-trained model %s (cv %.2f h on %d seed sessions)", bundle["version"], bundle["cv_mae"], bundle["n_sessions"])

    def training_sessions(self, store) -> list[Session]:
        out = list(self.seeds)
        for r in store.labelled():
            s = build_session(store, r["id"], r["garment_id"], r["clip_id"], r["started_at"], r["ended_at"], label_from_row(r))
            if s is not None:
                out.append(s)
        return out

    def train(self, store, reason: str) -> dict:
        sessions = self.training_sessions(store)
        bundle = train.train_bundle(sessions, self.clock())
        promote = train.should_promote(bundle, self.rf.bundle, self.cfg.promote_tolerance_h)
        if promote:
            path = self.model_path(bundle["version"])
            path.parent.mkdir(parents=True, exist_ok=True)
            joblib.dump(bundle, path)
            self.rf.bundle = bundle
        store.save_model("rf", bundle, promote)
        self.last_train_at = self.clock()
        self.retrain_at = self.retrain_scheduled_from = None
        self.last_train = dict(at=self.last_train_at.isoformat(), reason=reason, version=bundle["version"],
                               cv_mae_h=bundle["cv_mae"], n_sessions=bundle["n_sessions"], promoted=promote)
        log.info("trained %s (%s): cv %.2f h on %d sessions, promoted=%s", bundle["version"], reason,
                 bundle["cv_mae"], bundle["n_sessions"], promote)
        return self.last_train

    def maybe_train(self, store, force: bool = False) -> None:
        now = self.clock()
        due = self.daily_due_at(now)
        reason = None
        if force:
            reason = "manual"
        elif self.rf.bundle is None:
            reason = "no_model"
        elif self.retrain_at and now >= self.retrain_at:
            reason = "new_records"
        elif due is not None and (self.last_train_at is None or self.last_train_at < due):
            reason = "daily"
        if reason is not None:
            self.train(store, reason)

    def handle_requests(self, store) -> int:
        """網站按的「立即重新訓練」（predictor_requests）。同時有好幾筆在等，只訓練一次、全部回同一個結果。"""
        pending = [r for r in store.pending_requests() if r["kind"] == "retrain"]
        if not pending:
            return 0
        for r in pending:
            store.start_request(r["id"])
        try:
            result = self.train(store, "manual")
        except Exception as exc:   # noqa: BLE001
            result = dict(error=f"{type(exc).__name__}: {exc}")
            for r in pending:
                store.finish_request(r["id"], result)
            raise
        for r in pending:
            store.finish_request(r["id"], result)
        return len(pending)

    # ----- 標註 -----
    def label_pending(self, store) -> int:
        new_valid = 0
        for r in store.unlabelled():
            s = build_session(store, r["id"], r["garment_id"], r["clip_id"], r["started_at"], r["ended_at"])
            lab = labels.label(s.m, r["outcome"]) if s is not None else Label(False, "no_data")
            store.save_label(r["id"], lab)
            new_valid += lab.valid
        if new_valid:
            self.retrain_scheduled_from = self.clock()
            if self.retrain_delay_min is not None:
                self.retrain_at = self.retrain_scheduled_from + timedelta(minutes=self.retrain_delay_min)
        return new_valid

    # ----- 錯誤紀錄 -----
    def note_errors(self, errors: dict) -> None:
        """最近的錯誤（最多 RECENT_ERRORS 種）。同一個錯誤每輪都發生時只更新最後時間和次數，不洗掉其他錯誤。"""
        now = self.clock().isoformat()
        for step, message in errors.items():
            same = next((e for e in self.recent_errors if e["step"] == step and e["message"] == message), None)
            if same:
                same.update(last_at=now, count=same["count"] + 1)
                self.recent_errors.remove(same)
                self.recent_errors.appendleft(same)
            else:
                self.recent_errors.appendleft(dict(step=step, message=message, first_at=now, last_at=now, count=1))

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
            enabled = self.apply_settings(store.settings())
            for step, fn in (("label", lambda: info.update(new_labels=self.label_pending(store))),
                             ("request", lambda: self.handle_requests(store)),
                             ("train", lambda: self.maybe_train(store, force_train))):
                try:
                    fn()
                except Exception as exc:   # noqa: BLE001
                    log.exception("%s step failed", step)
                    info["errors"][step] = f"{type(exc).__name__}: {exc}"
            info["prediction_enabled"] = enabled
            if enabled:
                try:
                    stats = self.predict_active(store)
                    info["errors"].update(stats.pop("errors"))
                    info.update(stats)
                except Exception as exc:   # noqa: BLE001
                    log.exception("predict step failed")
                    info["errors"]["predict"] = f"{type(exc).__name__}: {exc}"
            self.note_errors(info["errors"])
            info.update(model=self.rf.version, last_train=self.last_train, schedule=self.schedule(self.clock()),
                        recent_errors=list(self.recent_errors), cycle_ms=round((time.perf_counter() - t0) * 1000, 1))
            store.heartbeat(info)
        return info
