"""方法鏈：依 chain 的順序，第一個可用而且成功的方法就是畫面上顯示的預測；shadow 的方法另外算、只存不顯示。

任何方法丟出例外、回傳 None 或算不出有限的時間，都記 log 然後換下一個，不會讓整個服務停掉。
全部都不能用時回傳 shown=None，網站會自己退回起始估計（歷史平均）。
"""
from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field

from .methods.base import Method, Prediction
from .session import Session

log = logging.getLogger(__name__)


@dataclass
class ChainResult:
    shown: Prediction | None
    shadows: list[Prediction] = field(default_factory=list)
    errors: dict[str, str] = field(default_factory=dict)   # 方法名稱 → 錯誤訊息（只記真的出錯的）


def _try(method: Method, session: Session, profile: dict, errors: dict) -> Prediction | None:
    try:
        if not method.available(session, profile):
            return None
        p = method.predict(session, profile)
    except Exception as exc:   # noqa: BLE001 — 一個方法壞掉不能影響其他方法
        log.exception("method %s failed on session %s", method.name, session.id)
        errors[method.name] = f"{type(exc).__name__}: {exc}"
        return None
    if p is None or not math.isfinite(p.t_dry_h):
        return None
    return p


def run(session: Session, profile: dict, methods: dict[str, Method], chain: list[str],
        shadow: list[str] = ()) -> ChainResult:
    errors: dict[str, str] = {}
    shown = None
    for name in chain:
        if name in methods and (shown := _try(methods[name], session, profile, errors)) is not None:
            break
    shadows = []
    for name in shadow:
        if name in methods and (shown is None or name != shown.method):
            p = _try(methods[name], session, profile, errors)
            if p is not None:
                shadows.append(p)
    return ChainResult(shown, shadows, errors)
