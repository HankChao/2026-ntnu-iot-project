"""predictor/models/rf-seed.joblib（預先訓練的模型）要和目前的程式碼、種子資料、套件版本一致。

失敗時重新產生：cd predictor && uv run python -m predictor.seed_model，再 commit 這個檔案。
"""
from __future__ import annotations

from datetime import datetime

import numpy as np
from clothes_predict import ml

from predictor import seed_model, train
from predictor.methods.rf import FEATURES
from predictor.seed import seed_sessions


def test_the_committed_model_loads_and_matches_the_seed_data():
    bundle = seed_model.load()
    assert bundle is not None, "rf-seed.joblib 不見、種子資料改了或 scikit-learn 版本不同：請重新產生"
    assert bundle["seed"] and bundle["version"].startswith("rf-seed-")
    assert bundle["n_sessions"] == 10 and bundle["features"] == FEATURES
    assert bundle["params"] == dict(n_estimators=train.N_ESTIMATORS, max_depth=train.MAX_DEPTH,
                                    min_samples_leaf=train.MIN_SAMPLES_LEAF)


def test_retraining_on_the_seed_data_gives_the_same_model():
    bundle = seed_model.load()
    sessions = seed_sessions()
    fresh = train.train_bundle(sessions, datetime.fromisoformat(bundle["trained_at"]))
    assert fresh["cv_mae"] == bundle["cv_mae"]
    s = sessions[0]
    pool = train.usable(sessions)
    X = ml.features_from_base(ml.compute_base(s.m), train.n0_profile(s, pool), list(range(ml.MIN_K, len(s.m), 10)))[FEATURES]
    np.testing.assert_allclose(bundle["model"].predict(X), fresh["model"].predict(X))
