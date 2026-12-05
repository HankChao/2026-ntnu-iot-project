import numpy as np
import pytest

from predictor import chain, config, train
from predictor import profile as profiles
from predictor.methods import REGISTRY, EkfMethod, RfMethod
from predictor.session import Session


@pytest.fixture(scope="module")
def bundle(seeds):
    return train.train_bundle(seeds)


def prefix(s, minutes):
    return Session(s.id, s.garment_id, s.m.iloc[:minutes])


def test_needs_ten_minutes(seeds, bundle):
    s = seeds[0]
    pr = profiles.build(s.garment_id, [x for x in seeds if x.id != s.id])
    assert not EkfMethod().available(prefix(s, 10), pr)
    assert EkfMethod().available(prefix(s, 11), pr)
    assert not RfMethod(bundle).available(prefix(s, 10), pr)


def test_ekf_needs_dry_weight_and_rf_needs_model(seeds, bundle):
    s = prefix(seeds[0], 120)
    n0 = profiles.build("new-garment", [x for x in seeds if x.id != seeds[0].id])
    assert not EkfMethod().available(s, n0)
    assert not RfMethod(None).available(s, n0)
    assert RfMethod(bundle).available(s, n0)


def test_chain_picks_ekf_with_history_and_rf_without(seeds, bundle):
    s = prefix(seeds[5], 180)
    methods = {"ekf": EkfMethod(), "rf": RfMethod(bundle)}
    hist = [x for x in seeds if x.id != seeds[5].id]
    with_hist = chain.run(s, profiles.build(s.garment_id, hist), methods, ["ekf", "rf"], ["rf"])
    assert with_hist.shown.method == "ekf" and [p.method for p in with_hist.shadows] == ["rf"]
    assert 0 <= with_hist.shown.progress <= 1 and with_hist.shown.future_t and with_hist.shown.past_t
    new = chain.run(s, profiles.build("new-garment", hist), methods, ["ekf", "rf"], ["rf"])
    assert new.shown.method == "rf" and new.shown.model_version == bundle["version"] and new.shadows == []


def test_rf_ignores_dry_weight(seeds, bundle):
    s = prefix(seeds[5], 180)
    hist = [x for x in seeds if x.id != seeds[5].id]
    rf = RfMethod(bundle)
    a = rf.predict(s, profiles.build(s.garment_id, hist))
    b = rf.predict(s, profiles.build("new-garment", hist))
    assert a.t_dry_h > s.m["t_h"].iloc[-1]
    assert np.isfinite(a.t_dry_h) and np.isfinite(b.t_dry_h)


def test_bundle_round_trip(tmp_path, bundle, seeds):
    import joblib
    path = tmp_path / "rf.joblib"
    joblib.dump(bundle, path)
    rf = RfMethod.from_file(path)
    assert rf.version == bundle["version"] and np.isfinite(bundle["cv_mae"])
    assert RfMethod.from_file(tmp_path / "missing.joblib").bundle is None
    assert bundle["n_sessions"] == 10 and bundle["n_garments"] == 4


def test_should_promote():
    assert train.should_promote({"cv_mae": 3.0}, None)
    assert train.should_promote({"cv_mae": 2.05}, {"cv_mae": 2.0}, 0.1)
    assert not train.should_promote({"cv_mae": 2.2}, {"cv_mae": 2.0}, 0.1)
    assert not train.should_promote({"cv_mae": float("nan")}, {"cv_mae": 2.0})


def test_config(tmp_path):
    cfg = config.load()
    assert cfg.chain == ["ekf", "rf"] and set(cfg.chain) <= set(REGISTRY)
    bad = tmp_path / "bad.yaml"
    bad.write_text("chain: [ekf, nope]\n")
    with pytest.raises(ValueError, match="nope"):
        config.load(bad)
    typo = tmp_path / "typo.yaml"
    typo.write_text("chian: [ekf]\n")
    with pytest.raises(ValueError, match="chian"):
        config.load(typo)
