"""PostgreSQL 讀寫。資料表都由 app 建立（app/src/db/schema/prediction.schema.ts、db/migrations/014_prediction.sql）。

只寫 session_predictions、session_labels、predict_models、predictor_status，
以及 predictor_requests 的處理結果（started_at、done_at、result）；其他表一律只讀。
示範資料（is_demo）完全不碰。時間一律用資料庫的 now()（created_at 預設值）。
"""
from __future__ import annotations

import json
import math
from datetime import datetime

import pandas as pd
import psycopg
from psycopg.rows import dict_row

from .chain import ChainResult
from .methods.base import Prediction
from .session import Label


class Store:
    def __init__(self, dsn: str):
        self.dsn = dsn
        self.conn: psycopg.Connection | None = None

    def __enter__(self) -> "Store":
        self.conn = psycopg.connect(self.dsn, autocommit=True, row_factory=dict_row)
        return self

    def __exit__(self, *exc) -> None:
        if self.conn is not None:
            self.conn.close()
            self.conn = None

    def _all(self, query: str, *params) -> list[dict]:
        with self.conn.cursor() as cur:
            cur.execute(query, params)
            return cur.fetchall()

    def _run(self, query: str, *params) -> None:
        with self.conn.cursor() as cur:
            cur.execute(query, params)

    # ----- 讀 -----
    def settings(self) -> dict:
        """網站設定（app_settings）裡和預測有關的；沒存過的 key 不在結果裡（用 predictor.yaml 的值）。"""
        rows = self._all("""
            SELECT key, value::text AS value FROM app_settings
            WHERE key IN ('prediction_enabled', 'predict_retrain_hour', 'predict_retrain_delay_min')""")
        return {r["key"]: json.loads(r["value"]) for r in rows}

    def pending_requests(self) -> list[dict]:
        return self._all("SELECT id, kind, requested_at FROM predictor_requests WHERE done_at IS NULL ORDER BY requested_at")

    def active_sessions(self) -> list[dict]:
        return self._all("""
            SELECT s.id::text AS id, s.clip_id::text AS clip_id, s.garment_id::text AS garment_id, s.started_at,
                   g.dry_weight_g, g.dry_weight_source
            FROM drying_sessions s JOIN garments g ON g.id = s.garment_id
            WHERE s.ended_at IS NULL AND NOT s.is_demo ORDER BY s.started_at""")

    def unlabelled(self) -> list[dict]:
        """已結束、還沒標註的真實紀錄（只有 dry 需要標；early 不會有乾平台）。"""
        return self._all("""
            SELECT s.id::text AS id, s.clip_id::text AS clip_id, s.garment_id::text AS garment_id,
                   s.started_at, s.ended_at, s.outcome
            FROM drying_sessions s LEFT JOIN session_labels l ON l.session_id = s.id
            WHERE s.ended_at IS NOT NULL AND s.outcome = 'dry' AND NOT s.is_demo AND l.session_id IS NULL
            ORDER BY s.ended_at""")

    def labelled(self) -> list[dict]:
        """有效標註的真實紀錄，衣物用紀錄現在所屬的衣物（紀錄可以被移到別件衣物）。
        自動開始、還沒選衣物的紀錄（garment_id 是 NULL）不算進訓練和先驗；之後選了衣物就會算進那件衣物。"""
        return self._all("""
            SELECT s.id::text AS id, s.clip_id::text AS clip_id, s.garment_id::text AS garment_id,
                   s.started_at, s.ended_at, l.w0_g, l.w_end_g, l.loss_g, l.t_dry_h, l.rate_gph
            FROM session_labels l JOIN drying_sessions s ON s.id = l.session_id
            WHERE l.valid AND NOT s.is_demo AND s.garment_id IS NOT NULL ORDER BY s.started_at""")

    def readings(self, clip_id: str, start: datetime, end: datetime | None) -> pd.DataFrame:
        rows = self._all("""
            SELECT timestamp, hx711_raw, ads1115_raw, touch_raw FROM clothes_raw
            WHERE clip_id = %s::uuid AND timestamp >= %s AND (%s::timestamptz IS NULL OR timestamp <= %s)
            ORDER BY timestamp, id""", clip_id, start, end, end)
        df = pd.DataFrame(rows, columns=["timestamp", "hx711_raw", "ads1115_raw", "touch_raw"])
        return df.set_index(pd.DatetimeIndex(pd.to_datetime(df.pop("timestamp"), utc=True)))

    def _setting_at(self, table: str, cols: str, clip_id: str, at: datetime) -> dict | None:
        """這支衣夾在 at 時生效的設定；at 之前沒有（例如晾到一半才校正）就用最早的一筆。"""
        rows = self._all(f"""
            SELECT {cols} FROM {table} WHERE clip_id = %s::uuid
            ORDER BY (since <= %s) DESC, CASE WHEN since <= %s THEN since END DESC NULLS LAST, since
            LIMIT 1""", clip_id, at, at)
        return rows[0] if rows else None

    def scale_at(self, clip_id: str, at: datetime) -> tuple[float, float] | None:
        r = self._setting_at("clip_scales", "tare_count, counts_per_gram", clip_id, at)
        return (float(r["tare_count"]), float(r["counts_per_gram"])) if r else None

    def divider_at(self, clip_id: str, at: datetime) -> tuple[float, float] | None:
        r = self._setting_at("clip_dividers", "divider_ohm, open_count", clip_id, at)
        return (float(r["divider_ohm"]), float(r["open_count"])) if r else None

    def active_model(self, method: str) -> dict | None:
        rows = self._all("SELECT version, cv_mae_h FROM predict_models WHERE method = %s AND active", method)
        return rows[0] if rows else None

    # ----- 寫 -----
    def save_label(self, session_id: str, lab: Label) -> None:
        def v(x):
            return None if x is None or not math.isfinite(x) else float(x)
        self._run("""
            INSERT INTO session_labels (session_id, valid, reason, w0_g, w_end_g, loss_g, t_dry_h, rate_gph)
            VALUES (%s::uuid, %s, %s, %s, %s, %s, %s, %s)
            ON CONFLICT (session_id) DO UPDATE SET valid = EXCLUDED.valid, reason = EXCLUDED.reason,
              w0_g = EXCLUDED.w0_g, w_end_g = EXCLUDED.w_end_g, loss_g = EXCLUDED.loss_g, t_dry_h = EXCLUDED.t_dry_h,
              rate_gph = EXCLUDED.rate_gph, created_at = now()""",
                  session_id, lab.valid, lab.reason, v(lab.w0), v(lab.w_end), v(lab.loss), v(lab.t_dry_h), v(lab.rate))

    def save_predictions(self, session_id: str, eta_origin: datetime, offset_h: float, scenario: str,
                         result: ChainResult) -> None:
        """eta_origin：t_h = 0 的時間（每分鐘資料的第一分鐘）；offset_h：它比 started_at 晚幾小時（曲線改成從 started_at 算）。"""
        rows = ([(result.shown, True)] if result.shown else []) + [(p, False) for p in result.shadows]
        for p, shown in rows:
            eta = pd.Timestamp(eta_origin) + pd.Timedelta(hours=p.t_dry_h)
            self._run("""
                INSERT INTO session_predictions (session_id, method, shown, scenario, eta_at, progress, curve, model_version)
                VALUES (%s::uuid, %s, %s, %s, %s, %s, %s::jsonb, %s)""",
                      session_id, p.method, shown, scenario, eta.to_pydatetime(), p.progress,
                      json.dumps(curve_json(p, offset_h)) if p.past_t or p.future_t else None, p.model_version)

    def save_model(self, method: str, bundle: dict, active: bool) -> None:
        with self.conn.transaction():
            if active:
                self._run("UPDATE predict_models SET active = false WHERE method = %s AND active", method)
            cv = bundle.get("cv_mae")
            self._run("""
                INSERT INTO predict_models (method, version, trained_at, n_sessions, n_garments, cv_mae_h, active)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (version) DO UPDATE SET active = EXCLUDED.active""",
                      method, bundle["version"], bundle["trained_at"], bundle["n_sessions"], bundle["n_garments"],
                      cv if cv is not None and math.isfinite(cv) else None, active)

    def start_request(self, request_id: int) -> None:
        self._run("UPDATE predictor_requests SET started_at = now() WHERE id = %s", request_id)

    def finish_request(self, request_id: int, result: dict) -> None:
        self._run("UPDATE predictor_requests SET done_at = now(), result = %s::jsonb WHERE id = %s",
                  json.dumps(result, default=str), request_id)

    def heartbeat(self, info: dict) -> None:
        self._run("""
            INSERT INTO predictor_status (id, updated_at, info) VALUES (1, now(), %s::jsonb)
            ON CONFLICT (id) DO UPDATE SET updated_at = now(), info = EXCLUDED.info""", json.dumps(info, default=str))


def curve_json(p: Prediction, offset_h: float) -> dict:
    def shift(ts):
        return [round(t + offset_h, 4) for t in ts]
    return dict(past_t_h=shift(p.past_t), past_w=[round(w, 2) for w in p.past_w],
                future_t_h=shift(p.future_t), future_w=[round(w, 2) for w in p.future_w])
