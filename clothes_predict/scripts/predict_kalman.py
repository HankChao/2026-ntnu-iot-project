"""方法 A：擴展卡爾曼濾波（EKF）的命令列。EKF 本體在 clothes_predict/ekf.py（說明也在那裡）。

    uv run python scripts/predict_kalman.py            # 兩段式模型（預設）
    uv run python scripts/predict_kalman.py --model exp  # 指數模型（對照組）
    uv run python scripts/predict_kalman.py --wind off   # 不使用風的指標
    uv run python scripts/predict_kalman.py --scenario N1      # 情境：H 有紀錄／N0 新衣物沒量／N1 新衣物有量乾重
    uv run python scripts/predict_kalman.py --rate hist_vpd    # 速率初值用過去速率 × VPD 比（EKF+VPD）
"""
import argparse

from clothes_predict import evaluate
from clothes_predict.ekf import EKF
from clothes_predict.evaluate import replay

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", choices=["twophase", "exp"], default="twophase")
    ap.add_argument("--wind", choices=["inflate", "gain", "off"], default="inflate")
    ap.add_argument("--ads", choices=["on", "off"], default="on")
    ap.add_argument("--rate", choices=["global", "hist", "hist_vpd"], default="global")
    ap.add_argument("--scenario", choices=list(evaluate.SCENARIOS), default="H")
    args = ap.parse_args()
    name = f"kalman_{args.model}_wind-{args.wind}_ads-{args.ads}_rate-{args.rate}_{args.scenario}"
    replay(lambda prior: EKF(prior, args.model, args.wind, args.ads == "on", args.rate), scenario=args.scenario, name=name)
