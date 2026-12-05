"""python -m predictor run|once|train

    run  ：每 interval_s 秒跑一輪（正式環境）
    once ：只跑一輪就結束（除錯）
    train：立刻重新訓練隨機森林（仍會依交叉驗證決定要不要上線），再跑一輪
資料庫：環境變數 DATABASE_URL。設定檔：PREDICTOR_CONFIG（預設 predictor/predictor.yaml）。
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import signal
import sys
import time

from . import config
from .db import Store
from .service import VERSION, Service

log = logging.getLogger("predictor")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="predictor")
    ap.add_argument("command", choices=["run", "once", "train"])
    ap.add_argument("--config")
    args = ap.parse_args(argv)
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        log.error("DATABASE_URL is not set")
        return 2
    cfg = config.load(args.config)
    svc = Service(cfg, lambda: Store(dsn))
    if args.command in ("once", "train"):
        print(json.dumps(svc.cycle(force_train=args.command == "train"), ensure_ascii=False, default=str, indent=2))
        return 0
    stop = False

    def handle(*_):
        nonlocal stop
        stop = True
    signal.signal(signal.SIGTERM, handle)
    signal.signal(signal.SIGINT, handle)
    log.info("predictor %s: chain=%s shadow=%s every %ss", VERSION, cfg.chain, cfg.shadow, cfg.interval_s)
    while not stop:
        started = time.monotonic()
        try:
            info = svc.cycle()
            if info["errors"]:
                log.warning("cycle errors: %s", info["errors"])
        except Exception:   # noqa: BLE001 — 資料庫斷線等：這一輪跳過，下一輪重連
            log.exception("cycle failed")
        while not stop and time.monotonic() - started < cfg.interval_s:
            time.sleep(1)
    return 0


if __name__ == "__main__":
    sys.exit(main())
