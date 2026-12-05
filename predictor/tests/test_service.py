"""服務一輪的流程（不需要資料庫）：用假的 Store 回放實驗 CSV 的原始讀值，形狀和 db.Store 回傳的一樣。"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest
from clothes_predict import data
from clothes_predict.data import COUNTS_PER_GRAM, SESSIONS, TARE_COUNT, frame_from_raw

from predictor.config import Config
from predictor.service import Service, build_session

CLIP = str(uuid.uuid4())


def raw_of(sess: dict) -> pd.DataFrame:
    """實驗 CSV → 資料庫 clothes_raw 的形狀（UTC 時間 index、三個原始欄位）。"""
    df = data.load(data.DATA_DIR / sess["file"]).loc[sess["start"]:sess["end"]]
    df = df[["hx711_raw", "ads1115_raw", "touch_raw"]].copy()
    df.index = df.index.tz_localize("Asia/Taipei").tz_convert("UTC")
    return df


class FakeStore:
    def __init__(self, raw: pd.DataFrame, divider, enabled=True, scale=(TARE_COUNT, COUNTS_PER_GRAM)):
        self.raw, self.divider, self.enabled, self.scale = raw, divider, enabled, scale
        self.active, self.ended, self.labels, self.preds, self.models, self.beats = [], [], {}, [], [], []
        self.site = {}       # app_settings 的其他 key（predict_retrain_hour 等）
        self.requests = []   # predictor_requests

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass

    # 讀
    def settings(self):
        return {"prediction_enabled": self.enabled, **self.site}

    def pending_requests(self):
        return [r for r in self.requests if r.get("done") is None]

    def start_request(self, rid):
        next(r for r in self.requests if r["id"] == rid)["started"] = True

    def finish_request(self, rid, result):
        next(r for r in self.requests if r["id"] == rid)["done"] = result

    def active_sessions(self):
        return self.active

    def unlabelled(self):
        return [r for r in self.ended if r["id"] not in self.labels]

    def labelled(self):
        out = []
        for r in self.ended:
            lab = self.labels.get(r["id"])
            if lab is not None and lab.valid:
                out.append({**r, "w0_g": lab.w0, "w_end_g": lab.w_end, "loss_g": lab.loss,
                            "t_dry_h": lab.t_dry_h, "rate_gph": lab.rate})
        return out

    def readings(self, clip_id, start, end):
        df = self.raw.loc[pd.Timestamp(start):(pd.Timestamp(end) if end is not None else None)]
        return df

    def scale_at(self, clip_id, at):
        return self.scale

    def divider_at(self, clip_id, at):
        return self.divider

    def active_model(self, method):
        return None

    # 寫
    def save_label(self, sid, lab):
        self.labels[sid] = lab

    def save_predictions(self, sid, origin, offset_h, scenario, res):
        self.preds.append(dict(sid=sid, origin=origin, offset_h=offset_h, scenario=scenario, res=res))

    def save_model(self, method, bundle, active):
        self.models.append((method, bundle["version"], active))

    def heartbeat(self, info):
        self.beats.append(info)


S2 = SESSIONS[1]   # 運動長褲


@pytest.fixture(scope="module")
def s2_raw():
    return raw_of(S2)


def test_weight_matches_the_app_formula():
    """docs/SENSOR-FORMULAS.md 的衣夾-01：(169540 − 105836) / 393.2 ≈ 162.0 g（和 app 的 weight.ts 同一個數）。"""
    idx = pd.DatetimeIndex([datetime(2026, 12, 1, tzinfo=timezone.utc)])
    m = frame_from_raw(pd.DataFrame({"hx711_raw": [169540]}, index=idx), 105836, 393.2, np.nan, np.nan)
    assert m["w"].iloc[0] == pytest.approx(162.01, abs=0.01)


def test_db_shaped_readings_give_the_same_frame_as_the_experiment(s2_raw):
    store = FakeStore(s2_raw, data.session_divider(S2))
    s = build_session(store, "x", "g", CLIP, s2_raw.index[0].to_pydatetime())
    ref = data.load_session(S2)
    assert len(s.m) == len(ref)
    np.testing.assert_allclose(s.m["w"].to_numpy(), ref["w"].to_numpy())
    np.testing.assert_allclose(s.m["t_h"].to_numpy(), ref["t_h"].to_numpy())


def test_no_scale_or_no_readings_means_no_session(s2_raw):
    start = s2_raw.index[0].to_pydatetime()
    assert build_session(FakeStore(s2_raw, None, scale=None), "x", "g", CLIP, start) is None
    assert build_session(FakeStore(s2_raw.iloc[:0], None), "x", "g", CLIP, start) is None


@pytest.fixture(scope="module")
def first_cycle(s2_raw, tmp_path_factory):
    """新衣物（UUID，沒量乾重）晾了 3 小時：第一輪沒有模型 → 用種子資料訓練 → RF 預測。"""
    start = s2_raw.index[0].to_pydatetime()
    now = start + timedelta(hours=3)
    store = FakeStore(s2_raw.loc[:pd.Timestamp(now)], data.session_divider(S2))
    store.active = [dict(id="sess-1", clip_id=CLIP, garment_id=str(uuid.uuid4()), started_at=start - timedelta(minutes=2),
                         dry_weight_g=None, dry_weight_source=None)]
    cfg = Config(model_dir=str(tmp_path_factory.mktemp("models")))
    svc = Service(cfg, lambda: store, clock=lambda: now)
    info = svc.cycle()
    return svc, store, info, cfg


def test_first_cycle_uses_the_pre_trained_model_and_predicts_with_rf(first_cycle):
    svc, store, info, cfg = first_cycle
    assert info["errors"] == {}
    assert svc.rf.version.startswith("rf-seed-") and svc.rf.bundle["n_sessions"] == 10
    assert store.models == [("rf", svc.rf.version, True)]   # 記成 active，沒有訓練
    assert (__import__("pathlib").Path(cfg.model_dir) / f"{svc.rf.version}.joblib").exists()
    assert info["last_train"] is None
    (p,) = store.preds
    assert p["scenario"] == "N0" and p["res"].shown.method == "rf" and p["res"].shadows == []
    assert p["offset_h"] == pytest.approx(2 / 60, abs=1 / 60)   # 原點是每分鐘中位數的那一分鐘
    assert info["sessions"] == 1 and info["predicted"] == 1 and info["by_method"] == {"rf": 1}
    assert store.beats[-1] is info


def test_without_the_pre_trained_model_the_first_cycle_trains(s2_raw, tmp_path):
    start = s2_raw.index[0].to_pydatetime()
    now = start + timedelta(hours=3)
    store = FakeStore(s2_raw.loc[:pd.Timestamp(now)], data.session_divider(S2))
    svc = Service(Config(model_dir=str(tmp_path), seed_model=None), lambda: store, clock=lambda: now)
    info = svc.cycle()
    assert info["last_train"]["reason"] == "no_model" and store.models == [("rf", svc.rf.version, True)]


def test_a_lost_model_file_falls_back_to_the_pre_trained_model(tmp_path):
    store = FakeStore(pd.DataFrame(), None)
    store.active_model = lambda method: {"version": "rf-gone", "cv_mae_h": 1.0}
    svc = Service(Config(model_dir=str(tmp_path), use_seed_data=True), lambda: store)
    svc.load_active_model(store)
    assert svc.rf.version.startswith("rf-seed-") and store.models == [("rf", svc.rf.version, True)]
    assert svc.last_train_at == datetime.fromisoformat(svc.rf.bundle["trained_at"])


def test_dry_weight_switches_to_ekf_with_rf_as_shadow(first_cycle):
    svc, store, _, _ = first_cycle
    store.preds.clear()
    store.active[0] = {**store.active[0], "dry_weight_g": 81.0, "dry_weight_source": "clip"}
    info = svc.cycle()
    (p,) = store.preds
    assert p["scenario"] == "N1" and p["res"].shown.method == "ekf"
    assert [x.method for x in p["res"].shadows] == ["rf"]
    assert p["res"].shown.progress is not None and p["res"].shown.future_t
    assert info["by_method"] == {"ekf": 1}
    assert len(store.models) == 1   # 有模型了，不會每輪都重新訓練


def test_prediction_switch_off_skips_predicting(first_cycle):
    svc, store, _, _ = first_cycle
    store.preds.clear()
    store.enabled = False
    info = svc.cycle()
    store.enabled = True
    assert store.preds == [] and info["prediction_enabled"] is False and store.beats[-1] is info


def test_a_finished_record_is_labelled_and_schedules_a_retrain(s2_raw, tmp_path):
    start = s2_raw.index[0].to_pydatetime()
    end = s2_raw.index[-1].to_pydatetime()
    store = FakeStore(s2_raw, data.session_divider(S2))
    store.ended = [dict(id="done-1", clip_id=CLIP, garment_id=str(uuid.uuid4()), started_at=start, ended_at=end, outcome="dry")]
    now = [end + timedelta(minutes=1)]
    svc = Service(Config(model_dir=str(tmp_path), retrain_delay_min=30), lambda: store, clock=lambda: now[0])
    svc.rf.bundle = {"version": "rf-old", "cv_mae": 9.9}   # 假裝已有模型，避免第一輪就為 no_model 訓練
    svc.loaded = True
    svc.last_train_at = now[0]
    info = svc.cycle()
    assert info["new_labels"] == 1 and store.labels["done-1"].valid
    assert svc.retrain_at == now[0] + timedelta(minutes=30) and store.models == []
    now[0] += timedelta(minutes=31)
    info = svc.cycle()
    assert info["new_labels"] == 0 and info["last_train"]["reason"] == "new_records"
    assert info["last_train"]["n_sessions"] == len(SESSIONS) + 1
    assert store.models and store.models[-1][2] is True   # cv 9.9 h 的舊模型一定被換掉


def test_early_or_missing_data_is_labelled_invalid(s2_raw, tmp_path):
    start = s2_raw.index[0].to_pydatetime()
    store = FakeStore(s2_raw, data.session_divider(S2), scale=None)
    store.ended = [dict(id="e1", clip_id=CLIP, garment_id="g", started_at=start, ended_at=start + timedelta(hours=5), outcome="dry")]
    svc = Service(Config(model_dir=str(tmp_path), use_seed_data=False), lambda: store)
    svc.loaded = True
    svc.label_pending(store)
    assert store.labels["e1"].valid is False and store.labels["e1"].reason == "no_data"
    assert svc.retrain_at is None


def test_a_broken_step_is_reported_not_raised(s2_raw, tmp_path):
    store = FakeStore(s2_raw, None)
    store.unlabelled = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
    svc = Service(Config(model_dir=str(tmp_path)), lambda: store)
    svc.rf.bundle = {"version": "rf-x", "cv_mae": 1.0}
    svc.loaded = True
    svc.last_train_at = datetime.now(timezone.utc)
    info = svc.cycle()
    assert info["errors"] == {"label": "RuntimeError: boom"} and store.beats[-1] is info


def test_daily_retrain_runs_once_per_day_and_not_on_restart(tmp_path):
    """台北 03:00 換日；載入的模型若是這個時段訓練的，重啟後不會再訓練。"""
    tpe = __import__("zoneinfo").ZoneInfo("Asia/Taipei")
    svc = Service(Config(model_dir=str(tmp_path), use_seed_data=False, retrain_daily_hour=3), lambda: None)
    assert svc.daily_due_at(datetime(2026, 12, 5, 2, 59, tzinfo=tpe)) == datetime(2026, 12, 4, 3, 0, tzinfo=tpe)
    assert svc.daily_due_at(datetime(2026, 12, 5, 3, 0, tzinfo=tpe)) == datetime(2026, 12, 5, 3, 0, tzinfo=tpe)
    trained = datetime(2026, 12, 5, 19, 0, tzinfo=tpe)
    bundle = {"version": "rf-x", "cv_mae": 1.0, "trained_at": trained.astimezone(timezone.utc).isoformat()}
    path = tmp_path / "rf-x.joblib"
    __import__("joblib").dump(bundle, path)

    class Store:
        def active_model(self, method):
            return {"version": "rf-x", "cv_mae_h": 1.0}
    svc.load_active_model(Store())
    trains = []

    def fake_train(store, reason):
        trains.append(reason)
        svc.last_train_at = svc.clock()
    svc.train = fake_train
    svc.clock = lambda: datetime(2026, 12, 5, 23, 0, tzinfo=tpe)
    svc.maybe_train(None)
    assert trains == []
    svc.clock = lambda: datetime(2026, 12, 6, 3, 1, tzinfo=tpe)
    svc.maybe_train(None)
    svc.maybe_train(None)
    assert trains == ["daily"]


def fake_trainer(svc):
    trains = []

    def fake_train(store, reason):
        trains.append(reason)
        svc.last_train_at = svc.clock()
        svc.retrain_at = svc.retrain_scheduled_from = None
        return dict(reason=reason, version="rf-new")
    svc.train = fake_train
    return trains


def test_site_settings_change_the_retrain_schedule(tmp_path):
    """網站設定優先於 predictor.yaml；null 關掉那一種自動重新訓練。"""
    tpe = __import__("zoneinfo").ZoneInfo("Asia/Taipei")
    now = [datetime(2026, 12, 5, 10, 0, tzinfo=tpe)]
    svc = Service(Config(model_dir=str(tmp_path), use_seed_data=False, retrain_daily_hour=3), lambda: None, clock=lambda: now[0])
    svc.rf.bundle = {"version": "rf-x"}
    svc.last_train_at = now[0]
    trains = fake_trainer(svc)

    svc.apply_settings({"predict_retrain_hour": 20})
    assert svc.schedule(now[0])["next_daily_at"] == datetime(2026, 12, 5, 20, 0, tzinfo=tpe).isoformat()
    now[0] = datetime(2026, 12, 5, 20, 1, tzinfo=tpe)
    svc.maybe_train(None)
    assert trains == ["daily"]   # 改成比較晚的時間，當天還是會訓練

    svc.apply_settings({"predict_retrain_hour": None})
    now[0] += timedelta(days=2)
    svc.maybe_train(None)
    assert trains == ["daily"] and svc.schedule(now[0])["next_daily_at"] is None

    # 有新紀錄、延遲 30 分鐘 → 改成 null 取消 → 改成 5 分鐘從出現新紀錄的時間重算
    svc.retrain_scheduled_from = now[0]
    svc.apply_settings({"predict_retrain_hour": None, "predict_retrain_delay_min": 30})
    assert svc.retrain_at == now[0] + timedelta(minutes=30)
    svc.apply_settings({"predict_retrain_hour": None, "predict_retrain_delay_min": None})
    assert svc.retrain_at is None
    svc.apply_settings({"predict_retrain_hour": None, "predict_retrain_delay_min": 5})
    assert svc.retrain_at == now[0] + timedelta(minutes=5)
    assert svc.apply_settings({"prediction_enabled": False}) is False


def test_automatic_retraining_is_off_by_default(tmp_path):
    """預設（predictor.yaml、Config）不自動重新訓練；只有沒有模型時訓練一次，其餘要在網站開啟或手動。"""
    from predictor.config import load
    shipped = load()
    assert shipped.retrain_daily_hour is None and shipped.retrain_delay_min is None
    tpe = __import__("zoneinfo").ZoneInfo("Asia/Taipei")
    now = [datetime(2026, 12, 5, 10, 0, tzinfo=tpe)]
    svc = Service(Config(model_dir=str(tmp_path), use_seed_data=False), lambda: None, clock=lambda: now[0])
    svc.apply_settings({})
    trains = fake_trainer(svc)
    svc.maybe_train(None)
    assert trains == ["no_model"]
    svc.rf.bundle = {"version": "rf-x"}
    svc.retrain_scheduled_from = now[0]   # 有新紀錄也不排
    now[0] += timedelta(days=3)
    svc.maybe_train(None)
    assert trains == ["no_model"] and svc.schedule(now[0]) == dict(daily_hour=None, delay_min=None, new_records_at=None, next_daily_at=None)


def test_a_retrain_requested_on_the_site_runs_once_and_reports_back(s2_raw, tmp_path):
    store = FakeStore(s2_raw, None)
    store.requests = [dict(id=1, kind="retrain"), dict(id=2, kind="retrain")]
    svc = Service(Config(model_dir=str(tmp_path), use_seed_data=False), lambda: store)
    svc.rf.bundle = {"version": "rf-x"}
    svc.last_train_at = datetime.now(timezone.utc)
    svc.loaded = True
    trains = fake_trainer(svc)
    svc.cycle()
    assert trains == ["manual"]
    assert [r["done"] for r in store.requests] == [dict(reason="manual", version="rf-new")] * 2
    svc.cycle()
    assert trains == ["manual"]


def test_recent_errors_keep_one_entry_per_repeated_error(s2_raw, tmp_path):
    store = FakeStore(s2_raw, None)
    store.unlabelled = lambda: (_ for _ in ()).throw(RuntimeError("boom"))
    svc = Service(Config(model_dir=str(tmp_path), use_seed_data=False), lambda: store)
    svc.rf.bundle = {"version": "rf-x"}
    svc.last_train_at = datetime.now(timezone.utc)
    svc.loaded = True
    svc.cycle()
    info = svc.cycle()
    (err,) = info["recent_errors"]
    assert err["step"] == "label" and err["count"] == 2 and err["message"] == "RuntimeError: boom"
    store.unlabelled = lambda: []
    info = svc.cycle()
    assert info["errors"] == {} and len(info["recent_errors"]) == 1   # 修好之後紀錄還在，可以看到何時最後發生
