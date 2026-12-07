"""服務的程式路徑要和實驗（clothes_predict，實驗 C）得到一模一樣的結果。

EKF：逐場和實驗的線上回放（evaluate.replay）比對；服務每次用「到現在為止」的資料從頭濾波，結果要相同。
隨機森林：留一件衣物交叉驗證的逐場 ETA MAE 要等於實驗 C1 的「RF-30/d6 −溫濕度」N0（out/csv/cost_sessions.csv）。
"""
import numpy as np
import pytest
from clothes_predict import evaluate
from clothes_predict.ekf import EKF

from predictor import profile as profiles
from predictor import train
from predictor.methods import EkfMethod
from predictor.session import Session

# 實驗 C1「RF-30/d6 −溫濕度」N0 的逐場 ETA MAE（小時）
RF_N0_EXPECTED = {
    "S1_1114": 2.706439, "S2_1115": 0.566937, "S3_1117a": 2.106368, "S4_1117b": 2.346129, "S5_1119": 2.930199,
    "S6_1123": 0.805227, "S7_1126": 2.059046, "S8_1130": 1.055129, "S9_1201a": 2.323280, "S10_1201b": 2.216329,
}


def replay_service(s: Session, prof: dict) -> dict:
    t = s.m["t_h"].to_numpy()
    method, log = EkfMethod(), []
    tr = evaluate.truth(s.m)
    for k in evaluate.eval_steps(len(t)):
        p = method.predict(Session(s.id, s.garment_id, s.m.iloc[:k + 1]), prof)
        log.append((t[k], p.t_dry_h, p.progress, tr["progress"][k]))
    return evaluate.session_metrics(dict(sess=dict(id=s.id, garment=s.garment_id), log=np.array(log), truth=tr))


def experiment(scenario):
    res = evaluate.replay(lambda p: EKF(p, "twophase", "off", False), scenario=scenario)
    return {r["sess"]["id"]: evaluate.session_metrics(r) for r in res}


def short(sid):
    return sid.removeprefix("seed:")


@pytest.mark.parametrize("scenario", ["H", "N1"])
def test_ekf_matches_experiment(seeds, scenario):
    exp = experiment(scenario)
    got = {}
    for s in seeds:
        sid = short(s.id)
        if sid not in exp:
            continue
        if scenario == "H":   # 這件衣物的其他場當紀錄
            prof = profiles.build(s.garment_id, [x for x in seeds if x.id != s.id])
        else:                 # 新衣物：只有其他衣物的紀錄 + 手動輸入的乾重（實驗的 measured_dry）
            garment = s.garment_id.removeprefix("seed:")
            dry = evaluate.measured_dry(garment, blocked={garment})
            prof = profiles.build(s.garment_id, [x for x in seeds if x.garment_id != s.garment_id], dry, "manual")
        assert prof["scenario"] == scenario
        got[sid] = replay_service(s, prof)
    assert set(got) == set(exp)
    for sid in exp:
        assert got[sid]["eta_mae"] == pytest.approx(exp[sid]["eta_mae"], abs=1e-9), sid
        assert got[sid]["progress_mae"] == pytest.approx(exp[sid]["progress_mae"], abs=1e-9), sid
    mean = np.mean([g["eta_mae"] for g in got.values()])
    assert mean == pytest.approx({"H": 1.47, "N1": 1.41}[scenario], abs=0.005)


def test_rf_cross_validation_matches_experiment(seeds):
    cv = train.cross_validate(seeds)
    got = {short(p["id"]): p["eta_mae"] for p in cv["per_session"]}
    assert set(got) == set(RF_N0_EXPECTED)
    for sid, v in RF_N0_EXPECTED.items():
        assert got[sid] == pytest.approx(v, abs=1e-6), sid
    assert cv["eta_mae"] == pytest.approx(1.91, abs=0.005)
