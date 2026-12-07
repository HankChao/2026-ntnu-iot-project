"""預先訓練好的隨機森林（只用實驗的 10 場種子資料），跟著程式碼一起發布：predictor/models/rf-seed.joblib。

資料庫還沒有可用的模型時（第一次啟動、模型檔不見），服務直接用這個模型，不用先花時間訓練。
之後網站按「立即重新訓練」或開啟自動訓練時，才會用種子資料 + 資料庫的有效紀錄訓練新的模型。

重新產生（換了種子資料、特徵、模型參數或 scikit-learn 版本時）：
    cd predictor && uv run python -m predictor.seed_model
tests/test_seed_model.py 會檢查這個檔案和目前的程式碼、種子資料、套件版本一致。
"""
from __future__ import annotations

import hashlib
import logging
import warnings
from datetime import datetime, timezone
from pathlib import Path

import joblib

log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]          # predictor/
DEFAULT_PATH = ROOT / "models" / "rf-seed.joblib"


def seed_digest() -> str:
    """種子資料（clothes_predict/data 用到的 CSV）的 sha256，種子資料改了就知道模型過期。"""
    from clothes_predict.data import DATA_DIR, SESSIONS
    h = hashlib.sha256()
    for name in sorted({s["file"] for s in SESSIONS}):
        h.update(name.encode())
        h.update((DATA_DIR / name).read_bytes())
    return h.hexdigest()


def sklearn_version() -> str:
    import sklearn
    return sklearn.__version__


def build(path: Path = DEFAULT_PATH, now: datetime | None = None) -> dict:
    from . import train
    from .seed import seed_sessions
    now = now or datetime.now(timezone.utc)
    bundle = train.train_bundle(seed_sessions(), now)
    bundle.update(version=now.strftime("rf-seed-%Y%m%d"), seed=True, seed_digest=seed_digest(), sklearn=sklearn_version())
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, path, compress=3)
    return bundle


def load(path: str | Path | None = DEFAULT_PATH) -> dict | None:
    """讀預先訓練的模型；沒有檔案、種子資料或 scikit-learn 版本對不上時回 None（呼叫端改成訓練）。"""
    if path is None:
        return None
    path = Path(path)
    if not path.exists():
        log.warning("pre-trained model %s not found", path)
        return None
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")   # 版本不同時 scikit-learn 會警告，下面自己檢查
            bundle = joblib.load(path)
    except Exception as e:   # noqa: BLE001
        log.warning("cannot load pre-trained model %s: %s", path, e)
        return None
    if bundle.get("sklearn") != sklearn_version():
        log.warning("pre-trained model %s was built with scikit-learn %s, running %s; not used",
                    path, bundle.get("sklearn"), sklearn_version())
        return None
    if bundle.get("seed_digest") != seed_digest():
        log.warning("pre-trained model %s was built from different seed data; not used", path)
        return None
    return bundle


if __name__ == "__main__":
    b = build()
    print(f"{DEFAULT_PATH.relative_to(ROOT)}: {b['version']}, cv {b['cv_mae']:.2f} h on {b['n_sessions']} sessions"
          f" ({b['n_garments']} garments), scikit-learn {b['sklearn']}")
