"""預測方法註冊表。predictor.yaml 的 chain／shadow 用這裡的名稱。"""
from .base import MIN_MINUTES, Method, Prediction
from .ekf import EkfMethod
from .rf import RfMethod

REGISTRY = {
    "ekf": EkfMethod,
    "rf": RfMethod,
}

__all__ = ["MIN_MINUTES", "Method", "Prediction", "EkfMethod", "RfMethod", "REGISTRY"]
